"""Report verified replay hit links and two shifted-time controls."""

import argparse
import json
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--matches", type=Path, required=True)
    parser.add_argument("replays", nargs="+", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from match_history.replay.damage_current import decode_damage
    from match_history.replay.packets.packet901_16_24 import _HIT_PROFILES

    observed = Counter()
    shifted = Counter()
    for replay in args.replays:
        match = replay.stem.replace("-", "_")
        cached = args.matches / (match + ".json")
        document = decode_damage(replay, json.loads(cached.read_text(encoding="utf-8")))
        players = {row["id"]: row["champion"] for row in document["summary"]["participants"]}
        casts = defaultdict(list)
        for event in document["analysis"].get("verifiedCasts", {}).get("events", ()):
            casts[event["participantId"], event["ability"]].append(event["time"])
            observed[event["ability"]] += len(event.get("hitEventIndices", ()))

        by_effect = defaultdict(list)
        for (player, ability), times in casts.items():
            profile = _HIT_PROFILES.get((players[player], ability))
            if profile is None:
                continue
            effects, windows = profile
            for effect in effects:
                by_effect[player, effect].append((ability, sorted(times), windows))

        for hit in document["damage"]["events"]:
            for ability, times, windows in by_effect[hit["source"], hit.get("effectName")]:
                for shift in (-2, 2):
                    time = hit["time"] - shift
                    matches = set()
                    for low, high in windows:
                        matches.update(
                            range(bisect_left(times, time - high), bisect_right(times, time - low))
                        )
                    shifted[ability, shift] += len(matches) == 1

    for ability, links in sorted(observed.items()):
        if links:
            print(
                f"{ability}: {links} links, "
                f"{shifted[ability, -2]} at -2s, {shifted[ability, 2]} at +2s"
            )


if __name__ == "__main__":
    main()
