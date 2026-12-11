"""Compare read-only ROFL packet inventories against a known build."""

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path


def header_build(path):
    with path.open("rb") as stream:
        header = stream.read(15)
        if len(header) != 15 or not header.startswith(b"RIOT") or not 1 <= header[14] <= 80:
            raise ValueError(f"Invalid ROFL header in {path.name}")
        return stream.read(header[14]).decode("ascii")


def inventory(path, iter_blocks, players):
    lengths = defaultdict(Counter)
    entities = defaultdict(set)
    for kind, chunk, _, opcode, entity, payload in iter_blocks(path, new_format=True):
        if kind == 1:
            lengths[opcode][len(payload)] += 1
        if kind == 2 and chunk == 1 and entity:
            entities[opcode].add(entity)
    groups = defaultdict(list)
    for opcode, entity_set in entities.items():
        ids = sorted(entity_set)
        if len(ids) == players and ids[-1] - ids[0] == players - 1:
            groups[tuple(ids)].append(opcode)
    return lengths, [sorted(opcodes) for opcodes in groups.values() if len(opcodes) >= 2]


def overlap(left, right):
    left_total, right_total = left.total(), right.total()
    return sum(min(count / left_total, right[size] / right_total) for size, count in left.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--baseline-opcode", type=int, required=True)
    parser.add_argument("--players", type=int, default=10)
    parser.add_argument("replay", type=Path, nargs="+", help="Known-good replay first")
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.adapters import iter_blocks

    baseline = None
    for path in args.replay:
        lengths, rosters = inventory(path, iter_blocks, args.players)
        print(f"{path.name} build={header_build(path)} candidate-roster-groups={rosters}")
        if baseline is None:
            baseline = lengths.get(args.baseline_opcode)
            if not baseline:
                parser.error("No baseline opcode records in the first replay")
        candidates = sorted(
            (
                (overlap(shape, baseline), opcode, shape.total())
                for opcode, shape in lengths.items()
                if shape.total() >= 100 and len(shape) >= 3
            ),
            reverse=True,
        )
        print(
            "  Length overlap, opcode, record count:",
            [(round(score, 3), opcode, count) for score, opcode, count in candidates[:8]],
        )


if __name__ == "__main__":
    main()
