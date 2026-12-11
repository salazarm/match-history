"""Find recurring champion-specific byte sequences in candidate cast packets."""

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path


def words(payload, width):
    return {payload[offset : offset + width] for offset in range(len(payload) - width + 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--opcode", type=int, required=True)
    parser.add_argument("--roster-opcode", type=int, required=True)
    parser.add_argument("--champion", required=True)
    parser.add_argument("--width", type=int, default=5)
    parser.add_argument("--slot", type=int, choices=(1, 2, 3, 4))
    parser.add_argument("--min-count", type=int, default=8)
    parser.add_argument("replays", type=Path, nargs="+")
    args = parser.parse_args()
    if min(args.width, args.min_count) < 1:
        parser.error("Width and minimum count must be positive")

    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.adapters import iter_blocks
    from match_history.replay.replay_augment_trackers import _footer_roster
    from match_history.storage.library import read_replay_footer

    background = Counter()
    champion_matches = {}
    expected_counts = {}
    for path in dict.fromkeys(p.resolve() for p in args.replays):
        build, summary = read_replay_footer(path)
        roster = set()
        observed = []
        for kind, chunk, time, opcode, entity, payload in iter_blocks(path, new_format=True):
            if kind == 2 and chunk == 1 and opcode == args.roster_opcode:
                roster.add(entity)
            if kind == 1 and opcode == args.opcode:
                observed.append((entity, time, payload))
        people = summary["participants"]
        if not roster or sorted(roster) != list(range(min(roster), min(roster) + len(people))):
            parser.error(f"{path.name} has no contiguous roster for opcode {args.roster_opcode}")
        champions = {
            entity
            for entity, person in zip(sorted(roster), people, strict=True)
            if person["champion"].casefold() == args.champion.casefold()
        }
        if args.slot and champions:
            if len(champions) != 1:
                parser.error(f"{path.name} has multiple matching champions for the slot check")
            _, footer = _footer_roster(path, people, build)
            entity = next(iter(champions))
            expected_counts[path.name] = footer[entity - min(roster)].get(f"SPELL{args.slot}_CAST")
        selected = []
        for entity, time, payload in observed:
            if entity in champions:
                selected.append((time, payload))
            else:
                background.update(words(payload, args.width))
        if selected:
            champion_matches[path.name] = selected
        print(path.name, build, f"champion packets={len(selected)}")

    if len(champion_matches) < 2:
        parser.error("Need at least two replays containing the selected champion")

    sightings = defaultdict(dict)
    for name, payloads in champion_matches.items():
        timestamps = defaultdict(set)
        for time, payload in payloads:
            for word in words(payload, args.width):
                timestamps[word].add(time)
        for word, times in timestamps.items():
            count = len(times)
            if count < args.min_count:
                continue
            if args.slot and str(count) != str(expected_counts[name]):
                continue
            sightings[word][name] = count
    ranked = sorted(
        (
            (background[word], -sum(matches.values()), word, matches)
            for word, matches in sightings.items()
            if len(matches) >= 2
            and (
                not args.slot
                or (matches.keys() == champion_matches.keys() and not background[word])
            )
        ),
        key=lambda entry: entry[:3],
    )
    for seen_elsewhere, _, word, matches in ranked[:12]:
        end_offsets = Counter(
            payload.find(word) - len(payload)
            for match in matches
            for _, payload in champion_matches[match]
            if word in payload
        )
        print(word.hex(), matches, f"background={seen_elsewhere}", end_offsets.most_common(4))


if __name__ == "__main__":
    main()
