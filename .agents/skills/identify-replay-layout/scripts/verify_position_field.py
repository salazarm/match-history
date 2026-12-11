"""Test a candidate coordinate byte against independent saved match positions."""

import argparse
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--replays", type=Path, required=True)
    parser.add_argument("--matches", type=Path, required=True)
    parser.add_argument("--train", nargs="+", required=True)
    parser.add_argument("--held-out", nargs="+", required=True)
    parser.add_argument("--opcode", type=int, required=True)
    parser.add_argument("--length", type=int, required=True)
    parser.add_argument("--offset", type=int, required=True)
    parser.add_argument("--axis", choices=("x", "y"), required=True)
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument("--float-high-byte", action="store_true")
    args = parser.parse_args()
    train, held = set(args.train), set(args.held_out)
    if train & held or args.scale < 1 or not 0 <= args.offset < args.length:
        parser.error("Use separate matches, a positive scale, and an in-bounds offset")

    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.adapters import iter_blocks
    from match_history.replay.replay_augment_trackers import _footer_roster

    pairs = {True: [], False: []}
    for match in sorted(train | held):
        replay = args.replays / (match.replace("_", "-") + ".rofl")
        document = json.loads((args.matches / (match + ".json")).read_text(encoding="utf-8"))
        order, _ = _footer_roster(
            replay, document["summary"]["participants"], document["source"]["build"]
        )
        rows = list(iter_blocks(replay, new_format=True))
        roster = sorted({e for k, c, _, o, e, _ in rows if k == 2 and c == 1 and o == 967})
        if len(roster) != len(order):
            parser.error(f"{match} has no verified champion roster")
        owners = dict(zip(roster, order, strict=True))
        positions = defaultdict(set)
        for event in document["eliminations"]["events"]:
            if args.axis in event.get("position", {}):
                key = round(event["time"] * 30), event["victim"]
                positions[key].add(event["position"][args.axis])
        for kind, _, time, opcode, entity, payload in rows:
            if kind != 1 or opcode != args.opcode or len(payload) != args.length:
                continue
            coordinate = positions[round(time * 30), owners.get(entity)]
            if len(coordinate) != 1:
                continue
            value = next(iter(coordinate))
            expected = (
                struct.pack(">f", value)[0]
                if args.float_high_byte
                else int(value) // args.scale >> 8
            )
            pairs[match in train].append((payload[args.offset], expected))

    votes = defaultdict(Counter)
    baseline = Counter()
    for wire, expected in pairs[True]:
        votes[wire][expected] += 1
        baseline[expected] += 1
    if not baseline or not pairs[False]:
        parser.error("No candidate samples in one or both cohorts")
    mapping = {wire: c.most_common(1)[0][0] for wire, c in votes.items() if c.total() >= 3}
    common = baseline.most_common(1)[0][0]
    eligible = [(wire, expected) for wire, expected in pairs[False] if wire in mapping]
    correct = sum(mapping[wire] == expected for wire, expected in eligible)
    control = sum(common == expected for _, expected in eligible)
    print(
        f"training={len(pairs[True])} held_out={len(pairs[False])} "
        f"mapped={len(eligible)} matches={correct} baseline_matches={control}"
    )


if __name__ == "__main__":
    main()
