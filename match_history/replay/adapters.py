"""Exact-build replay adapters. All outputs use league-match/v1."""

import collections
import json
import math
import os
import pathlib
import struct
import subprocess
import tempfile
from compression import zstd

from match_history.analysis.damage_validation import validate_damage_events
from match_history.analysis.spikes import analyze_spikes
from match_history.runtime_paths import APP_ROOT

LEGACY_BUILDS = {"16.15.801.3452", "16.15.802.4387"}
REVISION = "legacy-16.15-r3"
ROUTER_REVISION = "3.1"


def iter_blocks(path, new_format=False, chunk_header_bytes=None):
    data = pathlib.Path(path).read_bytes()
    footer_length = struct.unpack_from("<I", data, len(data) - 4)[0]
    end = len(data) - 4 - footer_length - 256
    cursor = 15 + data[14]
    while cursor < end:
        chunk_id, next_id, kind, raw, compressed = struct.unpack_from("<IIBII", data, cursor)
        cursor += (
            chunk_header_bytes if chunk_header_bytes is not None else (18 if new_format else 17)
        )
        size = compressed or raw
        if size > 256 * 1024 * 1024 or raw > 256 * 1024 * 1024 or cursor + size > end:
            raise ValueError("Invalid replay chunk bounds")
        payload = data[cursor : cursor + size]
        cursor += size
        block = zstd.decompress(payload) if compressed else payload
        if len(block) != raw:
            raise ValueError("Decompressed size mismatch")
        if kind not in (1, 2):
            continue
        offset = 0
        timestamp = 0
        packet_id = 0
        param = 0
        while offset < len(block):
            marker = block[offset]
            offset += 1
            if marker & 128:
                timestamp += block[offset] * 0.001
                offset += 1
            else:
                timestamp = struct.unpack_from("<f", block, offset)[0]
                offset += 4
            if new_format:
                struct.unpack_from("<f", block, offset)
                offset += 4
            if marker & 16:
                length = block[offset]
                offset += 1
            else:
                length = struct.unpack_from("<I", block, offset)[0]
                offset += 4
            if not marker & 64:
                packet_id = struct.unpack_from("<H", block, offset)[0]
                offset += 2
            if marker & 32:
                param = (param + struct.unpack_from("<b", block, offset)[0]) & 0xFFFFFFFF
                offset += 1
            else:
                param = struct.unpack_from("<I", block, offset)[0]
                offset += 4
            if offset + length > len(block) or not math.isfinite(timestamp):
                raise ValueError("Invalid replay block")
            payload = block[offset : offset + length]
            offset += length
            yield kind, chunk_id, timestamp, packet_id, param, payload
    if cursor != end:
        raise ValueError("Replay chunk boundary mismatch")


