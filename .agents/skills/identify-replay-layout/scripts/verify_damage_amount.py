"""Cross-check 26.24 damage amounts against isolated health drops."""

import argparse
import math
import struct
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

from inventory import header_build
from verify_entity_varint import wire_entity
from verify_replication import VERIFIED_BUILDS


def damage_amount(payload, entity, profile):
    if not profile.has_amount(payload):
        return None
    token = wire_entity(entity, 0x40000000, 0xEB)
    offsets = [offset for offset in range(4, 9) if payload.startswith(token, offset)]
    if len(offsets) != 1:
        return None
    suffix = payload[offsets[0] + len(token) :]
    if not 5 <= len(suffix) <= 15:
        return None
    amount = profile.read_amount(payload)
    return amount if math.isfinite(amount) and amount >= 0 else None


def compare(health, damage):
    counts = Counter()
    for entity, readings in health.items():
        events = sorted(damage[entity], key=lambda row: row[0])
        times = [time for time, _ in events]
        readings.sort()
        for (previous, before), (now, after) in zip(readings, readings[1:]):
            drop = before - after
            if not (0 < now - previous <= 0.8 and 2 <= drop <= 2000):
                continue
            lo = bisect_right(times, previous - 0.001)
            hi = bisect_right(times, now + 0.001)
            if hi - lo != 1:
                continue
            event_time, amount = events[lo]
            if amount is None or now - event_time > 0.12:
                continue
            delta = abs(amount - drop)
            counts["isolated"] += 1
            counts["within_0.001"] += delta < 0.001
            counts["within_1"] += delta < 1
            counts["within_5"] += delta < 5
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("replay", type=Path, nargs="+")
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.adapters import iter_blocks
    from match_history.replay.packets import packet1268_16_24 as damage_profile
    from match_history.replay.packets.packet693_16_24 import BYTE_MAP, frame_candidates
    from match_history.replay.replay_attributes import _replication_float, _replication_groups

    profile = BYTE_MAP
    for path in args.replay:
        build = header_build(path)
        if build not in VERIFIED_BUILDS:
            parser.error(f"{path.name} uses unexpected build {build}")
        roster = {}
        damage = defaultdict(list)
        health = defaultdict(list)
        for kind, chunk, time, opcode, entity, payload in iter_blocks(path, new_format=True):
            if kind == 2 and chunk == 1 and opcode == 967:
                roster[entity] = entity
            if kind != 1:
                continue
            if opcode == 1268 and entity in roster:
                damage[entity].append((time, damage_amount(payload, entity, damage_profile)))
            if opcode != 693:
                continue
            frames = []
            for body in frame_candidates(payload, profile):
                try:
                    frames.append(list(_replication_groups(body, roster)))
                except ValueError, struct.error:
                    continue
            if len(frames) != 1:
                continue
            for target, group, fields, data in frames[0]:
                if group != 32 or not fields & 1:
                    continue
                try:
                    hp, _ = _replication_float(data, 0)
                except ValueError:
                    continue
                if 1 <= hp <= 20000:
                    health[target].append((time, hp))
        print(path.name, build, dict(compare(health, damage)))


if __name__ == "__main__":
    main()
