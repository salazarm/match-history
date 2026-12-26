"""Retain ephemeral, sanitized local postgame observations; never infer counter meanings."""

import json
import math
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from match_history.storage.library import _atomic_json, _read_json

_PHASES = frozenset(("PreEndOfGame", "EndOfGame", "WaitingForStats", "GameEnd"))
_ENDPOINTS = {
    "eog": "/lol-end-of-game/v1/eog-stats-block",
    "gameclient": "/lol-end-of-game/v1/gameclient-eog-stats-block",
}
_MAX_BYTES = 512 * 1024
_PRIVATE = (
    "puuid",
    "summoner",
    "riotid",
    "account",
    "password",
    "token",
    "credential",
    "authorization",
    "secret",
    "email",
    "chat",
    "jwt",
    "session",
    "profileicon",
)
_LABELS = frozenset(("statname", "stattype", "countername", "stattypeName".lower(), "type"))


def _integer(value):
    if type(value) is int and 0 <= value <= 2**64 - 1:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,20}", value):
        parsed = int(value)
        return parsed if parsed <= 2**64 - 1 else None
    return None


def _numeric(value):
    if type(value) is bool:
        return value
    if type(value) in (int, float):
        return value if math.isfinite(value) else None
    if (
        isinstance(value, str)
        and len(value) <= 32
        and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value)
    ):
        result = float(value) if "." in value else int(value)
        return result if math.isfinite(result) else None
    return None


def _stats(value):
    budget = [20000]

    def visit(item, depth=0, key=""):
        budget[0] -= 1
        if budget[0] < 0 or depth > 10:
            raise ValueError("Postgame statistics exceed bounds")
        if isinstance(item, dict):
            if len(item) > 2048:
                raise ValueError("Postgame statistics exceed bounds")
            result = {}
            for name, child in item.items():
                if not isinstance(name, str) or len(name) > 128:
                    continue
                folded = re.sub(r"[^a-z]", "", name.casefold())
                if (
                    any(term in folded for term in _PRIVATE)
                    or folded
                    in (
                        "name",
                        "fullname",
                        "tagline",
                        "fullid",
                        "playerid",
                        "playername",
                        "displayname",
                        "teamname",
                        "serverip",
                        "observerip",
                        "ip",
                        "gameid",
                        "reportgameid",
                    )
                    or (folded.endswith("name") and folded not in _LABELS)
                ):
                    continue
                observed = visit(child, depth + 1, folded)
                if observed is not None:
                    result[name] = observed
            return result or None
        if isinstance(item, list):
            if len(item) > 512:
                raise ValueError("Postgame statistics exceed bounds")
            result = [
                observed for child in item if (observed := visit(child, depth + 1, key)) is not None
            ]
            return result or None
        number = _numeric(item)
        if number is not None:
            return number
        if (
            key in _LABELS
            and isinstance(item, str)
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9_:. -]{0,95}", item)
        ):
            return item
        return None

    return visit(value) or {}


def _source(raw, game_id, kind):
    if not isinstance(raw, dict) or _integer(raw.get("gameId")) != game_id:
        raise ValueError("Postgame block does not match the observed session")
    result = {"gameId": game_id}
    for key in ("queueId", "gameLength", "endOfGameTimestamp"):
        number = _numeric(raw.get(key))
        if number is not None:
            result[key] = number
    for key in ("gameMode", "queueType"):
        value = raw.get(key)
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_: -]{1,64}", value):
            result[key] = value
    if kind == "gameclient":
        observed = _stats(raw.get("statsBlock"))
        if not observed:
            raise ValueError("Game-client postgame statistics are not ready")
        result["statsBlock"] = observed
    else:
        teams = []
        if not isinstance(raw.get("teams"), list) or len(raw["teams"]) > 16:
            raise ValueError("Postgame team roster is not ready")
        for team in raw["teams"]:
            if (
                not isinstance(team, dict)
                or not isinstance(team.get("players"), list)
                or len(team["players"]) > 64
            ):
                raise ValueError("Invalid postgame roster")
            team_id = _integer(team.get("teamId"))
            if team_id is None:
                raise ValueError("Missing postgame team identity")
            people = []
            for index, player in enumerate(team["players"]):
                if not isinstance(player, dict) or _integer(player.get("championId")) is None:
                    raise ValueError("Missing postgame champion identity")
                if "gameId" in player and _integer(player["gameId"]) != game_id:
                    raise ValueError("Postgame player belongs to another game")
                stats = _stats(player.get("stats"))
                if not stats:
                    raise ValueError("Postgame player statistics are not ready")
                person = {
                    "rosterIndex": index,
                    "championId": _integer(player["championId"]),
                    "teamId": team_id,
                    "stats": stats,
                }
                if isinstance(player.get("items"), list):
                    person["items"] = [_integer(item) for item in player["items"][:7]]
                for key in ("spell1Id", "spell2Id"):
                    if (identity := _integer(player.get(key))) is not None:
                        person[key] = identity
                slots = []
                for name, value in stats.items():
                    found = re.fullmatch(r"player_?augment_?([1-6])", name, re.I)
                    if found and (identity := _integer(value)) is not None:
                        slots.append({"slot": int(found[1]), "id": identity})
                if slots:
                    person["augmentSlots"] = sorted(slots, key=lambda slot: slot["slot"])
                people.append(person)
            if people:
                teams.append({"teamId": team_id, "players": people})
        if not teams:
            raise ValueError("Postgame roster is empty")
        result["teams"] = teams
    if len(json.dumps(result, ensure_ascii=True).encode()) > _MAX_BYTES:
        raise ValueError("Postgame block exceeds size bound")
    return result


