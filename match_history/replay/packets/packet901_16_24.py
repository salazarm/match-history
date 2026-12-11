"""Scoreboard-verified casts from the 16.24 replay cast stream."""

import json
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import cache
from math import isfinite

from match_history.analysis.damage_origin import PROFILE
from match_history.runtime_paths import APP_ROOT

PACKET_ID = 901
MEL_Q = "Radiant Barrage"

# Each marker matched the corresponding slot total in at least two independent
# replays and was absent on other champions in the discovery corpus.
CAST_MARKERS = {
    "Aatrox": ((4, "World Ender", "ceb2070b1e"),),
    "Amumu": ((1, "Bandage Toss", "d0f5ed2889"), (2, "Despair", "d86d89bd63")),
    "AurelionSol": (
        (1, "Breath of Light", "0773144609"),
        (2, "Astral Flight", "f203738585"),
        (3, "Singularity", "deb5f44289"),
    ),
    "Aurora": ((2, "Across the Veil", "02affe6489"),),
    "Galio": ((1, "Winds of War", "efcdcd2489"), (2, "Shield of Durand", "dc7e893c41")),
    "Gangplank": (
        (2, "Remove Scurvy", "021bb39089"),
        (3, "Powder Keg", "bf1bb39089"),
        (4, "Cannon Barrage", "f31bb39089"),
    ),
    "Hecarim": (
        (1, "Rampage", "2593ed2677"),
        (2, "Spirit of Dread", "01bef33e89"),
        (3, "Devastating Charge", "ad29056089"),
        (4, "Onslaught of Shadows", "cef4d1fa56"),
    ),
    "Ivern": ((2, "Brushmaker", "c1b2912689"), (3, "Triggerseed", "dfb2912677")),
    "Kayn": (
        (1, "Reaping Slash", "afcce35189"),
        (2, "Blade's Reach", "c1cce35177"),
        (3, "Shadow Step", "dfcce35177"),
    ),
    "Lucian": (
        (1, "Piercing Light", "ee0e024789"),
        (2, "Ardent Blaze", "010e024789"),
        (3, "Relentless Pursuit", "9f0e024789"),
    ),
    "Mel": ((1, MEL_Q, "5d5c778585"), (4, "Golden Eclipse", "ce93253d77")),
    "MissFortune": ((3, "Make It Rain", "15a7e12c89"), (4, "Bullet Time", "cebeb19475")),
    "Poppy": (
        (1, "Hammer Shock", "ce0eb71a89"),
        (2, "Steadfast Presence", "e00eb71a77"),
        (3, "Heroic Charge", "1f0ab71a77"),
    ),
    "Samira": (
        (1, "Flair", "8faeec5e89"),
        (2, "Blade Whirl", "21aeec5e39"),
        (3, "Wild Rush", "deecec5e89"),
    ),
    "XinZhao": ((1, "Three Talon Strike", "aed1d05189"),),
    "Yunara": ((4, "Transcend One's Self", "ced2ecb263"),),
}


# These effect-specific windows separated recorded casts from two-second
# shifted controls. Durations are in seconds.
_HIT_PROFILES = {
    ("Mel", MEL_Q): (
        frozenset(f"MelQMissile{n}" for n in range(1, 11)),
        ((0.30, 1.65),),
    ),
    ("Mel", "Golden Eclipse"): ({"MelR"}, ((0.74, 0.86),)),
    ("Poppy", "Heroic Charge"): ({"PoppyE"}, ((-0.016, 0.52),)),
    ("Poppy", "Hammer Shock"): ({"PoppyQSpell"}, ((0.31, 0.39), (1.30, 1.39))),
    ("Hecarim", "Rampage"): ({"HecarimRapidSlash"}, ((-0.016, 0.016),)),
    ("Lucian", "Piercing Light"): ({"LucianQDamage"}, ((0.21, 0.42),)),
    ("Kayn", "Blade's Reach"): ({"KaynW"}, ((0.55, 0.59),)),
    ("Kayn", "Reaping Slash"): ({"KaynQ"}, ((-0.016, 0.69),)),
    ("Amumu", "Bandage Toss"): ({"SadMummyBandageToss"}, ((0.27, 0.79),)),
}
_SKILLSHOTS = {
    ("Mel", MEL_Q),
    ("Kayn", "Blade's Reach"),
    ("Amumu", "Bandage Toss"),
    ("Lucian", "Ardent Blaze"),
}


