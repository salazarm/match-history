"""Play an integrity-checked saved replay through the running League client."""

import hashlib
import re
import shutil
import threading
import urllib.error
import uuid
from pathlib import Path

from match_history.storage.library import _read_json, read_replay_footer

_launch_lock = threading.Lock()
_NOT_FOUND = object()
_IDLE_PHASES = {
    "None",
    "Lobby",
    "EndOfGame",
    "PreEndOfGame",
    "WaitingForStats",
    "FailedToLaunch",
    "TerminatedInError",
}


class ReplayPlaybackError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def _request(client, endpoint, *, method="GET", body=None, allow_missing=False):
    try:
        return client.request(endpoint, method=method, body=body)
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        if allow_missing and status == 404:
            return _NOT_FOUND
        raise ReplayPlaybackError(
            "client_unavailable",
            "League could not complete the replay request. Keep the client signed in and try again.",
        ) from None
    except OSError, ValueError:
        raise ReplayPlaybackError(
            "client_offline", "Open League of Legends and sign in before playing a replay."
        ) from None


def _idle(client):
    session = _request(client, "/lol-gameflow/v1/session", allow_missing=True)
    if session is _NOT_FOUND:
        phase = _request(client, "/lol-gameflow/v1/gameflow-phase")
        if (
            phase == "None"
            and _request(client, "/lol-gameflow/v1/active-game", allow_missing=True) is _NOT_FOUND
        ):
            return
        raise ReplayPlaybackError(
            "game_active", "Finish the current League activity before opening a replay."
        )
    if not isinstance(session, dict) or not isinstance(session.get("phase"), str):
        raise ReplayPlaybackError(
            "client_unavailable",
            "Could not verify League’s current state. Try again when the client is ready.",
        )
    game = session.get("gameClient") or {}
    if not isinstance(game, dict):
        raise ReplayPlaybackError(
            "client_unavailable",
            "Could not verify League’s game state. Try again when the client is ready.",
        )
    if game.get("running") or session["phase"] in {"GameStart", "InProgress", "Reconnect"}:
        raise ReplayPlaybackError(
            "game_active", "Close the current game or replay before opening another replay."
        )
    if session["phase"] not in _IDLE_PHASES:
        raise ReplayPlaybackError(
            "game_active",
            "Finish or leave matchmaking and champion select before opening a replay.",
        )


def _archive(root, identity):
    document = _read_json(root / "cache/matches" / f"{identity}.json", {})
    if document.get("schema") != "league-match/v1" or document.get("matchId") != identity:
        raise ReplayPlaybackError("match_not_found", "Match is not in your saved history.")
    source = document.get("source", {})
    archive = source.get("archivePath")
    if not isinstance(archive, str) or not archive:
        raise ReplayPlaybackError(
            "replay_missing",
            "This replay is not saved locally. Download and analyze the match first.",
        )
    path = (root / archive).resolve()
    if not path.is_relative_to((root / "replays").resolve()) or path.suffix.lower() != ".rofl":
        raise ReplayPlaybackError(
            "integrity",
            "The saved replay archive path is invalid. Reimport this match before playing it.",
        )
    if not path.is_file():
        raise ReplayPlaybackError(
            "replay_missing",
            "The saved replay file is missing. Download and analyze the match again.",
        )
    expected = [
        source.get(key) for key in ("replaySha256", "archiveSha256") if source.get(key) is not None
    ]
    if not expected or any(
        not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value)
        for value in expected
    ):
        raise ReplayPlaybackError(
            "integrity",
            "The saved replay has no verified fingerprint. Reimport this match before playing it.",
        )
    digest = _digest(path)
    if any(value.lower() != digest for value in expected):
        raise ReplayPlaybackError(
            "integrity",
            "The saved replay differs from the analyzed file. Reimport this match before playing it.",
        )
    try:
        build, _ = read_replay_footer(path)
    except OSError, ValueError:
        raise ReplayPlaybackError(
            "integrity", "The saved replay is incomplete or unsupported by League’s replay format."
        ) from None
    if source.get("build") != build:
        raise ReplayPlaybackError(
            "integrity",
            "The saved replay’s version differs from its analysis. Reimport this match first.",
        )
    return document, path, digest, build


