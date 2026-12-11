"""Reconcile the 26.24 one-byte champion source layout with replay footer totals."""

import argparse
import json
import struct
import sys
from collections import Counter
from pathlib import Path

from inventory import header_build
from verify_replication import VERIFIED_BUILDS


def footer_rows(path):
    with path.open("rb") as stream:
        size = stream.seek(0, 2)
        stream.seek(-4, 2)
        (length,) = struct.unpack("<I", stream.read(4))
        if not 0 < length <= min(size - 4, 8 * 1024 * 1024):
            raise ValueError("Invalid replay footer length")
        stream.seek(-4 - length, 2)
        rows = json.loads(stream.read(length))
    rows = rows["statsJson"]
    return json.loads(rows) if isinstance(rows, str) else rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("replay", type=Path, nargs="+")
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.analysis.damage_origin import classify_effect
    from match_history.replay.adapters import iter_blocks
    from match_history.replay.packets import packet1268_16_24 as profile

    for path in args.replay:
        build = header_build(path)
        if build not in VERIFIED_BUILDS:
            parser.error(f"{path.name} uses unexpected build {build}")
        rows = footer_rows(path)
        rosters = {opcode: set() for opcode in profile.ROSTER_IDS}
        packets = []
        for kind, chunk, time, opcode, entity, payload in iter_blocks(path, new_format=True):
            if kind == 2 and chunk == 1 and opcode in rosters:
                rosters[opcode].add(entity)
            if kind == 1 and opcode == profile.PACKET_ID:
                packets.append((time, entity, payload))
        roster = sorted(rosters[967])
        if rosters[83] != rosters[967] or len(roster) != len(rows) or not roster:
            parser.error(f"{path.name} has conflicting replay rosters")
        if roster != list(range(roster[0], roster[0] + len(roster))):
            parser.error(f"{path.name} has a noncontiguous roster")
        teams = {entity: row["TEAM"] for entity, row in zip(roster, rows, strict=True)}
        totals = Counter()
        origins = Counter()
        champions = {entity: row["SKIN"] for entity, row in zip(roster, rows, strict=True)}
        identities = dict(zip(roster, roster, strict=True))
        for event in profile.champion_damage(packets, identities, teams):
            source = event["source"]
            totals[source] += event["amount"]
            origin = classify_effect(champions[source], event.get("effectHash"))
            origins["named"] += "effectName" in origin
            origins["events"] += 1
        deltas = [
            round(totals[entity] - int(row["TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"]), 3)
            for entity, row in zip(roster, rows, strict=True)
        ]
        print(
            path.name,
            build,
            f"within one point={sum(abs(delta) <= 1 for delta in deltas)}",
            deltas,
            dict(origins),
        )


if __name__ == "__main__":
    main()