ABILITY_CATALOG = APP_ROOT / "assets/champion-abilities.json"
_HASH_DIGITS = bytes.fromhex(
    "030406101c1d202f36383b3c3d3e4445464c575c67737481828385878b90"
    "919293959798999aa0a1a2a4a5a7a8aaadaeafb0b1b2b3b5b6bdbec0c1c2"
    "c3c5c6c7d0d1d2d3d4d5d7d9dadddfe0e1e2e4e7eff0f1f2f4f5f7f8faff"
)
_WIRE_DIGITS = bytes.fromhex(
    "5155636d3d474d8924261a1e282c5660645e423e829094ced2d0dee0d8ec"
    "aeb2b0bec0c4b6bacceef2f4fe0105fa070b090d0c93919fa3a7abadcfd3"
    "d1dfe3e1edafb3b1b5bfc1b7bbc7c9cdeff3f5020a0e8f13151f21251b29"
)
_HASH_ENCODER = dict(zip(_HASH_DIGITS, _WIRE_DIGITS, strict=True))


def _hash_word(value):
    digits = []
    while value >= 128:
        digits.append((value & 127) | 128)
        value >>= 7
    digits.append(value)
    if len(digits) >= 3 and all(digit in _HASH_ENCODER for digit in digits):
        return bytes(_HASH_ENCODER[digit] for digit in digits)
    return None


@cache
def _ability_catalog():
    return json.loads(ABILITY_CATALOG.read_text(encoding="utf-8"))


@cache
def _champion_markers(champion):
    known = {
        slot: (ability, bytes.fromhex(marker))
        for slot, ability, marker in CAST_MARKERS.get(champion, ())
    }
    hashes = {
        effect["name"].casefold(): int(value)
        for value, effect in PROFILE["champions"].get(champion, {}).items()
    }
    profiles = []
    for slot, row in enumerate(_ability_catalog().get(champion, ())[1:5], 1):
        ability, marker = known.get(slot, (row["name"], None))
        value = hashes.get(row["effect"].casefold())
        word = _hash_word(value) if value is not None else None
        if marker is not None or word is not None:
            profiles.append((slot, ability, marker, word))
    return tuple(profiles)


def verified_casts(records, identities, footer, damage, duration):
    markers = {player: _champion_markers(row["SKIN"]) for player, row in footer.items()}
    times_by_marker = defaultdict(set)
    times_by_hash = defaultdict(set)
    for time, entity, payload in records:
        player = identities.get(entity)
        if not isfinite(time) or not 0 <= time <= duration:
            continue
        for slot, _, marker, word in markers.get(player, ()):
            if marker is not None and marker in payload:
                times_by_marker[player, slot].add(time)
            if word is not None and word in payload[-55:-19]:
                times_by_hash[player, slot].add(time)

    events = []
    hit_candidates = defaultdict(list)
    for player, profiles in markers.items():
        verified = []
        for slot, ability, _, _ in profiles:
            count = footer[player].get(f"SPELL{slot}_CAST")
            for candidate in (times_by_marker[player, slot], times_by_hash[player, slot]):
                if candidate and str(count) == str(len(candidate)):
                    verified.append((slot, ability, tuple(sorted(candidate))))
                    break
        frequency = Counter(times for _, _, times in verified)
        for slot, ability, times in verified:
            if frequency[times] != 1:
                continue
            casts = [
                {
                    "id": f"16.24-{player}-{slot}-{index}",
                    "time": time,
                    "participantId": player,
                    "ability": ability,
                }
                for index, time in enumerate(times)
            ]
            key = (footer[player]["SKIN"], ability)
            if key in _SKILLSHOTS:
                for cast in casts:
                    cast["skillshot"] = True
            if key in _HIT_PROFILES:
                effects, windows = _HIT_PROFILES[key]
                for effect in effects:
                    hit_candidates[player, effect].append((times, casts, windows))
            events.extend(casts)

    for index, event in enumerate(damage):
        matches = {}
        for times, casts, windows in hit_candidates.get(
            (event["source"], event.get("effectName")), ()
        ):
            for low, high in windows:
                lo = bisect_left(times, event["time"] - high)
                hi = bisect_right(times, event["time"] - low)
                for cast in casts[lo:hi]:
                    matches[cast["id"]] = cast
        if len(matches) == 1:
            cast = next(iter(matches.values()))
            cast.setdefault("hitEventIndices", []).append(index)

    if events:
        return {
            "status": "available",
            "coverage": "verified-abilities",
            "events": sorted(events, key=lambda cast: (cast["time"], cast["participantId"])),
        }
    return None
