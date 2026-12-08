import hashlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import match_history.server as server
from match_history.league.replay_playback import ReplayPlaybackError, play_saved_replay
from tests.test_library import write_replay


class LeagueClient:
    def __init__(self, folder):
        self.folder = str(folder)
        self.calls = []
        self.phase = "Lobby"
        self.running = False
        self.version = "16.23.841.8428"
        self.metadata = {"state": "watch"}
        self.failure = None
        self.sessions = 0
        self.block_before_watch = False
        self.no_session = False
        self.active_game = None
        self.metadata_after_registration = {"state": "watch"}

    def request(self, endpoint, *, method="GET", body=None):
        self.calls.append((endpoint, method, body))
        if self.failure == endpoint:
            raise OSError("private connection details must not escape")
        if endpoint == "/lol-gameflow/v1/session":
            self.sessions += 1
            if self.no_session:
                raise urllib.error.HTTPError(endpoint, 404, "Missing", {}, io.BytesIO())
            phase = "InProgress" if self.block_before_watch and self.sessions > 1 else self.phase
            return {"phase": phase, "gameClient": {"running": self.running}}
        if endpoint == "/lol-gameflow/v1/gameflow-phase":
            return self.phase
        if endpoint == "/lol-gameflow/v1/active-game":
            if self.active_game is None:
                raise urllib.error.HTTPError(endpoint, 404, "Missing", {}, io.BytesIO())
            return self.active_game
        if endpoint == "/lol-replays/v1/configuration":
            return {"isLoggedIn": True, "isReplaysEnabled": True, "gameVersion": self.version}
        if endpoint == "/lol-replays/v1/rofls/path":
            return self.folder
        if "/create/gameVersion/" in endpoint:
            self.metadata = self.metadata_after_registration
            return None
        if endpoint == "/lol-replays/v1/metadata/123":
            if self.metadata is None:
                raise urllib.error.HTTPError(endpoint, 404, "Missing", {}, io.BytesIO())
            return self.metadata
        if endpoint == "/lol-replays/v1/rofls/123/watch":
            return None
        raise AssertionError(endpoint)

    def watch_calls(self):
        return [call for call in self.calls if call[0].endswith("/watch")]


class ReplayPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.archive = self.root / "replays/saved.rofl"
        write_replay(self.archive)
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.document = {
            "schema": "league-match/v1",
            "matchId": "NA1_123",
            "source": {
                "archivePath": "replays/saved.rofl",
                "archiveSha256": digest,
                "replaySha256": digest,
                "build": "16.23.841.8428",
            },
            "summary": {"queueId": 450},
        }
        self.cache = self.root / "cache/matches/NA1_123.json"
        self.save()
        self.client = LeagueClient(self.root / "league-replays")

    def save(self):
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.write_text(json.dumps(self.document), encoding="utf8")

    def test_verified_archive_is_staged_and_watch_receives_only_a_game_id_and_context(self):
        original = self.archive.read_bytes()
        result = play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(result["status"], "launch_requested")
        self.assertEqual((Path(self.client.folder) / "NA1-123.rofl").read_bytes(), original)
        self.assertEqual(self.archive.read_bytes(), original)
        self.assertEqual(
            self.client.watch_calls(),
            [("/lol-replays/v1/rofls/123/watch", "POST", {"componentType": "match-history"})],
        )
        self.assertEqual(self.client.sessions, 2)
        self.assertNotIn(str(self.archive), json.dumps(result))

    def test_missing_client_metadata_is_registered_from_verified_build_and_queue(self):
        self.client.metadata = None
        play_saved_replay(self.root, "NA1_123", self.client)
        registration = [call for call in self.client.calls if "/create/gameVersion/" in call[0]]
        self.assertEqual(
            registration,
            [
                (
                    "/lol-replays/v1/metadata/123/create/gameVersion/16.23.841.8428/gameType/MATCHED_GAME/queueId/450",
                    "POST",
                    {},
                )
            ],
        )

    def test_idle_client_can_report_no_session(self):
        self.client.no_session = True
        self.client.phase = "None"
        self.assertEqual(
            play_saved_replay(self.root, "NA1_123", self.client)["status"], "launch_requested"
        )

    def test_staged_replay_must_be_ready_in_league_before_watch(self):
        self.client.metadata = {"state": "download"}
        self.client.metadata_after_registration = {"state": "download"}
        with self.assertRaises(ReplayPlaybackError) as error:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(error.exception.code, "not_ready")
        self.assertTrue((Path(self.client.folder) / "NA1-123.rofl").is_file())
        self.assertEqual(self.client.watch_calls(), [])

    def test_missing_session_does_not_allow_playback_with_active_game(self):
        self.client.no_session = True
        self.client.phase = "None"
        self.client.active_game = {"gameId": 456}
        with self.assertRaises(ReplayPlaybackError) as error:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(error.exception.code, "game_active")
        self.assertEqual(self.client.watch_calls(), [])

    def test_missing_or_modified_archives_never_contact_the_client(self):
        self.archive.write_bytes(b"changed")
        with self.assertRaises(ReplayPlaybackError) as failure:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(failure.exception.code, "integrity")
        self.assertEqual(self.client.calls, [])
        self.archive.unlink()
        with self.assertRaises(ReplayPlaybackError) as failure:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(failure.exception.code, "replay_missing")

    def test_outside_archive_paths_and_invalid_ids_are_rejected(self):
        self.document["source"]["archivePath"] = "../unrelated.rofl"
        self.save()
        with self.assertRaises(ReplayPlaybackError) as failure:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(failure.exception.code, "integrity")
        for identity in ("../unrelated", "LOCAL_" + "a" * 24, "NA1_0", "NA1_18446744073709551616"):
            with self.subTest(identity=identity), self.assertRaises(ReplayPlaybackError) as failure:
                play_saved_replay(self.root, identity, self.client)
            self.assertEqual(failure.exception.code, "invalid_request")

    def test_active_game_queue_and_late_game_start_prevent_playback(self):
        for phase in (
            "InProgress",
            "Reconnect",
            "GameStart",
            "ChampSelect",
            "ReadyCheck",
            "Matchmaking",
        ):
            self.client.phase = phase
            with self.subTest(phase=phase), self.assertRaises(ReplayPlaybackError) as failure:
                play_saved_replay(self.root, "NA1_123", self.client)
            self.assertEqual(failure.exception.code, "game_active")
        self.client.phase = "Lobby"
        self.client.sessions = 0
        self.client.block_before_watch = True
        with self.assertRaises(ReplayPlaybackError) as failure:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(failure.exception.code, "game_active")
        self.assertEqual(self.client.watch_calls(), [])

    def test_version_mismatch_and_lcu_errors_have_clear_errors_without_launch(self):
        self.client.version = "16.24.123.456"
        with self.assertRaises(ReplayPlaybackError) as failure:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(failure.exception.code, "incompatible")
        self.assertIn("16.24", str(failure.exception))
        self.assertFalse(Path(self.client.folder).exists())
        self.client.version = "16.23.841.8428"
        self.client.failure = "/lol-replays/v1/rofls/123/watch"
        with self.assertRaises(ReplayPlaybackError) as failure:
            play_saved_replay(self.root, "NA1_123", self.client)
        self.assertEqual(failure.exception.code, "client_offline")
        self.assertNotIn("private connection", str(failure.exception))

    def test_http_endpoint_requires_only_a_known_id_and_an_explicit_post(self):
        with patch.object(server, "HERE", self.root):
            http = server.ReplayHTTPServer(("127.0.0.1", 0), server.Handler)
            http.client = self.client
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{http.server_port}/api/matches/"
                for identity, body, origin, expected in [
                    ("NA1_999", None, None, 404),
                    ("NA1_123", b'{"path":"C:/other.rofl"}', None, 400),
                    ("NA1_123", None, "https://other.example", 403),
                    ("LOCAL_" + "a" * 24, None, None, 400),
                    ("NA1_123", None, None, 202),
                ]:
                    headers = {"Origin": origin} if origin else {}
                    request = urllib.request.Request(
                        url + identity + "/play", data=body, method="POST", headers=headers
                    )
                    try:
                        response = urllib.request.urlopen(request)
                    except urllib.error.HTTPError as error:
                        response = error
                    with response:
                        self.assertEqual(response.status, expected)
                self.assertEqual(len(self.client.watch_calls()), 1)
            finally:
                http.shutdown()
                http.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
