"""Import saved replay summaries into the versioned local match library."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import struct
import threading
import time
import uuid
from compression import zstd
from datetime import UTC, datetime
from pathlib import Path

from match_history.league.match_details import (
    merge_details,
    normalize_footer_details,
    remap_details,
)
from match_history.runtime_paths import state_directory

SCHEMA = "league-match/v1"
FOOTER_ADAPTER = "rofl-footer"
FOOTER_REVISION = "1"
FOOTER_DETAILS_REVISION = "4"
MAX_FOOTER_BYTES = 4 * 1024 * 1024


def _utc(timestamp=None):
    return datetime.fromtimestamp(time.time() if timestamp is None else timestamp, UTC).isoformat()


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    try:
        if path.read_text(encoding="utf-8") == payload:
            return False
    except OSError:
        pass
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".part")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(6):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        if temporary.exists():
            temporary.unlink()
    return True


def _atomic_json(path, value):
    if isinstance(value, dict) and value.get("schema") == SCHEMA:
        raise ValueError(
            "Use publish_match() so normalized data and derived analysis are published together"
        )
    if not _write_json(path, value):
        return
    if path.name == "index.json":
        from match_history.storage.match_updates import published

        published(path.parent / "matches" / "*")


def publish_match(path, document, *, replay_path=None):
    """The sole publication boundary for the UI's versioned match cache."""
    if document.get("schema") != SCHEMA:
        raise ValueError("Expected a normalized league-match/v1 document")
    from match_history.analysis.ks import analyze_ks
    from match_history.analysis.spikes import REVISION as SPIKE_REVISION
    from match_history.analysis.spikes import analyze_spikes

    analysis = document.setdefault("analysis", {})
    analysis["ks"] = analyze_ks(document)
    if document["damage"].get("representation") != "samples":
        analysis.update(spikes=analyze_spikes(document), spikeRevision=SPIKE_REVISION)
    from match_history.analysis.augment_damage import analyze_augment_damage

    if replay_path is not None:
        from match_history.analysis.augment_trackers import attach_recorded_trackers

        attach_recorded_trackers(document, replay_path)
    analysis["augmentDamage"] = analyze_augment_damage(document)
    document.pop("ui", None)
    if _write_json(path, document):
        from match_history.storage.match_updates import published

        published(path)


def _read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return fallback


