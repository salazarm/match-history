"""Authenticated local history and replay acquisition; credentials never enter UI files."""

import base64
import copy
import json
import pathlib
import re
import ssl
import threading
import time
import urllib.request
from datetime import UTC, datetime

from match_history.league.match_details import merge_details, normalize_details, remap_details
from match_history.runtime_paths import APP_ROOT, league_lockfile, state_directory
from match_history.storage.library import _atomic_json, _read_json, publish_match

HERE = APP_ROOT


def summoner_name(current):
    for key in ("gameName", "displayName", "summonerName"):
        name = current.get(key)
        if isinstance(name, str) and name.strip():
            name = name.strip()
            tag = current.get("tagLine")
            if "#" not in name and isinstance(tag, str) and tag.strip():
                return f"{name}#{tag.strip()}"
            return name
    return None


class ClientHistory:
    def __init__(self, *, state_path=None, bind_account=False, require_account_link=False):
        self.bind_account = bind_account
        self.require_account_link = require_account_link
        self._sync_lock = threading.RLock()
        self.state_path = (
            pathlib.Path(state_path)
            if state_path
            else state_directory(HERE) / "client-import-state.json"
        )
        self.state = _read_json(self.state_path, {"cursor": 0, "exhausted": False, "lastRecent": 0})
        catalog = json.loads((HERE / "assets" / "champions.json").read_text(encoding="utf-8"))[
            "data"
        ]
        self.champions = {int(v["key"]): k for k, v in catalog.items()}

    def request(self, endpoint, *, method="GET", body=None):
        lock = league_lockfile().read_text().split(":")
        auth = base64.b64encode(("riot:" + lock[3]).encode()).decode()
        headers = {"Authorization": "Basic " + auth}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"https://127.0.0.1:{lock[2]}" + endpoint,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
            method=method,
        )
        with urllib.request.urlopen(
            request, context=ssl._create_unverified_context(), timeout=30
        ) as response:
            payload = response.read()
            return json.loads(payload) if payload else None

    def _initialize_sync(self, now):
        if self.state.get("syncMode") == "incremental-v1":
            return False
        bootstrap = self.bind_account and not self.state_path.exists()
        self.state = {
            "syncMode": "incremental-v1",
            "syncSince": now,
            "initializedAt": now,
            "lastRecent": now,
            "syncMatchIds": [],
            **{key: self.state[key] for key in ("summonerId", "puuid") if self.state.get(key)},
        }
        if bootstrap:
            self.state["bootstrapPending"] = True
        self.state["lastSync"] = {
            "imported": 0,
            "status": "baseline_recorded",
            "syncSince": now,
            "checkedAt": now,
            "changedIds": [],
            "addedIds": [],
            "updatedIds": [],
        }
        _atomic_json(self.state_path, self.state)
        return True

    @staticmethod
    def completed_at(game):
        value = game.get("gameCreationDate") or game.get("gameCreation")
        if isinstance(value, str):
            at = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if at.tzinfo is None:
                raise ValueError("Game timestamp needs a timezone")
            start = at.timestamp()
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            start = value / 1000
        else:
            raise ValueError("Missing game creation time")
        return start + float(game["gameDuration"])

    def session_game(self, known):
        """The list can be stale after a match; its direct game lookup is independent."""
        try:
            session = self.request("/lol-gameflow/v1/session")
            game_id = session.get("gameData", {}).get("gameId")
            if (
                session.get("phase")
                not in ("Lobby", "EndOfGame", "PreEndOfGame", "WaitingForStats", "GameEnd")
                or not game_id
            ):
                return None, None
            if any(match_id.endswith("_" + str(game_id)) for match_id in known):
                return None, None
            try:
                return self.request("/lol-match-history/v1/games/" + str(game_id)), None
            except OSError, ValueError:
                return None, game_id
        except OSError, ValueError:
            return None, None

    def refresh(self, *, force=False):
        with self._sync_lock:
            return self._refresh(force=force)

    def connect_account(self):
        with self._sync_lock:
            if self.state.get("puuid"):
                return
            current = self.request("/lol-summoner/v1/current-summoner")
            puuid, summoner_id = current["puuid"], current["summonerId"]
            if not puuid or self.state.get("summonerId") not in (None, summoner_id):
                raise ValueError("League is signed into another account.")
            self.state.update(puuid=puuid, summonerId=summoner_id)
            _atomic_json(self.state_path, self.state)

    def _remember_summoner(self, current):
        name = summoner_name(current)
        if name and name != self.state.get("summonerName"):
            self.state["summonerName"] = name
            _atomic_json(self.state_path, self.state)

    def _import_current_patch(self, current, until):
        def patch_number(version):
            match = re.match(r"^(\d+)\.(\d+)(?:\.|$)", str(version))
            return tuple(map(int, match.groups())) if match else None

        config = self.request("/lol-replays/v1/configuration")
        current_patch = (
            patch_number(config.get("gameVersion")) if isinstance(config, dict) else None
        )
        if current_patch is None:
            raise ValueError("League did not report the current game patch")

        start = 0
        seeded = set()
        added = []
        updated = []
        while True:
            page = self.request(
                f"/lol-match-history/v1/products/lol/{current['puuid']}/matches?begIndex={start}&endIndex={start + 99}"
            )["games"]
            # Some client builds expose only the first page of recent history.
            if start and page.get("gameIndexBegin") == 0:
                break
            if page.get("gameIndexBegin", start) != start:
                raise ValueError("Client ignored first-run page range")
            games = page["games"]
            reached_older_patch = False
            for game in games:
                patch = patch_number(game.get("gameVersion"))
                if patch is None:
                    continue
                reached_older_patch |= patch < current_patch
                if patch != current_patch or self.completed_at(game) > until:
                    continue
                identity = f"{game['platformId']}_{game['gameId']}"
                if identity in seeded:
                    continue
                exists = (HERE / "cache/matches" / (identity + ".json")).exists()
                if self.merge(game, current):
                    (updated if exists else added).append(identity)
                seeded.add(identity)
            if reached_older_patch or len(games) < 100:
                break
            start += len(games)

        report = {
            "imported": len(added) + len(updated),
            "status": "up_to_date",
            "checkedAt": until,
            "addedIds": added,
            "updatedIds": updated,
            "changedIds": sorted(seeded),
        }
        self.state.update(
            bootstrapPending=False, summaryOnlyMatchIds=sorted(seeded), lastSync=report
        )
        _atomic_json(self.state_path, self.state)
        return report

    def _refresh(self, *, force=False):
        until = time.time()
        # First open establishes a durable baseline, including while offline.
        if self._initialize_sync(until):
            return self.state["lastSync"]
        try:
            if self.bind_account:
                if self.require_account_link and not self.state.get("puuid"):
                    return {"imported": 0, "status": "account_unbound"}
                current = self.request("/lol-summoner/v1/current-summoner")
                puuid = current["puuid"]
                linked = self.state.get("puuid")
                if linked and linked != puuid:
                    return {"imported": 0, "status": "account_mismatch"}
                if linked is None and self.state.get("summonerId") not in (
                    None,
                    current["summonerId"],
                ):
                    return {"imported": 0, "status": "account_mismatch"}
                if self.state.get("puuid") is None:
                    self.state.update(puuid=puuid, summonerId=current["summonerId"])
                    _atomic_json(self.state_path, self.state)
                self._remember_summoner(current)
            if self.state.get("bootstrapPending"):
                return self._import_current_patch(current, until)
            if not force and until - self.state.get("lastRecent", 0) < (
                5 if self.state.get("pendingGameId") else 30
            ):
                return {"imported": 0, "status": "up_to_date", "skipped": True}
            if not self.bind_account:
                current = self.request("/lol-summoner/v1/current-summoner")
            name = summoner_name(current)
            if not self.bind_account and self.state.get("summonerId") not in (
                None,
                current["summonerId"],
            ):
                self.state = {}
                self._initialize_sync(until)
                self.state["summonerId"] = current["summonerId"]
                self.state["summonerName"] = name
                _atomic_json(self.state_path, self.state)
                return self.state["lastSync"]
            self.state["summonerId"] = current["summonerId"]
            if name:
                self.state["summonerName"] = name
            since = self.state["syncSince"]
            start = 0
            count = 0
            known = set(self.state.get("syncMatchIds", []))
            summary_only = set(self.state.get("summaryOnlyMatchIds", []))
            added = []
            updated = []

            def merge_game(game):
                nonlocal count
                identity = f"{game['platformId']}_{game['gameId']}"
                existed = (HERE / "cache/matches" / (identity + ".json")).exists()
                if self.merge(game, current):
                    count += 1
                    (updated if existed else added).append(identity)
                known.add(identity)

            while True:
                response = self.request(
                    f"/lol-match-history/v1/products/lol/{current['puuid']}/matches?begIndex={start}&endIndex={start + 99}"
                )
                page = response["games"]
                games = page["games"]
                if page.get("gameIndexBegin", start) != start:
                    raise ValueError("Client ignored incremental page range")
                reached_cutoff = False
                for game in games:
                    completed = self.completed_at(game)
                    if completed <= since:
                        reached_cutoff = True
                    identity = f"{game['platformId']}_{game['gameId']}"
                    # Reconcile delayed results in the recent page, while keeping
                    # the original no-backfill boundary and durable ID deduplication.
                    if (
                        completed <= self.state["initializedAt"]
                        or completed > until
                        or identity in known
                        or identity in summary_only
                    ):
                        continue
                    merge_game(game)
                if reached_cutoff or len(games) < 100:
                    break
                start += len(games)
            session_game, pending = self.session_game(known | summary_only)
            if session_game:
                completed = self.completed_at(session_game)
                identity = f"{session_game['platformId']}_{session_game['gameId']}"
                if self.state["initializedAt"] < completed <= until and identity not in known:
                    merge_game(session_game)
                elif completed > until:
                    pending = session_game["gameId"]
            report = {
                "imported": count,
                "status": "waiting_for_result" if pending else "up_to_date",
                "syncSince": until,
                "checkedAt": until,
                "addedIds": added,
                "updatedIds": updated,
                "changedIds": added + updated,
                "pendingGameId": pending,
            }
            self.state.update(pendingGameId=pending, lastSync=report)
            # Only commit the watermark after every page and merge succeeds.
            self.state.update(syncSince=until, lastRecent=until, syncMatchIds=sorted(known))
            _atomic_json(self.state_path, self.state)
            return report
        except (OSError, ValueError, KeyError, TypeError) as error:
            report = {
                "imported": 0,
                "status": "client_offline",
                "error": type(error).__name__,
                "checkedAt": until,
            }
            self.state["lastSync"] = report
            _atomic_json(self.state_path, self.state)
            return report

    def merge(self, game, current):
        match_id = f"{game['platformId']}_{game['gameId']}"
        path = HERE / "cache" / "matches" / (match_id + ".json")
        existing = _read_json(path, None)
        identities = {p["participantId"]: p["player"] for p in game["participantIdentities"]}
        participants = []
        self_id = None
        for raw in game["participants"]:
            identity = identities.get(raw["participantId"], {})
            stats = raw["stats"]
            champion = self.champions.get(raw["championId"])
            if not champion:
                raise ValueError("Unknown champion in match history")
            p = {
                "id": raw["participantId"],
                "champion": champion,
                "summonerName": identity.get("gameName")
                or identity.get("summonerName")
                or "Unknown player",
                "team": raw["teamId"],
                "kills": stats["kills"],
                "deaths": stats["deaths"],
                "assists": stats["assists"],
                "championDamage": stats["totalDamageDealtToChampions"],
                "win": bool(stats["win"]),
            }
            participants.append(p)
            if identity.get("summonerId") == current["summonerId"]:
                self_id = p["id"]
        details = normalize_details(game)
        if existing:
            before = copy.deepcopy(existing)
            actual = existing["summary"]["participants"]
            client_self = next((p for p in participants if p["id"] == self_id), None)
            matches = [
                p
                for p in actual
                if client_self
                and p["summonerName"] == client_self["summonerName"]
                and p["champion"] == client_self["champion"]
                and p["team"] == client_self["team"]
            ]
            if len(matches) == 1:
                existing["summary"]["selfParticipantId"] = matches[0]["id"]
            details = remap_details(details, participants, actual)
            details = merge_details(details, existing["summary"].get("details"))
            existing["summary"].update(
                playedAt=game.get("gameCreationDate"),
                queueId=game.get("queueId"),
                mapId=game.get("mapId"),
                details=details,
            )
            if existing != before:
                publish_match(path, existing)
                return True
            return False
        doc = {
            "schema": "league-match/v1",
            "matchId": match_id,
            "source": {
                "replaySha256": None,
                "build": game.get("gameVersion", "unknown"),
                "adapterId": "league-client-summary",
                "adapterRevision": "1",
                "processedAt": datetime.now(UTC).isoformat(),
            },
            "summary": {
                "durationSeconds": game["gameDuration"],
                "playedAt": game.get("gameCreationDate"),
                "queueId": game.get("queueId"),
                "mapId": game.get("mapId"),
                "selfParticipantId": self_id,
                "participants": participants,
                "details": details,
            },
            "damage": {"status": "unavailable", "events": [], "validation": {"status": "not_run"}},
            "eliminations": {
                "status": "unavailable",
                "events": [],
                "validation": {"status": "not_run"},
            },
            "progression": {"status": "unavailable", "events": []},
            "analysis": {"spikes": []},
        }
        publish_match(path, doc)
        return True
