"""Persistent, explicit per-game import requests; no historical discovery."""

import math
import statistics
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from match_history.runtime_paths import league_lockfile
from match_history.storage.library import _atomic_json, _read_json


class ImportRequests:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        state = _read_json(self.path, {"matches": {}})
        self.matches = state.get("matches", {})
        self.timings = state.get("stageTimings", {})
        self._timed_stages = {}
        self._seen_at = {}
        self._published_readiness = {}

    def _save(self):
        _atomic_json(
            self.path,
            {"schema": "manual-imports/v1", "matches": self.matches, "stageTimings": self.timings},
        )

    def _notify(self, identities):
        from match_history.storage.match_updates import published

        for identity in identities:
            published(self.path.parent / "matches" / (identity + ".json"))

    def ids(self):
        with self.lock:
            return {key for key, row in self.matches.items() if not row.get("automatic")}

    def track_automatic(self, identities):
        # Observe the sync queue without giving it manual priority or resetting retry times.
        with self.lock:
            added = []
            for identity in identities:
                if identity not in self.matches:
                    self.matches[identity] = {"requestedAt": time.time(), "automatic": True}
                    added.append(identity)
            if added:
                self._save()
        self._notify(added)

    def enqueue(self, match_id):
        with self.lock:
            previous = self.matches.get(match_id)
            if (
                previous
                and previous.get("stage") in ("queued", "analyzing", "downloading")
                and not previous.get("error")
            ):
                return
            self.matches[match_id] = {"requestedAt": time.time()}
            self._timed_stages.pop(match_id, None)
            self._save()
        self._notify([match_id])

    def mark_errors(self, errors):
        with self.lock:
            changed = []
            for error in errors:
                identity = error["matchId"]
                if identity in self.matches:
                    message = error.get("reason", "Could not analyze this replay")
                    if self.matches[identity].get("error") != message:
                        self.matches[identity]["error"] = message
                        changed.append(identity)
            if changed:
                self._save()
        self._notify(changed)

    def requested_at(self, identity):
        with self.lock:
            record = self.matches.get(identity, {})
            return 0 if record.get("automatic") else record.get("requestedAt", 0)

    def _published_ready(self, identity):
        path = self.path.parent / "matches" / (identity + ".json")
        try:
            stat = path.stat()
        except OSError:
            self._published_readiness.pop(identity, None)
            return False
        revision = (stat.st_mtime_ns, stat.st_size)
        previous = self._published_readiness.get(identity)
        if previous and previous[0] == revision:
            return previous[1]
        document = _read_json(path, {})
        damage = document.get("damage", {})
        ready = (
            document.get("schema") == "league-match/v1"
            and document.get("matchId") == identity
            and damage.get("status") in ("available", "partial")
            and bool(damage.get("events"))
        )
        self._published_readiness[identity] = (revision, ready)
        return ready

    def _progress(self, identity, status, row, active, now):
        record = self.matches[identity]
        previous = record.get("stage")
        changed = previous != status
        duration = row.get("summary", {}).get("durationSeconds")
        if changed:
            tracked = self._timed_stages.pop(identity, None)
            if (
                tracked
                and tracked[0] == previous
                and status in ("analyzing", "ready")
                and now - self._seen_at.get(identity, 0) <= 30
            ):
                elapsed = now - tracked[1]
                if previous in ("downloading", "analyzing") and elapsed > 0:
                    sample = {"seconds": elapsed}
                    if isinstance(duration, (int, float)) and duration > 0:
                        sample["matchSeconds"] = duration
                    self.timings[previous] = (self.timings.get(previous, []) + [sample])[-30:]
            started = now
            if status == "downloading" and active.get("startedAt"):
                try:
                    started = min(now, datetime.fromisoformat(active["startedAt"]).timestamp())
                except ValueError, TypeError:
                    pass
            record.update(stage=status, stageStartedAt=started)
            if status in ("ready", "failed", "unavailable"):
                record["completedAt"] = now
            else:
                record.pop("completedAt", None)
            if status in ("downloading", "analyzing"):
                self._timed_stages[identity] = (status, started)
        self._seen_at[identity] = now
        requested = record.get("requestedAt", now)
        end = record.get("completedAt", now)
        elapsed = max(0, end - requested)
        stage_elapsed = max(0, end - record["stageStartedAt"])
        remaining = None
        source = None
        progress = (
            active.get("downloadProgress")
            if status == "downloading" and active.get("matchId") == identity
            else None
        )
        if (
            isinstance(progress, bool)
            or not isinstance(progress, (int, float))
            or not math.isfinite(progress)
            or not 0 <= progress <= 100
        ):
            progress = None
        if status == "downloading" and progress and progress < 100 and stage_elapsed >= 2:
            remaining = stage_elapsed * (100 - progress) / progress
            source = "download-progress"
        elif status in ("downloading", "analyzing"):
            estimates = []
            for sample in self.timings.get(status, []):
                seconds = sample.get("seconds")
                if (
                    not isinstance(seconds, (int, float))
                    or not math.isfinite(seconds)
                    or seconds <= 0
                ):
                    continue
                if (
                    status == "analyzing"
                    and isinstance(duration, (int, float))
                    and duration > 0
                    and sample.get("matchSeconds", 0) > 0
                ):
                    seconds *= duration / sample["matchSeconds"]
                estimates.append(seconds)
            if estimates:
                remaining = statistics.median(estimates) - stage_elapsed
                source = "recent-stage-timings"
        label = None
        if status in ("downloading", "analyzing"):
            label = "Estimatingâ€¦"
            if remaining is not None and remaining <= 0:
                remaining = None
                label = "Taking longer than usual"
            elif remaining is not None:
                label = (
                    "Based on download progress"
                    if source == "download-progress"
                    else "Based on recent analyses"
                )
        return {
            "requestedAt": requested,
            "stageStartedAt": record["stageStartedAt"],
            "elapsedSeconds": round(elapsed, 1),
            "stageElapsedSeconds": round(stage_elapsed, 1),
            "estimatedRemainingSeconds": round(remaining, 1) if remaining is not None else None,
            "estimateSource": source,
            "estimateLabel": label,
            "downloadProgress": progress,
        }, changed

    def report(self, index, acquirer):
        with self.lock:
            rows = {m["matchId"]: m for m in index["matches"]}
            result = {}
            changed = []
            now = datetime.now(UTC)
            timestamp = time.time()
            quota = acquirer.state.get("quotaUntil")
            quota = quota if quota and datetime.fromisoformat(quota) > now else None
            retry = acquirer.state.get("retryAfter")
            retry = retry if retry and datetime.fromisoformat(retry) > now else None
            for identity in self.matches:
                row = rows.get(identity)
                if not row:
                    continue
                active = acquirer.state.get("active") or {}
                prior = acquirer.state.get("matches", {}).get(identity, {})
                if row.get("damageInstancesReady") or self._published_ready(identity):
                    status, message = "ready", "Analysis ready"
                elif self.matches[identity].get("error"):
                    status, message = (
                        "failed",
                        "Analysis failed: " + self.matches[identity]["error"],
                    )
                elif active.get("matchId") == identity:
                    status, message = "downloading", "Downloading replayâ€¦"
                elif prior.get("status") in ("unavailable", "incompatible", "unsupported"):
                    status, message = (
                        "unavailable",
                        "Replay unavailable or incompatible with the current client",
                    )
                elif acquirer._existing(identity):
                    from match_history.replay.damage_current import SUPPORTED_BUILDS

                    status, message = (
                        ("analyzing", "Analyzing replayâ€¦")
                        if row["build"] in SUPPORTED_BUILDS
                        else (
                            "unavailable",
                            "Detailed analysis is not supported for this replay build",
                        )
                    )
                elif quota:
                    resume = datetime.fromisoformat(quota).astimezone().strftime("%b %d at %H:%M")
                    status, message = "waiting", f"League replay limit reached. Retrying {resume}."
                elif not league_lockfile().exists():
                    status, message = "waiting", "Open League of Legends to download this replay"
                elif prior.get("status") == "retryable_state":
                    status, message = "waiting", "Replay is not ready; retrying automatically"
                else:
                    status, message = "queued", "Queued for download and analysis"
                progress, transitioned = self._progress(identity, status, row, active, timestamp)
                result[identity] = {"status": status, "message": message, **progress}
                if transitioned:
                    changed.append(identity)
            if changed:
                self._save()
        self._notify(changed)
        # Riot patch 26.23 sets 50/day. League reports exhaustion, not a balance.
        day = now.date().isoformat()
        used = sum(
            item.get("status") == "downloaded" and str(item.get("observedAt")).startswith(day)
            for item in acquirer.state.get("matches", {}).copy().values()
        )
        return {
            "matches": result,
            "retryAt": quota or retry,
            "observedAt": timestamp,
            "replayAllowance": {
                "remaining": 0 if quota else max(0, 50 - used),
                "limited": bool(quota),
            },
        }
