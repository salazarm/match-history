"""Extend a partial cast hash map using independent replay footer counts."""

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path


def digits(value):
    wire = bytearray()
    while value >= 128:
        wire.append((value & 127) | 128)
        value >>= 7
    wire.append(value)
    return bytes(wire)


def extend(encoder, records):
    while True:
        evidence = defaultdict(lambda: defaultdict(set))
        occupied = set(encoder.values())
        for match, champion, slot, plain, candidates in records:
            if sum(digit in encoder for digit in plain) < 2 or all(
                digit in encoder for digit in plain
            ):
                continue
            possible = []
            for wire in candidates:
                trial = dict(zip(plain, wire, strict=True))
                if len(set(plain)) != len(set(wire)) or len(trial) != len(set(trial.values())):
                    continue
                if any(trial[x] != y for x, y in zip(plain, wire, strict=True)):
                    continue
                if any(
                    y != encoder[x] if x in encoder else y in occupied for x, y in trial.items()
                ):
                    continue
                possible.append(trial)
            if len(possible) == 1:
                for digit, byte in possible[0].items():
                    if digit not in encoder:
                        evidence[digit][byte].add((match, champion, slot))

        accepted = {}
        for digit, choices in sorted(evidence.items()):
            if len(choices) != 1:
                continue
            byte, sources = next(iter(choices.items()))
            if len({match for match, _, _ in sources}) >= 2:
                accepted[digit] = (byte, sources)
        clashes = Counter(byte for byte, _ in accepted.values())
        updates = {digit: byte for digit, (byte, _) in accepted.items() if clashes[byte] == 1}
        if not updates:
            return
        for digit, byte in updates.items():
            print(f"{digit:02x} -> {byte:02x}", sorted(accepted[digit][1]))
        encoder.update(updates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--plain-seed")
    parser.add_argument("--wire-seed")
    parser.add_argument("replays", nargs="+", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.analysis.damage_origin import PROFILE
    from match_history.replay.adapters import iter_blocks
    from match_history.replay.packets import packet901_16_24, packet1268_16_24
    from match_history.replay.replay_augment_trackers import _footer_roster
    from match_history.storage.library import read_replay_footer

    encoder = dict(packet901_16_24._HASH_ENCODER)
    if bool(args.plain_seed) != bool(args.wire_seed):
        parser.error("Supply both hexadecimal seeds")
    if args.plain_seed:
        try:
            plain, wire = bytes.fromhex(args.plain_seed), bytes.fromhex(args.wire_seed)
        except ValueError:
            parser.error("Invalid hexadecimal seed")
        if not plain or not len(plain) == len(wire) == len(set(plain)) == len(set(wire)):
            parser.error("Seeds must be a nonempty one-to-one byte map")
        encoder = dict(zip(plain, wire, strict=True))

    assets = packet901_16_24._ability_catalog()
    records = []
    for path in dict.fromkeys(path.resolve() for path in args.replays):
        build, summary = read_replay_footer(path)
        if build not in packet1268_16_24.BUILDS:
            parser.error(f"{path.name} uses unsupported build {build}")
        _, footer = _footer_roster(path, summary["participants"], build)
        roster = {83: set(), 967: set()}
        packets = []
        for kind, chunk, time, opcode, entity, payload in iter_blocks(path, new_format=True):
            if kind == 2 and chunk == 1 and opcode in roster:
                roster[opcode].add(entity)
            if kind == 1 and opcode == packet901_16_24.PACKET_ID:
                packets.append((time, entity, payload))
        entities = sorted(roster[83])
        if roster[83] != roster[967] or len(entities) != len(footer) or not entities:
            parser.error(f"{path.name} has no verified champion roster")
        if entities != list(range(entities[0], entities[0] + len(entities))):
            parser.error(f"{path.name} has a noncontiguous champion roster")

        by_entity = defaultdict(list)
        for time, entity, payload in packets:
            if entity in roster[83]:
                by_entity[entity].append((time, payload[-55:-19]))
        for entity, row in zip(entities, footer, strict=True):
            champion = row["SKIN"]
            known = {
                effect["name"].casefold(): int(value)
                for value, effect in PROFILE["champions"].get(champion, {}).items()
            }
            occurrences = defaultdict(set)
            for slot, ability in enumerate(assets.get(champion, ())[1:5], 1):
                value = known.get(ability["effect"].casefold())
                expected = int(row.get(f"SPELL{slot}_CAST") or 0)
                if value is None or expected < 4:
                    continue
                plain = digits(value)
                width = len(plain)
                if width not in occurrences:
                    occurrences[width] = defaultdict(set)
                    for time, window in by_entity[entity]:
                        for start in range(len(window) - width + 1):
                            occurrences[width][window[start : start + width]].add(time)
                candidates = [
                    word for word, times in occurrences[width].items() if len(times) == expected
                ]
                if candidates:
                    records.append((path.name, champion, slot, plain, candidates))

    extend(encoder, records)
    print(f"{len(encoder)} known bytes")
    print("plain", bytes(sorted(encoder)).hex())
    print("wire", bytes(encoder[digit] for digit in sorted(encoder)).hex())


if __name__ == "__main__":
    main()