def _stage(path, folder, identity, digest):
    if not isinstance(folder, str) or not Path(folder).is_absolute():
        raise ReplayPlaybackError(
            "client_unavailable", "League did not report a valid replay folder."
        )
    destination = Path(folder).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / (identity.replace("_", "-") + ".rofl")
    if target.exists() and target.resolve().parent != destination:
        raise ReplayPlaybackError(
            "integrity", "League’s replay destination points outside its replay folder."
        )
    if target.is_file() and _digest(target) == digest:
        return target
    temporary = target.with_name(target.name + ".match-history-" + uuid.uuid4().hex + ".part")
    try:
        shutil.copyfile(path, temporary)
        if _digest(temporary) != digest:
            raise ReplayPlaybackError(
                "integrity", "The replay could not be copied intact. Try again."
            )
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _prepare_metadata(client, identity, build, document):
    game_id = identity.split("_", 1)[1]
    endpoint = "/lol-replays/v1/metadata/" + game_id
    try:
        metadata = client.request(endpoint)
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        if code != 404:
            raise ReplayPlaybackError(
                "client_unavailable", "League could not read this replay’s metadata. Try again."
            ) from None
        metadata = None
    except OSError, ValueError:
        raise ReplayPlaybackError(
            "client_offline",
            "League disconnected while preparing the replay. Sign in and try again.",
        ) from None
    if metadata is not None and not isinstance(metadata, dict):
        raise ReplayPlaybackError(
            "client_unavailable", "League returned invalid replay metadata. Try again."
        )
    if not metadata or metadata.get("state") not in ("watch", "incompatible", "unsupported"):
        queue = document.get("summary", {}).get("queueId")
        if type(queue) is not int or queue < 0:
            raise ReplayPlaybackError(
                "client_unavailable",
                "League cannot register this saved replay because its queue is unknown.",
            )
        _request(
            client,
            endpoint + f"/create/gameVersion/{build}/gameType/MATCHED_GAME/queueId/{queue}",
            method="POST",
            body={},
        )
        metadata = _request(client, endpoint)
    if isinstance(metadata, dict) and metadata.get("state") in ("incompatible", "unsupported"):
        raise ReplayPlaybackError(
            "incompatible", "League cannot play this replay with the installed game version."
        )
    if not isinstance(metadata, dict) or metadata.get("state") != "watch":
        raise ReplayPlaybackError(
            "not_ready",
            "League has not marked this saved replay as ready to watch. Check its replay status in the League client.",
        )


def play_saved_replay(root, identity, client):
    if not isinstance(identity, str) or not re.fullmatch(r"[A-Z0-9]+_[0-9]+", identity):
        raise ReplayPlaybackError(
            "invalid_request", "Replay playback requires a saved League match ID."
        )
    game_id = int(identity.split("_", 1)[1])
    if not 0 < game_id <= (1 << 64) - 1:
        raise ReplayPlaybackError("invalid_request", "Invalid League replay match ID.")
    if not _launch_lock.acquire(blocking=False):
        raise ReplayPlaybackError("busy", "A replay is already opening. Please wait.")
    try:
        root = Path(root).resolve()
        document, archive, digest, build = _archive(root, identity)
        _idle(client)
        config = _request(client, "/lol-replays/v1/configuration")
        if (
            not isinstance(config, dict)
            or not config.get("isLoggedIn")
            or not config.get("isReplaysEnabled")
        ):
            raise ReplayPlaybackError(
                "client_unavailable",
                "Replay playback is not available in the current League client session.",
            )
        current = re.match(r"^(\d+)\.(\d+)\.", str(config.get("gameVersion", "")))
        recorded = re.match(r"^(\d+)\.(\d+)\.", build)
        if not current or not recorded:
            raise ReplayPlaybackError(
                "client_unavailable",
                "League did not report its game version. Try again when the client is ready.",
            )
        if current.groups() != recorded.groups():
            raise ReplayPlaybackError(
                "incompatible",
                f"This replay is from patch {'.'.join(recorded.groups())}; the installed League client is patch {'.'.join(current.groups())}. League replays require a compatible game patch.",
            )
        folder = _request(client, "/lol-replays/v1/rofls/path")
        _stage(archive, folder, identity, digest)
        _prepare_metadata(client, identity, build, document)
        _idle(client)
        response = _request(
            client,
            f"/lol-replays/v1/rofls/{game_id}/watch",
            method="POST",
            body={"componentType": "match-history"},
        )
        if isinstance(response, dict) and response.get("errorCode"):
            raise ReplayPlaybackError(
                "playback_failed",
                "League could not open this saved replay. Close any running replay and try again.",
            )
        return {"status": "launch_requested", "message": "Opening replay in League of Legends."}
    except OSError:
        raise ReplayPlaybackError(
            "replay_unavailable",
            "The saved replay could not be prepared in League’s replay folder. Check that the folder is available and try again.",
        ) from None
    finally:
        _launch_lock.release()
