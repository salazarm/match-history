"""Verify a proposed ROFL entity varint against independent outer entity IDs."""

import argparse
import sys
from collections import Counter
from pathlib import Path


def wire_entity(entity, xor_mask, subtract_from):
    value = entity ^ xor_mask
    encoded = bytearray()
    while value >= 128:
        encoded.append((subtract_from - ((value & 127) | 128)) & 255)
        value >>= 7
    encoded.append((subtract_from - value) & 255)
    return bytes(encoded)


def matches(payload, entity, args):
    word = wire_entity(entity, args.xor, args.subtract_from)
    return sum(payload.startswith(word, offset) for offset in range(args.start, args.end + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--opcode", required=True, type=int)
    parser.add_argument("--control-opcode", required=True, type=int)
    parser.add_argument("--xor", required=True, type=lambda value: int(value, 0))
    parser.add_argument("--subtract-from", required=True, type=lambda value: int(value, 0))
    parser.add_argument("--start", required=True, type=int)
    parser.add_argument("--end", required=True, type=int)
    parser.add_argument("replays", nargs="+", type=Path)
    args = parser.parse_args()
    if not (0 <= args.xor <= 0xFFFFFFFF and 0 <= args.subtract_from <= 255):
        parser.error("Invalid wire transform")
    if not 0 <= args.start <= args.end:
        parser.error("Invalid offset range")
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.adapters import iter_blocks

    totals = {opcode: Counter() for opcode in (args.opcode, args.control_opcode)}
    for path in args.replays:
        for kind, _, _, opcode, entity, payload in iter_blocks(path, new_format=True):
            if kind != 1 or opcode not in totals or entity >> 28 != 4:
                continue
            count = totals[opcode]
            placements = matches(payload, entity, args)
            count["records"] += 1
            count["matched"] += placements > 0
            count["ambiguous"] += placements > 1
            count["perturbed"] += matches(payload, entity ^ 1, args) > 0
    for opcode, counts in totals.items():
        print(opcode, dict(counts))


if __name__ == "__main__":
    main()