def read_replay_footer(path, self_summoner_id=None):
    """Read only the header and bounded JSON footer, without decoding packets."""
    path = Path(path)
    with path.open("rb") as stream:
        size = stream.seek(0, 2)
        if size < 32:
            raise ValueError("Replay is shorter than its header")
        stream.seek(0)
        header = stream.read(15)
        if header[:4] != b"RIOT" or struct.unpack_from("<H", header, 4)[0] != 2:
            raise ValueError("Unsupported replay container")
        version_length = header[14]
        if not 1 <= version_length <= 80:
            raise ValueError("Invalid replay build length")
        build = stream.read(version_length).decode("ascii")
        if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", build):
            raise ValueError("Invalid replay build")
        stream.seek(-4, 2)
        footer_length = struct.unpack("<I", stream.read(4))[0]
        if (
            not 0 < footer_length <= MAX_FOOTER_BYTES
            or footer_length + 4 + 15 + version_length > size
        ):
            raise ValueError("Incomplete or oversized replay footer")
        stream.seek(-4 - footer_length, 2)
        footer = json.loads(stream.read(footer_length))
    raw_players = footer.get("statsJson")
    raw_players = json.loads(raw_players) if isinstance(raw_players, str) else raw_players
    if not isinstance(raw_players, list) or not raw_players or len(raw_players) > 128:
        raise ValueError("Missing replay participants")
    duration = float(footer["gameLength"]) / 1000
    if not 0 < duration < 24 * 60 * 60:
        raise ValueError("Invalid replay duration")
    players = []
    for index, raw in enumerate(raw_players, 1):
        team = int(raw["TEAM"])
        if team <= 0:
            raise ValueError("Invalid participant team")
        champion = raw.get("SKIN")
        if not isinstance(champion, str) or not re.fullmatch(r"[A-Za-z0-9]+", champion):
            raise ValueError("Invalid champion key")
        result = str(raw.get("WIN", "")).lower()
        if result not in {"win", "fail", "leaverfail", "true", "false", "1", "0"}:
            raise ValueError("Missing participant match result")
        player = {
            "id": index,
            "champion": champion,
            "summonerName": str(
                raw.get("RIOT_ID_GAME_NAME") or raw.get("NAME") or "Unknown player"
            ),
            "team": team,
            "kills": int(raw.get("CHAMPIONS_KILLED", 0)),
            "deaths": int(raw.get("NUM_DEATHS", 0)),
            "assists": int(raw.get("ASSISTS", 0)),
            "championDamage": int(float(raw.get("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", 0))),
            "win": result in {"win", "true", "1"},
        }
        if any(player[key] < 0 for key in ("kills", "deaths", "assists", "championDamage")):
            raise ValueError("Negative participant statistic")
        players.append(player)
    details = normalize_footer_details(raw_players, build)
    from match_history.replay.replay_appearance import decode_appearance

    try:
        appearance = decode_appearance(path, players)
    except (ValueError, zstd.ZstdError) as error:
        appearance = None
        details["appearance"] = {"status": "unavailable", "reason": str(error)}
    if appearance:
        skins = {p["id"]: p["skinId"] for p in appearance["players"] if p["skinId"] is not None}
        for player in details["players"]:
            if player["id"] in skins:
                player["skinId"] = skins[player["id"]]
        details["appearance"] = {
            "status": "available",
            "source": appearance["source"],
            "build": appearance["build"],
        }
    own_ids = [
        index
        for index, raw in enumerate(raw_players, 1)
        if self_summoner_id is not None and str(raw.get("SUMMONER_ID", "")) == str(self_summoner_id)
    ]
    return build, {
        "durationSeconds": duration,
        "playedAt": None,
        "queueId": None,
        "mapId": None,
        "selfParticipantId": own_ids[0] if len(own_ids) == 1 else None,
        "participants": players,
        "details": details,
    }


def _hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _summary_document(match_id, build, digest, summary):
    return {
        "schema": SCHEMA,
        "matchId": match_id,
        "source": {
            "replaySha256": digest,
            "build": build,
            "adapterId": FOOTER_ADAPTER,
            "adapterRevision": FOOTER_REVISION,
            "processedAt": _utc(),
        },
        "summary": summary,
        "damage": {"status": "unavailable", "events": [], "validation": {"status": "not_run"}},
        "eliminations": {
            "status": "unavailable",
            "events": [],
            "validation": {"status": "not_run"},
        },
        "progression": {"status": "unavailable", "events": []},
        "analysis": {"spikes": []},
    }


def _match_id(path, digest):
    match = re.fullmatch(r"([A-Za-z0-9]+)[-_](\d+)", path.stem)
    return f"{match[1].upper()}_{match[2]}" if match else "LOCAL_" + digest[:24]


def _timeline_available(document):
    return document.get("damage", {}).get("status") in {"available", "partial"}


def _history_row(document, metadata, graph_ready):
    match_id = document["matchId"]
    row = {
        "matchId": match_id,
        "build": document["source"]["build"],
        "savedAt": metadata.get("savedAt"),
        "summary": {key: value for key, value in document["summary"].items() if key != "details"},
        "damageStatus": document["damage"]["status"],
        "damageInstancesReady": graph_ready and bool(document["damage"].get("events")),
        "eliminationStatus": document["eliminations"]["status"],
        "progressionStatus": document.get("progression", {}).get("status", "unavailable"),
        "ks": {key: document["analysis"]["ks"][key] for key in ("status", "threshold", "players")},
        "graphReady": graph_ready,
        "href": f"matches/{match_id}.html",
        "documentHref": f"cache/matches/{match_id}.json",
    }
    return row


