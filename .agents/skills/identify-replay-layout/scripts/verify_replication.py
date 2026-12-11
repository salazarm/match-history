"""Verify a candidate hero replication profile against independent ROFLs."""

import argparse
import struct
import sys
from collections import Counter
from pathlib import Path

from inventory import header_build

VERIFIED_BUILDS = ("16.24.845.1217", "16.24.846.9498")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--build", action="append")
    parser.add_argument("--opcode", type=int, default=693)
    parser.add_argument("--byte-map", help="256 inverse byte values in hex")
    parser.add_argument("replay", type=Path, nargs="+")
    args = parser.parse_args()
    if bool(args.build) != bool(args.byte_map):
        parser.error("Supply both --build and --byte-map for a custom profile")
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.packets.packet693_16_24 import REPLICATION_2624, frame_candidates

    builds = args.build or VERIFIED_BUILDS
    try:
        byte_map = bytes.fromhex(args.byte_map or REPLICATION_2624)
    except ValueError:
        parser.error("Invalid hexadecimal byte map")
    if len(set(byte_map)) != 256 or len(byte_map) != 256:
        parser.error("The byte map must be a permutation of 0 through 255")

    from match_history.replay.adapters import iter_blocks
    from match_history.replay.replay_attributes import _replication_float, _replication_groups

    for path in args.replay:
        build = header_build(path)
        if build not in builds:
            parser.error(f"{path.name} uses unexpected build {build}")
        counts = Counter()
        roster = {}
        for kind, chunk, _, opcode, entity, payload in iter_blocks(path, new_format=True):
            if kind == 2 and chunk == 1 and opcode == 967:
                roster[entity] = entity
            if kind != 1 or opcode != args.opcode:
                continue
            frames = []
            for body in frame_candidates(payload, byte_map):
                try:
                    frames.append(list(_replication_groups(body, roster)))
                except ValueError, struct.error:
                    continue
            counts[len(frames)] += 1
            if len(frames) != 1:
                continue
            for _, group, fields, data in frames[0]:
                if group == 32 and fields & 1:
                    try:
                        health, _ = _replication_float(data, 0)
                    except ValueError:
                        continue
                    counts["plausible_health"] += health == 0 or 1 <= health <= 20000
        if not sum(counts[key] for key in counts if isinstance(key, int)):
            parser.error(f"{path.name} has no records for opcode {args.opcode}")
        print(
            f"{path.name} {build} unique={counts[1]} unmatched={counts[0]} "
            f"ambiguous={sum(value for key, value in counts.items() if isinstance(key, int) and key > 1)} "
            f"plausible_health={counts['plausible_health']}"
        )


if __name__ == "__main__":
    main()
