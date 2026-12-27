"""Newest-first replay acquisition through the already authenticated League client.

Client contract: request(endpoint) for GET and
request(endpoint, method='POST', body={}) for POST. No launch/watch endpoints.
One owner calls tick periodically; it never sleeps or edits match documents.
"""

import json
import re
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path


class ReplayAcquirer:
    def __init__(self, client, state_path, replay_roots=()):
        self.client = client
        self.path = Path(state_path)
        self.roots = [Path(root) for root in replay_roots]
        try:
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if self.state.get("schema") != "replay-acquisition/v1":
                raise ValueError("Unsupported acquisition state")
        except FileNotFoundError:
            self.state = {
                "schema": "replay-acquisition/v1",
                "matches": {},
                "active": None,
                "quotaUntil": None,
                "retryAfter": None,
            }
        if self.state.get("destinationFolder"):
            folder = Path(self.state["destinationFolder"])
            if folder not in self.roots:
                self.roots.append(folder)

    def _save(self, now):
        self.state["updatedAt"] = now.isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        from match_history.storage.match_updates import published

        published(self.path.parent.parent / "cache/matches" / "*")

    def _existing(self, identity):
        name = identity.replace("_", "-") + ".rofl"
        return any(
            (root / name).is_file() and (root / name).stat().st_size > 0 for root in self.roots
        )

    def _quota(self, now, identity):
        tomorrow = (now + timedelta(days=1)).date()
        self.state["quotaUntil"] = datetime.combine(
            tomorrow, datetime.min.time(), tzinfo=UTC
        ).isoformat()
        self.state["active"] = None
        self._save(now)
        return {"status": "quota", "matchId": identity, "retryAt": self.state["quotaUntil"]}

    def _park(self, active, now, status, remote_state, seconds=300):
        record = {
            "status": status,
            "remoteState": remote_state,
            "build": active["build"],
            "metadataBuild": active.get("metadataBuild", active["build"]),
            "observedAt": now.isoformat(),
            "retryAt": (now + timedelta(seconds=seconds)).isoformat(),
        }
        self.state["matches"][active["matchId"]] = record
        self.state["active"] = None
        self._save(now)
        return {
            "status": status,
            "remoteState": remote_state,
            "matchId": active["matchId"],
            "retryAt": record["retryAt"],
        }

    def _create_metadata(self, active):
        self.client.request(
            f"/lol-replays/v1/metadata/{active['gameId']}/create/gameVersion/{active.get('metadataBuild', active['build'])}/gameType/MATCHED_GAME/queueId/{active['queueId']}",
            method="POST",
            body={},
        )

    def _poll(self, active, now):
        identity = active["matchId"]
        gid = active["gameId"]
        endpoint = "/lol-replays/v1/metadata/" + gid
        try:
            metadata = self.client.request(endpoint)
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            error.close()
            metadata = None
        if metadata is None:
            if active.get("metadataBuild", active["build"]) != active["build"]:
                active["compatibilityMetadataRetried"] = True
                self._save(now)
            self._create_metadata(active)
            metadata = self.client.request(endpoint)
        status = metadata["state"]
        if (
            status == "incompatible"
            and active.get("metadataBuild", active["build"]) != active["build"]
            and not active.get("compatibilityMetadataRetried")
        ):
            active["compatibilityMetadataRetried"] = True
            self._save(now)
            self._create_metadata(active)
            metadata = self.client.request(endpoint)
            status = metadata["state"]
        if status in ("incompatible", "unsupported"):
            return self._park(active, now, status, status, 86400)
        if status in ("missingOrExpired", "lost"):
            return self._park(active, now, "unavailable", status, 86400)
        if status == "watch" and self._existing(identity):
            self.state["matches"][identity] = {
                "status": "downloaded",
                "build": active["build"],
                "metadataBuild": active.get("metadataBuild", active["build"]),
                "observedAt": now.isoformat(),
            }
            self.state["active"] = None
            self._save(now)
            return {"status": "downloaded", "matchId": identity}
        # League can acknowledge a POST as downloading, then report quota on
        # the next poll. Only a new attempt may probe stale quota metadata.
        if status == "maxLimitReached" and active.get("lastRequestAt"):
            return self._quota(now, identity)
        if status in ("download", "watch", "retryDownload", "maxLimitReached"):
            if active.get("lastRequestAt"):
                return self._park(active, now, "retryable_state", status)
            # Persist intent before POST. A resumed tick polls first, so an
            # already-running download is never started again after a crash.
            active["phase"] = "download-requested"
            active["lastRequestAt"] = now.isoformat()
            self._save(now)
            response = self.client.request(
                f"/lol-replays/v1/rofls/{gid}/download", method="POST", body={}
            )
            if isinstance(response, dict) and response.get("state") == "maxLimitReached":
                return self._quota(now, identity)
            metadata = self.client.request(endpoint)
            if metadata["state"] == "maxLimitReached":
                return self._quota(now, identity)
            if metadata["state"] in ("missingOrExpired", "lost"):
                return self._park(active, now, "unavailable", metadata["state"], 86400)
            active["lastState"] = metadata["state"]
        elif status in ("downloading", "checking", "found"):
            if now - datetime.fromisoformat(active["startedAt"]) >= timedelta(seconds=180):
                return self._park(active, now, "retryable_state", status)
            active["lastState"] = status
        else:
            return self._park(active, now, "retryable_state", status)
        active["nextPollAt"] = (now + timedelta(seconds=5)).isoformat()
        progress = metadata.get("downloadProgress")
        if not isinstance(progress, (int, float)) or not 0 <= progress <= 100:
            progress = None
        active["downloadProgress"] = progress
        self._save(now)
        return {"status": active["lastState"], "matchId": identity, "downloadProgress": progress}

    def tick(self, matches, *, now=None, max_starts=1, preferred_ids=(), ordered=False):
        """Advance at most one active download; starts <=1 new game per tick.

        matches is the read-only cache index's matches list. Its historical
        build is preserved separately from the current-version LCU metadata.
        The importer must verify the raw replay's actual build and counters.
        Pass max_starts=0
        to poll existing work while preventing new requests. Quota retries are
        held until the next UTC date only after explicit maxLimitReached.
        """
        now = now or datetime.now(UTC)
        if now.tzinfo is None:
            raise ValueError("Acquisition time must include timezone")
        now = now.astimezone(UTC)
        for key, status in [("quotaUntil", "quota"), ("retryAfter", "backoff")]:
            until = self.state.get(key)
            if until and now < datetime.fromisoformat(until):
                return {"status": status, "retryAt": until}
            if until:
                self.state[key] = None
        active = self.state.get("active")
        if (
            active
            and active.get("nextPollAt")
            and now < datetime.fromisoformat(active["nextPollAt"])
        ):
            return {"status": active.get("lastState", "pending"), "matchId": active["matchId"]}
        try:
            if not active:
                if max_starts <= 0:
                    return {"status": "idle"}
                config = self.client.request("/lol-replays/v1/configuration")
                if not config.get("isLoggedIn") or not config.get("isReplaysEnabled"):
                    return {"status": "client_unavailable"}
                folder = Path(self.client.request("/lol-replays/v1/rofls/path"))
                if folder not in self.roots:
                    self.roots.append(folder)
                self.state["destinationFolder"] = str(folder)
                metadata_build = config["gameVersion"]
                eligible = []
                for match in matches:
                    identity = match["matchId"]
                    build = match["build"]
                    if self._existing(identity):
                        continue
                    if not re.fullmatch(r"[A-Z0-9]+_\d+", identity) or not re.fullmatch(
                        r"\d+(?:\.\d+){3}", build
                    ):
                        continue
                    prior = self.state["matches"].get(identity, {})
                    if prior.get("retryAt") and now < datetime.fromisoformat(prior["retryAt"]):
                        continue
                    eligible.append(match)
                if not eligible:
                    return {"status": "idle"}
                match = (
                    eligible[0]
                    if ordered
                    else max(
                        eligible,
                        key=lambda m: (
                            m["matchId"] in preferred_ids,
                            m["summary"].get("playedAt") or "",
                        ),
                    )
                )
                identity = match["matchId"]
                queue = match["summary"]["queueId"]
                if not isinstance(queue, int) or isinstance(queue, bool) or queue < 0:
                    raise ValueError("Invalid replay queue")
                active = {
                    "matchId": identity,
                    "gameId": identity.split("_")[1],
                    "build": match["build"],
                    "metadataBuild": metadata_build,
                    "queueId": queue,
                    "phase": "metadata",
                    "startedAt": now.isoformat(),
                }
                self.state["active"] = active
                self._save(now)
            return self._poll(active, now)
        except (OSError, ValueError, KeyError) as error:
            if isinstance(error, urllib.error.HTTPError):
                error.close()
            self.state["retryAfter"] = (now + timedelta(seconds=60)).isoformat()
            self._save(now)
            return {
                "status": "retryable_error",
                "error": type(error).__name__,
                "retryAt": self.state["retryAfter"],
            }