class ReplayLibrary:
    """The sole writer for a library's match documents and derived index."""

    def __init__(self, output_dir, replay_dirs, decoder=None):
        self._refresh_lock = threading.RLock()
        self._index_lock = threading.RLock()
        self._archived_rows = {}
        self.output_dir = Path(output_dir).resolve()
        self.replay_dirs = tuple(
            dict.fromkeys([*(Path(p).resolve() for p in replay_dirs), self.output_dir / "replays"])
        )
        self.decoder = decoder
        self.self_summoner_id = None
        self.cache_dir = self.output_dir / "cache"
        self.matches_dir = self.cache_dir / "matches"
        self.state_path = state_directory(self.output_dir) / "library-state.json"
        state = _read_json(self.state_path, {})
        self.state = state if state.get("outputDir") == str(self.output_dir) else {}
        self.state.setdefault("outputDir", str(self.output_dir))
        self.state.setdefault("files", {})
        self.state.setdefault("matches", {})

    def refresh_index(self, match_ids):
        """Publish newly synced summaries without scanning or rendering the archive."""
        if not match_ids:
            return
        with self._index_lock:
            index = _read_json(
                self.cache_dir / "index.json",
                {"schema": "league-history/v1", "matches": [], "errorCount": 0},
            )
            rows = {row["matchId"]: row for row in index["matches"]}
            for match_id in match_ids:
                document = _read_json(self.matches_dir / (match_id + ".json"), None)
                if not document:
                    continue
                metadata = self.state["matches"].get(
                    match_id, {"savedAt": document["source"].get("processedAt")}
                )
                graph_ready = _timeline_available(document)
                rows[match_id] = _history_row(document, metadata, graph_ready)
            index["matches"] = sorted(
                rows.values(),
                key=lambda row: row["summary"].get("playedAt") or row.get("savedAt") or "",
                reverse=True,
            )
            index["updatedAt"] = _utc()
            _atomic_json(self.cache_dir / "index.json", index)

    def _reuse_document(self, existing, digest, build):
        source = existing.get("source", {})
        if (
            existing.get("schema") != SCHEMA
            or source.get("replaySha256") != digest
            or source.get("build") != build
        ):
            return False
        desired_id = getattr(self.decoder, "adapter_id", None)
        desired_revision = getattr(self.decoder, "adapter_revision", None)
        if self.decoder and desired_id is not None and source.get("adapterId") != desired_id:
            return False
        if (
            self.decoder
            and desired_revision is not None
            and source.get("adapterRevision") != str(desired_revision)
        ):
            return False
        return True

    def _archive_replay(self, path, match_id, digest):
        archive = self.output_dir / "replays"
        archive.mkdir(parents=True, exist_ok=True)
        known = self.state.setdefault("replayArchive", {}).get(digest)
        if known:
            target = self.output_dir / known["path"]
            if (
                target.is_file()
                and target.stat().st_size == known["size"]
                and target.stat().st_mtime_ns == known["mtimeNs"]
            ):
                return known["path"]
        target = archive / (match_id.replace("_", "-") + ".rofl")
        if target.exists() and target.resolve() != path.resolve() and _hash_file(target) != digest:
            target = archive / "variants" / match_id / (digest + ".rofl")
            target.parent.mkdir(parents=True, exist_ok=True)
        if target.resolve() != path.resolve() and not target.exists():
            temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".part")
            try:
                shutil.copy2(path, temporary)
                if _hash_file(temporary) != digest:
                    raise ValueError("Replay changed while being archived")
                temporary.replace(target)
            finally:
                if temporary.exists():
                    temporary.unlink()
        if _hash_file(target) != digest:
            raise ValueError("Archived replay checksum differs")
        info = target.stat()
        relative = target.relative_to(self.output_dir).as_posix()
        self.state["replayArchive"][digest] = {
            "path": relative,
            "size": info.st_size,
            "mtimeNs": info.st_mtime_ns,
        }
        return relative

    def backfill_details(self):
        """Read local footers and preserve raw files without decoding or downloading."""
        with self._refresh_lock:
            report = {"localReplays": 0, "updated": 0, "archived": 0, "skipped": 0, "errors": []}
            changed = []
            seen = set()
            for directory in self.replay_dirs:
                for path in sorted(directory.glob("*.rofl")):
                    try:
                        info = path.stat()
                        if getattr(info, "st_file_attributes", 0) & 0x400000:
                            report["skipped"] += 1
                            continue
                        if time.time() - info.st_mtime < 2:
                            report["skipped"] += 1
                            continue
                        build, summary = read_replay_footer(path, self.self_summoner_id)
                        digest = _hash_file(path)
                        identity = _match_id(path, digest)
                        if digest in seen:
                            continue
                        seen.add(digest)
                        report["localReplays"] += 1
                        archive_path = self._archive_replay(path, identity, digest)
                        report["archived"] += 1
                        cached = self.matches_dir / (identity + ".json")
                        document = _read_json(cached, {})
                        if document.get("schema") != SCHEMA:
                            report["skipped"] += 1
                            continue
                        if document["source"].get("replaySha256") not in (None, digest):
                            raise ValueError("Replay does not match the analyzed file")
                        current = document["summary"]
                        observed = remap_details(
                            summary["details"], summary["participants"], current["participants"]
                        )
                        if len(observed["players"]) != len(current["participants"]):
                            raise ValueError("Replay roster does not match the saved match")
                        prior = copy.deepcopy(document)
                        current["details"] = merge_details(observed, current.get("details"))
                        document["source"]["archivePath"] = archive_path
                        document["source"]["archiveSha256"] = digest
                        from match_history.analysis.augment_damage import (
                            REVISION as AUGMENT_REVISION,
                        )

                        if (
                            document != prior
                            or document.get("analysis", {}).get("augmentDamage", {}).get("revision")
                            != AUGMENT_REVISION
                        ):
                            publish_match(cached, document)
                            changed.append(identity)
                            report["updated"] += 1
                    except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
                        report["errors"].append({"file": path.name, "error": str(error)})
            _atomic_json(self.state_path, self.state)
            self.refresh_index(changed)
            return report

    def _decode(self, path, summary_document):
        if not self.decoder:
            return summary_document
        decoded = self.decoder(path, copy.deepcopy(summary_document))
        if decoded is None:
            return summary_document
        if decoded.get("schema") != SCHEMA or decoded.get("matchId") != summary_document["matchId"]:
            raise ValueError("Decoder returned the wrong match document")
        source, expected = decoded.get("source", {}), summary_document["source"]
        if (
            source.get("replaySha256") != expected["replaySha256"]
            or source.get("build") != expected["build"]
        ):
            raise ValueError("Decoder provenance does not match the replay")
        for name in ("damage", "eliminations", "progression"):
            section = decoded.get(name)
            if (
                not isinstance(section, dict)
                or section.get("status") not in {"available", "partial", "unavailable"}
                or not isinstance(section.get("events"), list)
            ):
                raise ValueError(f"Decoder returned an invalid {name} section")
        if (
            decoded.get("summary", {}).get("participants")
            != summary_document["summary"]["participants"]
        ):
            raise ValueError("Decoder changed authoritative final participant statistics")
        return decoded

    def refresh(self, *, match_ids=None):
        with self._refresh_lock:
            return self._refresh(match_ids=match_ids)

    def _refresh(self, *, match_ids=None):
        """Import changed stable files and publish one complete history snapshot."""
        self.matches_dir.mkdir(parents=True, exist_ok=True)
        report = {
            "imported": 0,
            "reused": 0,
            "duplicates": 0,
            "pending": 0,
            "cloudUnavailable": 0,
            "errors": [],
            "matches": 0,
        }
        files = self.state["files"]
        indexed = {}
        seen_sources = set()
        from match_history.analysis.augment_damage import REVISION as AUGMENT_REVISION
        from match_history.analysis.ks import REVISION, analyze_ks
        from match_history.analysis.spikes import REVISION as SPIKE_REVISION
        from match_history.analysis.spikes import analyze_spikes

        def index_document(document, metadata):
            match_id = document["matchId"]
            if match_ids is None or match_id in match_ids:
                if (
                    document.get("analysis", {}).get("augmentDamage", {}).get("revision")
                    != AUGMENT_REVISION
                ):
                    publish_match(self.matches_dir / f"{match_id}.json", document)
                if (
                    document.get("damage", {}).get("representation") != "samples"
                    and document.get("analysis", {}).get("spikeRevision") != SPIKE_REVISION
                ):
                    document.setdefault("analysis", {}).update(
                        spikes=analyze_spikes(document), spikeRevision=SPIKE_REVISION
                    )
                    publish_match(self.matches_dir / f"{match_id}.json", document)
                if document.get("analysis", {}).get("ks", {}).get("revision") != REVISION:
                    document.setdefault("analysis", {})["ks"] = analyze_ks(document)
                    publish_match(self.matches_dir / f"{match_id}.json", document)
            return _history_row(document, metadata, _timeline_available(document))

        for directory in self.replay_dirs:
            if not directory.is_dir():
                continue
            for path in sorted(directory.glob("*.rofl")):
                if match_ids is not None and path.stem.replace("-", "_") not in match_ids:
                    continue
                before = None
                try:
                    before = path.stat()
                    if time.time() - before.st_mtime < 2:
                        report["pending"] += 1
                        continue
                    key = str(path)
                    previous = files.get(key, {})
                    unchanged = (
                        previous.get("size") == before.st_size
                        and previous.get("mtimeNs") == before.st_mtime_ns
                    )
                    identity_changed = (
                        self.self_summoner_id is not None
                        and previous.get("selfSummonerId") != self.self_summoner_id
                    )
                    if unchanged and previous.get("sha256"):
                        digest = previous["sha256"]
                        build, summary = previous["build"], copy.deepcopy(previous["summary"])
                        if (
                            identity_changed
                            or previous.get("detailsRevision") != FOOTER_DETAILS_REVISION
                        ):
                            _, fresh = read_replay_footer(path, self.self_summoner_id)
                            if identity_changed:
                                summary["selfParticipantId"] = fresh["selfParticipantId"]
                            summary["details"] = fresh["details"]
                    else:
                        build, summary = read_replay_footer(path, self.self_summoner_id)
                        digest = _hash_file(path)
                    after = path.stat()
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        report["pending"] += 1
                        continue
                    match_id = _match_id(path, digest)
                    archive_path = self._archive_replay(path, match_id, digest)
                    source_key = (match_id, digest, build)
                    if source_key in seen_sources:
                        if path.parent == self.output_dir / "replays":
                            continue
                        report["duplicates"] += 1
                        if match_id in indexed:
                            indexed[match_id][1]["sourceCount"] += 1
                        files[key] = {
                            "size": after.st_size,
                            "mtimeNs": after.st_mtime_ns,
                            "sha256": digest,
                            "build": build,
                            "summary": summary,
                            "matchId": match_id,
                            "selfSummonerId": self.self_summoner_id,
                            "detailsRevision": FOOTER_DETAILS_REVISION,
                        }
                        continue
                    seen_sources.add(source_key)
                    if match_id in indexed:
                        report["errors"].append(
                            {
                                "file": path.name,
                                "stage": "conflict",
                                "error": "Another source for this match has different replay bytes",
                            }
                        )
                        continue
                    cache_path = self.matches_dir / f"{match_id}.json"
                    existing = _read_json(cache_path, {})
                    if existing.get("source", {}).get("replaySha256") == digest:
                        for field in ("playedAt", "queueId", "mapId"):
                            if existing.get("summary", {}).get(field) is not None:
                                summary[field] = existing["summary"][field]
                        if (
                            not identity_changed
                            and existing.get("summary", {}).get("selfParticipantId") is not None
                        ):
                            summary["selfParticipantId"] = existing["summary"]["selfParticipantId"]
                    if self._reuse_document(existing, digest, build):
                        current = existing["summary"]
                        details = merge_details(
                            remap_details(
                                summary.get("details"),
                                summary["participants"],
                                current["participants"],
                            ),
                            current.get("details"),
                        )
                        changed = (
                            current.get("details") != details
                            or existing["source"].get("archivePath") != archive_path
                        )
                        existing["source"].update(archivePath=archive_path, archiveSha256=digest)
                        if changed:
                            current["details"] = details
                        if identity_changed and current.get("selfParticipantId") != summary.get(
                            "selfParticipantId"
                        ):
                            current["selfParticipantId"] = summary["selfParticipantId"]
                            changed = True
                        if changed:
                            publish_match(
                                cache_path, existing, replay_path=self.output_dir / archive_path
                            )
                        document = existing
                        report["reused"] += 1
                    else:
                        document = _summary_document(match_id, build, digest, summary)
                        final_fields = (
                            "id",
                            "team",
                            "champion",
                            "kills",
                            "deaths",
                            "championDamage",
                        )

                        def final_stats(value):
                            return {
                                p["id"]: tuple(
                                    p.get(field, "").casefold()
                                    if field == "champion"
                                    else p.get(field)
                                    for field in final_fields
                                )
                                for p in value.get("participants", [])
                            }

                        has_backend = (
                            existing.get("schema") == SCHEMA
                            and existing.get("matchId") == match_id
                            and existing.get("source", {}).get("build") == build
                            and existing.get("source", {}).get("timelineProvider")
                            == "riot-match-timeline/v1"
                            and final_stats(existing.get("summary", {})) == final_stats(summary)
                        )
                        prior_summary = existing.get("summary", {})
                        prior_details = remap_details(
                            prior_summary.get("details"),
                            prior_summary.get("participants", []),
                            summary["participants"],
                        )
                        if prior_details:
                            document["summary"]["details"] = merge_details(
                                prior_details, document["summary"].get("details")
                            )
                        if has_backend:
                            replay_source = document["source"]
                            footer_details = document["summary"].get("details")
                            document = copy.deepcopy(existing)
                            document["summary"]["details"] = merge_details(
                                footer_details, document["summary"].get("details")
                            )
                            document["source"].update(replay_source)
                            if identity_changed or summary.get("selfParticipantId") is not None:
                                document["summary"]["selfParticipantId"] = summary.get(
                                    "selfParticipantId"
                                )
                        try:
                            document = self._decode(path, document)
                        except Exception as error:
                            report["errors"].append(
                                {"file": path.name, "stage": "decode", "error": str(error)}
                            )
                            if self._reuse_document(existing, digest, build) or (
                                existing.get("schema") == SCHEMA
                                and existing.get("source", {}).get("replaySha256") == digest
                                and existing.get("source", {}).get("build") == build
                                and _timeline_available(existing)
                            ):
                                document = existing
                        if has_backend:
                            document["source"] = {**existing["source"], **document["source"]}
                            damage = document["damage"]
                            if not (
                                damage.get("status") == "available"
                                and damage.get("representation") != "samples"
                                and damage.get("validation", {}).get("status") == "passed"
                            ):
                                document["damage"] = copy.deepcopy(existing["damage"])
                            elif not damage.get("samples"):
                                damage["samples"] = copy.deepcopy(
                                    existing["damage"].get("samples", [])
                                )
                            for section in ("eliminations", "progression"):
                                if existing[section].get("status") != "unavailable":
                                    document[section] = copy.deepcopy(existing[section])
                            document.setdefault("analysis", {}).pop("ks", None)
                            document["analysis"].pop("spikeRevision", None)
                        document["source"].update(archivePath=archive_path, archiveSha256=digest)
                        publish_match(
                            cache_path, document, replay_path=self.output_dir / archive_path
                        )
                        report["imported"] += 1
                    files[key] = {
                        "size": after.st_size,
                        "mtimeNs": after.st_mtime_ns,
                        "sha256": digest,
                        "build": build,
                        "summary": summary,
                        "matchId": match_id,
                        "selfSummonerId": self.self_summoner_id,
                        "detailsRevision": FOOTER_DETAILS_REVISION,
                    }
                    metadata = {"savedAt": _utc(after.st_mtime), "sourceCount": 1}
                    indexed[match_id] = (index_document(document, metadata), metadata)
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    UnicodeError,
                    struct.error,
                ) as error:
                    cloud_only = isinstance(error, OSError) and bool(
                        getattr(before, "st_file_attributes", 0) & 0x400000
                    )
                    message = (
                        "Cloud replay is not available locally; OneDrive must be running"
                        if cloud_only
                        else str(error)
                    )
                    if cloud_only:
                        report["cloudUnavailable"] += 1
                    report["errors"].append(
                        {"file": path.name, "stage": "import", "error": message}
                    )

        # Archived matches stay visible after the original replay disappears.
        archived_rows = {}
        for cache_path in self.matches_dir.glob("*.json"):
            if cache_path.stem in indexed:
                continue
            try:
                info = cache_path.stat()
            except OSError:
                continue
            fingerprint = (info.st_size, info.st_mtime_ns, info.st_ino)
            cached = self._archived_rows.get(cache_path)
            if cached and cached[0] == fingerprint:
                _, checked, row, metadata = cached
                match_id = row["matchId"]
                if checked or (match_ids is not None and match_id not in match_ids):
                    if match_id not in indexed:
                        archived_rows[cache_path] = cached
                        indexed[match_id] = (row, metadata)
                    continue
            document = _read_json(cache_path, {})
            match_id = document.get("matchId")
            if document.get("schema") != SCHEMA or not match_id or match_id in indexed:
                continue
            metadata = self.state["matches"].get(
                match_id,
                {"savedAt": document.get("source", {}).get("processedAt"), "sourceCount": 0},
            )
            row = index_document(document, metadata)
            checked = match_ids is None or match_id in match_ids
            archived_rows[cache_path] = (fingerprint, checked, row, metadata)
            indexed[match_id] = (row, metadata)
        self._archived_rows = archived_rows
        rows = []
        for match_id, (row, metadata) in indexed.items():
            rows.append(row)
            self.state["matches"][match_id] = metadata
        rows.sort(
            key=lambda row: row["summary"].get("playedAt") or row.get("savedAt") or "", reverse=True
        )
        report["matches"] = len(rows)
        payload = {
            "schema": "league-history/v1",
            "updatedAt": _utc(),
            "matches": rows,
            "import": {
                key: report[key]
                for key in ("imported", "reused", "duplicates", "pending", "cloudUnavailable")
            },
            "errorCount": len(report["errors"]),
        }
        with self._index_lock:
            previous_index = _read_json(self.cache_dir / "index.json", {})
            present = {row["matchId"] for row in rows}
            rows.extend(
                row
                for row in previous_index.get("matches", [])
                if row["matchId"] not in present
                and (self.matches_dir / (row["matchId"] + ".json")).exists()
            )
            rows.sort(
                key=lambda row: row["summary"].get("playedAt") or row.get("savedAt") or "",
                reverse=True,
            )
            payload["matches"] = rows
            report["matches"] = len(rows)
            if previous_index.get("matches") == rows:
                payload["updatedAt"] = previous_index.get("updatedAt", payload["updatedAt"])
            if previous_index != payload:
                _atomic_json(self.cache_dir / "index.json", payload)
        _atomic_json(self.state_path, self.state)
        return report