class PostgameCapture:
    def __init__(self, root, client):
        self.root = Path(root)
        self.client = client
        self.folder = self.root / "cache/postgame"
        self.state_path = self.folder / ".capture-state.json"
        self.state = _read_json(self.state_path, {})
        self.next_probe = 0

    def _save(self):
        _atomic_json(self.state_path, self.state)

    def tick(self):
        try:
            return self._tick()
        except OSError, ValueError, TypeError:
            return {"status": "waiting" if self.state.get("pending") else "idle"}

    def _tick(self):
        now = time.time()
        phase = self.client.request("/lol-gameflow/v1/gameflow-phase")
        if phase == "InProgress":
            session = self.client.request("/lol-gameflow/v1/session")
            game = session.get("gameData", {})
            game_id = _integer(game.get("gameId"))
            if (
                game_id
                and (game.get("queue") or {}).get("id") == 2400
                and not game.get("isCustomGame")
            ):
                platform = game.get("platformId") or self.client.request("/lol-chat/v1/me").get(
                    "platformId"
                )
                if re.fullmatch(r"[A-Z0-9]{2,12}", str(platform)):
                    _atomic_json(
                        self.root / "state/live-mayhem.json",
                        {
                            "matchId": f"{platform}_{game_id}",
                            "observedAt": now,
                        },
                    )
            return {"status": "idle"}
        pending = self.state.get("pending") or {}
        if phase not in _PHASES and not (
            phase == "Lobby" and pending and now - pending.get("observedAt", 0) < 300
        ):
            return {"status": "idle"}
        session = self.client.request("/lol-gameflow/v1/session")
        game = session.get("gameData", {}) if isinstance(session, dict) else {}
        game_id = _integer(game.get("gameId"))
        if not game_id:
            return {"status": "waiting"}
        allowed = self.client.state.get("syncMatchIds", [])
        matches = [
            identity
            for identity in allowed
            if isinstance(identity, str)
            and re.fullmatch(r"[A-Z0-9]+_[0-9]+", identity)
            and identity.endswith("_" + str(game_id))
        ]
        platform = game.get("platformId")
        if (
            platform is not None
            and platform != ""
            and not re.fullmatch(r"[A-Z0-9]{2,12}", str(platform))
        ):
            return {"status": "waiting"}
        if len(set(matches)) == 1:
            match_id = matches[0]
            if platform and match_id.split("_", 1)[0] != platform:
                return {"status": "waiting"}
        elif not matches and platform:
            match_id = f"{platform}_{game_id}"
        else:
            return {"status": "waiting"}
        if phase == "Lobby" and pending.get("matchId") != match_id:
            return {"status": "idle"}
        path = self.folder / (match_id + ".json")
        prior = _read_json(path, {})
        if (
            prior.get("schema") == "league-postgame-observations/v1"
            and prior.get("matchId") == match_id
            and all(key in prior.get("sources", {}) for key in _ENDPOINTS)
        ):
            return {"status": "idle", "matchId": match_id}
        if pending.get("matchId") != match_id:
            self.state["pending"] = {"matchId": match_id, "observedAt": now}
            self._save()
            self.next_probe = 0
        if time.monotonic() < self.next_probe:
            return {"status": "waiting", "matchId": match_id}
        self.next_probe = time.monotonic() + 5
        sources = dict(prior.get("sources", {})) if prior.get("matchId") == match_id else {}
        changed = False
        for kind, endpoint in _ENDPOINTS.items():
            if kind in sources:
                continue
            try:
                raw = self.client.request(endpoint)
                observed = _source(raw, game_id, kind)
                if match_id not in allowed:
                    baseline = self.client.state.get(
                        "initializedAt", self.client.state.get("syncSince")
                    )
                    completed = raw.get("endOfGameTimestamp")
                    if not isinstance(baseline, (int, float)) or not isinstance(
                        completed, (int, float)
                    ):
                        continue
                    completed = completed / 1000 if completed > 10**12 else completed
                    if completed < baseline:
                        continue
                sources[kind] = {
                    "endpoint": endpoint,
                    "observedAt": datetime.now(UTC).isoformat(),
                    "data": observed,
                }
                changed = True
            except OSError, ValueError, TypeError:
                continue
        if changed:
            document = {
                "schema": "league-postgame-observations/v1",
                "matchId": match_id,
                "gameId": game_id,
                "platformId": match_id.split("_", 1)[0],
                "source": "local-client-postgame",
                "counterSemantics": "unverified",
                "sources": sources,
            }
            _atomic_json(path, document)
            if all(kind in sources for kind in _ENDPOINTS):
                self.state = {"lastCapturedMatchId": match_id}
                self._save()
            return {"status": "captured", "matchId": match_id}
        return {"status": "waiting", "matchId": match_id}
