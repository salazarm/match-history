"""Verified quest progress packets, separate from buff tooltip variables."""

import bisect
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from match_history.replay.packets import tracker_records_16_24 as current
from match_history.runtime_paths import APP_ROOT

PROFILE_PATH = APP_ROOT / "assets/replay-quests-16.23.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf8"))
REVISION = hashlib.sha256(Path(__file__).read_bytes() + PROFILE_PATH.read_bytes()).hexdigest()[:20]


class _Reader:
    def __init__(self, payload):
        self.payload = payload
        self.cursor = 0

    def byte(self):
        if self.cursor >= len(self.payload):
            raise ValueError("Truncated quest packet")
        value = self.payload[self.cursor]
        self.cursor += 1
        return value

    def varuint(self, mapping):
        value = 0
        for shift in range(0, 35, 7):
            part = mapping[self.byte()]
            value |= (part & 127) << shift
            if not part & 128:
                if value > 0xFFFFFFFF:
                    raise ValueError("Oversized quest integer")
                return value
        raise ValueError("Overlong quest integer")

    def count(self, mapping):
        count = self.varuint(mapping)
        if count > len(self.payload) - self.cursor:
            raise ValueError("Oversized quest vector")
        return count

    def owner(self, present):
        owner = PROFILE["ownerBytes"][self.byte()] if present else 0
        if owner > 56:
            raise ValueError("Invalid quest owner")
        return owner

    def finish(self):
        if self.cursor != len(self.payload):
            raise ValueError("Unconsumed quest packet bytes")


def decode_snapshot(payload):
    reader = _Reader(payload)
    maps = PROFILE["snapshotReaders"]
    groups = []
    count = reader.count(maps["rootCount"]) if reader.byte() & 1 else 0
    for _ in range(count):
        header = reader.byte()
        length = 0 if header & 2 else reader.count(maps["groupCount"])
        records = []
        for _ in range(length):
            flags = reader.byte()
            selector = flags & 7
            progress = {0: 0, 1: 0xFFFFFFFF, 4: 1, 7: 2}.get(selector)
            if progress is None:
                progress = reader.varuint(maps["progress"])
            state = 0 if flags & 16 else reader.varuint(maps["state"])
            quest = reader.varuint(maps["questId"]) if flags & 32 else 0
            records.append(
                {"questId": quest, "progress": progress, "state": state, "flag": bool(flags & 8)}
            )
        groups.append({"owner": reader.owner(header & 1), "quests": records})
    reader.finish()
    return groups


def decode_delta(payload):
    reader = _Reader(payload)
    header = reader.byte()
    selector = str((header >> 2) & 7)
    mapping = PROFILE["deltaReaders"].get(selector)
    delta = reader.varuint(mapping) if mapping else PROFILE["deltaConstants"][selector]
    quest = (
        PROFILE["deltaDefaultQuestId"] if header & 2 else reader.varuint(PROFILE["deltaQuestBytes"])
    )
    owner = reader.owner(header & 1)
    reader.finish()
    return {"owner": owner, "questId": quest, "delta": delta}


def observe_quests(packets, *, build, additive_quests=(), history_quests=()):
    """Retain absolute observations; reconstruct only independently anchored streams.

    Input rows are (time, original packet index, kind, packet ID, payload).
    Every delta occurrence counts, including identical values in the same frame.
    Keyframe snapshots validate streams and are never added into those streams.
    """
    snapshots = defaultdict(list)
    deltas = defaultdict(list)
    failures = []
    modern = build in current.BUILDS
    if not modern and build not in PROFILE["builds"]:
        return {}, {"status": "unsupported", "revision": REVISION}
    for time, order, kind, packet_id, payload in packets:
        try:
            if not math.isfinite(time) or time < 0:
                raise ValueError("Invalid quest observation time")
            if not modern and packet_id == 304 and kind == 1:
                record = decode_delta(payload)
                deltas[(record["owner"], record["questId"])].append((time, order, record["delta"]))
            elif (modern and packet_id == 26 and kind == 2) or (not modern and packet_id == 1175):
                unique = {}
                for group in (
                    current.quest_snapshot(payload) if modern else decode_snapshot(payload)
                ):
                    for record in group["quests"]:
                        key = (group["owner"], record["questId"])
                        if key in unique and unique[key] != record:
                            raise ValueError("Conflicting quest records in one snapshot")
                        unique[key] = record
                for key, record in unique.items():
                    snapshots[key].append((time, order, record["progress"], record["flag"]))
        except ValueError as error:
            if len(failures) >= 20:
                continue
            failures.append(
                {
                    "packetId": packet_id,
                    "time": time if math.isfinite(time) and time >= 0 else None,
                    "packetIndex": order,
                    "reason": str(error),
                }
            )
    observations = {}
    tolerance = PROFILE["provenance"]["clockValidationToleranceSeconds"]
    for key, anchors in snapshots.items():
        anchors.sort()
        latest = anchors[-1]
        observation = {
            "value": latest[2],
            "time": latest[0],
            "packetIndex": latest[1],
            "policy": "absolute-snapshot",
        }
        if key[1] in history_quests:
            observation["history"] = [(time, progress) for time, _, progress, _ in anchors]
        stream = sorted(deltas.get(key, []))
        if (
            stream
            and key[1] in additive_quests
            and not failures
            and not any(anchor[3] for anchor in anchors)
        ):
            times = [entry[0] for entry in stream]
            prefixes = [0]
            for _, _, delta in stream:
                prefixes.append((prefixes[-1] + delta) & 0xFFFFFFFF)
            aligned = all(
                anchor[2]
                in prefixes[
                    bisect.bisect_left(times, anchor[0] - tolerance) : bisect.bisect_right(
                        times, anchor[0] + tolerance
                    )
                    + 1
                ]
                for anchor in anchors
            )
            if aligned:
                total = prefixes[-1]
                time, index, _ = stream[-1]
                if latest[2] == total and latest[0] >= time:
                    time, index = latest[:2]
                observation = {
                    "value": total,
                    "time": time,
                    "packetIndex": index,
                    "policy": "native-u32-add-validated-by-snapshots",
                    "deltaCount": len(stream),
                }
                if key[1] in history_quests:
                    observation["history"] = list(zip(times, prefixes[1:]))
        observations[key] = observation
    return observations, {
        "status": "partial" if failures or modern else "available",
        "revision": REVISION,
        "failures": failures,
        "snapshotOwners": len(snapshots),
        "deltaStreams": len(deltas),
    }
