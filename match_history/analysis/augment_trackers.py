"""Cache recorded augment counters against verified raw replay provenance."""

import hashlib
import json
import logging
from collections import defaultdict
from pathlib import Path

SCHEMA = "league-augment-trackers/v1"
_LOG = logging.getLogger(__name__)


def _inputs(document, digest):
    people = document.get("summary", {}).get("participants", [])
    details = document.get("summary", {}).get("details", {}).get("players", [])
    selected = {
        int(p["id"]): sorted({int(a) for a in p.get("augments", []) if type(a) is int and a > 0})
        for p in details
    }
    roster = [{"id": p["id"], "champion": p.get("champion"), "team": p.get("team")} for p in people]
    levels = defaultdict(list)
    progression = document.get("progression", {})
    if progression.get("source") == "riot-match-timeline":
        for event in progression.get("events", []):
            if "level" in event and event["level"] > 0:
                levels[event["participantId"]].append((event["time"], event["level"]))
    for readings in levels.values():
        readings.sort()
    payload = {
        "replaySha256": digest,
        "build": document.get("source", {}).get("build"),
        "participants": sorted(roster, key=lambda p: p["id"]),
        "augments": selected,
    }
    if levels:
        payload["levels"] = levels
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return fingerprint, people, selected, levels


def _unavailable(document, selected, revision, fingerprint, reason):
    return {
        "schema": SCHEMA,
        "revision": revision,
        "status": "unavailable",
        "inputFingerprint": fingerprint,
        "reason": reason,
        "players": [
            {
                "participantId": p["id"],
                "augments": [
                    {"augmentId": a, "status": "unavailable", "reason": reason, "metrics": []}
                    for a in selected.get(int(p["id"]), [])
                ],
            }
            for p in document.get("summary", {}).get("participants", [])
        ],
        "provenance": {
            "source": "rofl-tooltip-variables",
            "build": document.get("source", {}).get("build"),
        },
    }


def _diagnose(replay_path, document, reason):
    _LOG.warning(
        "Recorded augment counters unavailable for %s: %s",
        document.get("matchId", "unknown"),
        reason,
    )
    try:
        root = next(
            (parent for parent in replay_path.parents if (parent / "cache/matches").is_dir()), None
        )
        if root:
            from match_history.storage.diagnostics import append_event

            append_event(
                root,
                {
                    "kind": "augment-trackers",
                    "message": f"{document.get('matchId', 'unknown')}: {reason}",
                },
            )
    except OSError:
        _LOG.warning("Could not write augment tracker diagnostic")


def attach_recorded_trackers(document, replay_path, *, force=False):
    """Attach counters without making replay publication depend on decoder success."""
    from match_history.replay.packets.packet1268_16_24 import BUILDS as REPLICATION_BUILDS

    analysis = document.setdefault("analysis", {})
    source_build = document.get("source", {}).get("build")
    native = analysis.get("nativeAttributes") or {}
    preserve_attributes = (
        source_build in REPLICATION_BUILDS
        and native.get("schema") == "league-native-attributes/v1"
        and native.get("status") == "partial"
        and native.get("provenance", {}).get("build") == source_build
    )
    path = Path(replay_path)
    revision = None
    fingerprint = None
    _, people, selected, _ = _inputs(document, "")
    try:
        from match_history.replay.replay_augment_trackers import (
            REVISION,
            extract_replay_augment_trackers,
        )

        revision = REVISION
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        source = document.get("source", {})
        expected = [
            source[key].lower()
            for key in ("replaySha256", "archiveSha256")
            if isinstance(source.get(key), str) and source[key]
        ]
        if not expected:
            raise ValueError("missing-provenance")
        if any(value != digest for value in expected):
            raise ValueError("provenance-mismatch")
        fingerprint, people, selected, levels = _inputs(document, digest)
        prior = analysis.get("augmentTrackers", {})
        if (
            not force
            and prior.get("schema") == SCHEMA
            and prior.get("revision") == revision
            and prior.get("inputFingerprint") == fingerprint
            and prior.get("status") in ("available", "partial", "unsupported")
        ):
            return prior
        from match_history.replay.packets import tracker_records_16_24 as current

        blocks = None
        if source_build in current.BUILDS:
            from match_history.replay.adapters import iter_blocks

            blocks = current.tracker_blocks(iter_blocks(path, new_format=True))
        result = extract_replay_augment_trackers(
            path,
            source.get("build"),
            people,
            selected_augments=selected,
            levels=levels,
            **({"blocks": blocks} if blocks is not None else {}),
        )
        if not isinstance(result, dict) or result.get("schema") != SCHEMA:
            raise ValueError("invalid-result")
        if blocks is not None:
            from match_history.replay.replay_item_trackers import extract_replay_item_trackers

            try:
                items = {
                    p["id"]: p.get("items", [])
                    for p in document["summary"].get("details", {}).get("players", [])
                }
                analysis["itemTrackers"] = extract_replay_item_trackers(
                    path,
                    source_build,
                    people,
                    selected_items=items,
                    include_history=True,
                    blocks=blocks,
                )
            except ValueError, OSError, KeyError, IndexError, TypeError:
                _LOG.warning("Item tracker data unavailable", exc_info=True)
        attributes = result.pop("nativeAttributes", None)
        if attributes is not None:
            analysis["nativeAttributes"] = attributes
        elif not preserve_attributes:
            analysis.pop("nativeAttributes", None)
        result["revision"] = revision
        result["inputFingerprint"] = fingerprint
        analysis["augmentTrackers"] = result
    except Exception as error:
        code = (
            str(error)
            if isinstance(error, ValueError)
            and str(error) in ("missing-provenance", "provenance-mismatch", "invalid-result")
            else type(error).__name__
        )
        reason = {
            "missing-provenance": "The saved replay has no source checksum to verify its identity.",
            "provenance-mismatch": "The saved replay does not match the source checksum for this match.",
            "invalid-result": "The augment counter decoder returned an unsupported result.",
        }.get(code, f"Recorded augment counters could not be decoded ({code}).")
        diagnostic_reason = reason + (
            f" Decoder detail: {str(error)[:200]}" if type(error) is ValueError else ""
        )
        prior = analysis.get("augmentTrackers", {})
        if (
            fingerprint
            and prior.get("schema") == SCHEMA
            and prior.get("revision") == revision
            and prior.get("inputFingerprint") == fingerprint
            and prior.get("status") in ("available", "partial")
        ):
            _diagnose(path, document, diagnostic_reason)
            return prior
        if not preserve_attributes:
            analysis.pop("nativeAttributes", None)
        analysis["augmentTrackers"] = _unavailable(
            document, selected, revision, fingerprint, reason
        )
        _diagnose(path, document, diagnostic_reason)
    return analysis["augmentTrackers"]
