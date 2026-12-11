"""Validate candidate projectile events against launches and shifted entity IDs."""

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--create", type=int, required=True)
    parser.add_argument("--event", type=int, action="append", required=True)
    parser.add_argument("--legacy-clock", action="store_true")
    parser.add_argument("replays", nargs="+", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.adapters import iter_blocks

    for replay in args.replays:
        starts = defaultdict(set)
        events = defaultdict(list)
        for kind, _, time, opcode, entity, payload in iter_blocks(
            replay, new_format=not args.legacy_clock
        ):
            if kind != 1:
                continue
            if opcode == args.create:
                starts[entity].add(time)
            if opcode in args.event:
                events[opcode].append((time, entity, payload))
        print(replay.name, "unique launches", sum(len(times) == 1 for times in starts.values()))
        for opcode, records in sorted(events.items()):
            counts = Counter()
            delays = Counter()
            for time, entity, payload in records:
                counts["records"] += 1
                for shift, label in ((0, "matched"), (1, "adjacent"), (0x1000, "shifted")):
                    launches = starts.get(entity ^ shift, ())
                    if len(launches) != 1:
                        continue
                    delay = time - next(iter(launches))
                    if 0 <= delay <= 5:
                        counts[label] += 1
                        if shift == 0:
                            delays[round(delay * 30), len(payload)] += 1
            print(opcode, dict(counts), delays.most_common(5))


if __name__ == "__main__":
    main()