def decode_legacy(path, document):
    roster_sets = collections.defaultdict(set)
    packets = []
    for kind, chunk, time, pid, param, payload in iter_blocks(path):
        if kind == 2 and chunk == 1 and pid in (1147, 670):
            roster_sets[pid].add(param)
        if kind == 1 and pid in (302, 428, 493, 839, 506):
            packets.append([time, pid, param, payload.hex()])
    roster = sorted(roster_sets[1147])
    participants = document["summary"]["participants"]
    if (
        len(roster) != len(participants)
        or roster_sets[1147] != roster_sets[670]
        or roster != list(range(roster[0], roster[0] + len(roster)))
    ):
        raise ValueError("Unverified replay participant map")
    with tempfile.TemporaryDirectory(prefix="replay-adapter-") as temp:
        input_path = pathlib.Path(temp) / "input.json"
        output = pathlib.Path(temp) / "output.json"
        input_path.write_text(
            json.dumps(
                {"roster": roster, "teams": [p["team"] for p in participants], "packets": packets}
            )
        )
        subprocess.run(
            [
                os.environ.get("REPLAY_NODE", "node"),
                str(APP_ROOT / "match_history/replay/decode_legacy.cjs"),
                str(input_path),
                str(output),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        decoded = json.loads(output.read_text())
    sums = collections.defaultdict(float)
    kills = collections.Counter()
    deaths = collections.Counter()
    for event in decoded["damage"]:
        sums[event["source"]] += event["amount"]
    for event in decoded["eliminations"]:
        if event["killer"] is not None:
            kills[event["killer"]] += 1
        deaths[event["victim"]] += 1
    damage_validation = validate_damage_events(document, decoded["damage"])
    death_checks = [
        {
            "participantId": p["id"],
            "matches": kills[p["id"]] == p["kills"] and deaths[p["id"]] == p["deaths"],
        }
        for p in participants
    ]
    if decoded["damageFailures"]:
        raise ValueError("Damage packet decoding failed")
    if decoded["deathFailures"] or not all(c["matches"] for c in death_checks):
        raise ValueError("Eliminations do not reconcile with replay metadata")
    document["source"].update(adapterId="rofl-16.15", adapterRevision=REVISION)
    document["damage"] = {
        "status": "available" if damage_validation["status"] == "passed" else "partial",
        "representation": "events",
        "counterPrecision": "float32",
        "events": decoded["damage"],
        "samples": document["damage"].get("samples", []),
        "validation": damage_validation,
    }
    document["eliminations"] = {
        "status": "available",
        "events": decoded["eliminations"],
        "validation": {"status": "passed", "participants": death_checks},
    }
    # A purchase is an observation, not a complete inventory snapshot.
    unique = {(e["participantId"], round(e["time"], 3), e["level"]): e for e in decoded["levels"]}
    document["progression"] = {
        "status": "partial" if unique else "unavailable",
        "events": sorted(unique.values(), key=lambda e: e["time"]),
        "purchases": decoded["purchases"],
    }
    document["analysis"] = {"spikes": analyze_spikes(document)}
    for spike in document["analysis"]["spikes"]:
        spike["recentPurchases"] = [
            e
            for e in decoded["purchases"]
            if e["participantId"] == spike["participantId"]
            and spike["start"] - 90 <= e["time"] <= spike["start"]
        ]
    return document


def decode_current_deaths(path, document):
    """Read verified death framing; leave unavailable attribution and damage explicit."""
    roster_sets = collections.defaultdict(set)
    raw_deaths = []
    count = 0
    for kind, chunk, time, pid, param, payload in iter_blocks(path, new_format=True):
        if kind == 2 and chunk == 1 and pid in (973, 1214):
            roster_sets[pid].add(param)
        if kind == 1:
            count += 1
            if pid == 67:
                raw_deaths.append((time, param))
    roster = sorted(roster_sets[973])
    participants = document["summary"]["participants"]
    if (
        len(roster) != len(participants)
        or roster_sets[973] != roster_sets[1214]
        or roster != list(range(roster[0], roster[0] + len(roster)))
    ):
        raise ValueError("Current-build participant map failed")
    identities = {identity: i + 1 for i, identity in enumerate(roster)}
    events = []
    for time, entity in raw_deaths:
        victim = identities.get(entity) or identities.get(
            (0x40000000 | (entity & 255)) & 0xFFFFFFFF
        )
        if victim is None:
            raise ValueError("Current-build death victim unresolved")
        events.append({"time": time, "killer": None, "victim": victim})
    counts = collections.Counter(e["victim"] for e in events)
    if any(counts[p["id"]] != p["deaths"] for p in participants):
        raise ValueError("Current-build death counts do not reconcile")
    document["eliminations"] = {
        "status": "partial",
        "events": events,
        "validation": {
            "status": "partial",
            "victimCountsVerified": True,
            "killerAttribution": "unavailable",
        },
    }
    document["source"].update(
        adapterId="rofl-16.23-death-framing", adapterRevision="1", packetCount=count
    )
    return document


def decode_replay(path, document):
    if document["source"]["build"] in LEGACY_BUILDS:
        document = decode_legacy(path, document)
    elif document["source"]["build"] == "16.16.804.9184":
        from match_history.replay.damage_16_16 import decode_damage

        document = decode_damage(path, document)
        document["source"].update(adapterId="rofl-16.16-damage", adapterRevision="1")
    elif (
        document["source"]["build"] == "16.23.841.8428"
        and document["eliminations"]["status"] != "available"
    ):
        document = decode_current_deaths(path, document)
    document["source"]["profileId"] = document["source"]["adapterId"]
    document["source"].update(adapterId="rofl-adapter-router", adapterRevision=ROUTER_REVISION)
    return document


decode_replay.adapter_id = "rofl-adapter-router"
decode_replay.adapter_revision = ROUTER_REVISION
