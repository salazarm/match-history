"""Match observed basic attack starts to independently identified champion hits."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from math import ceil
from typing import NamedTuple

from match_history.analysis.augment_damage import AUTO_NAME

ATTACK_START_PACKET = 646
ATTACK_COMPANION_PACKET = 992
ATTACK_RELEASE_CANDIDATE_PACKET = 257
TARGET_BYTE = {
    61: 232,
    62: 106,
    63: 105,
    64: 187,
    65: 186,
    66: 60,
    67: 59,
    68: 191,
    69: 190,
    70: 64,
    71: 63,
    72: 189,
    73: 188,
    74: 62,
    75: 61,
    76: 193,
    77: 192,
}
MELEE = {
    "Amumu",
    "Chogath",
    "Darius",
    "Garen",
    "Illaoi",
    "KSante",
    "Leona",
    "Malphite",
    "MasterYi",
    "Mordekaiser",
    "Nocturne",
    "Pyke",
    "Rengar",
    "Sett",
    "Shaco",
    "Sion",
    "Trundle",
    "Volibear",
    "Warwick",
    "Yone",
    "Zac",
}
RANGED = {
    "Ashe",
    "Ezreal",
    "Jinx",
    "Kaisa",
    "Lucian",
    "Lux",
    "Senna",
    "Twitch",
    "Zyra",
}
SUPPORTED_CHAMPIONS = MELEE | RANGED
REPLAY_TICKS_PER_SECOND = 30


class WindupProfile(NamedTuple):
    base_speed: float
    speed_ratio: float
    windup_fraction: float
    windup_modifier: float = 1.0


# Installed 26.23 attack-slot data, checked against timed melee hits.
WINDUP_PROFILES = {
    "Amumu": WindupProfile(0.736, 0.638, 0.30 - 0.06615646),
    "Darius": WindupProfile(0.625, 0.625, 0.20, 0.50),
    "Garen": WindupProfile(0.625, 0.625, 0.18, 0.50),
    "Malphite": WindupProfile(0.736, 0.638, 0.30 - 0.050318878),
    "Pyke": WindupProfile(0.667, 0.667, 0.20),
    "Shaco": WindupProfile(0.694, 0.694, 0.30 - 0.078496166),
    "Sion": WindupProfile(0.679, 0.679, 0.30 - 0.050905798),
    "Trundle": WindupProfile(0.670, 0.670, 0.30 - 0.091666669),
    "Yone": WindupProfile(0.625, 0.625, 0.22),
    "Zac": WindupProfile(0.736, 0.638, 0.363 / 1.568),
}

# Installed base speed and attack-slot windup data for ranged release estimates.
RANGED_WINDUP_PROFILES = {
    "Ashe": WindupProfile(0.658, 0.658, 0.30 - 0.08070175),
    "Ezreal": WindupProfile(0.625, 0.625, 0.30 - 0.11161347),
    "Jinx": WindupProfile(0.625, 0.625, 0.28333 / 1.6),
    "Kaisa": WindupProfile(0.644, 0.644, 0.25 / 1.552),
    "Lux": WindupProfile(0.669, 0.625, 0.30 - 0.14375),
    "Twitch": WindupProfile(0.679, 0.679, 0.30 - 0.098084),
    "Zyra": WindupProfile(0.681, 0.625, 0.30 - 0.15416667),
}


def windup_ticks(profile, multiplier):
    speed = profile.base_speed + profile.speed_ratio * (multiplier - 1)
    initial = profile.windup_fraction / profile.base_speed
    seconds = initial + profile.windup_modifier * (profile.windup_fraction / speed - initial)
    return ceil(seconds * REPLAY_TICKS_PER_SECOND)


def attack_start_candidates(owners, starts, companions):
    targets = defaultdict(set)
    for entity, participant in owners.items():
        code = TARGET_BYTE.get(entity & 255)
        if code is not None:
            targets[code].add(participant)
    target_by_code = {
        code: participants.pop() for code, participants in targets.items() if len(participants) == 1
    }
    result = {}
    for sender, packets in starts.items():
        if sender not in owners:
            continue
        frames = defaultdict(set)
        for time, destination in packets:
            frames[time].add(destination)
        result[owners[sender]] = [
            (
                stamp,
                target_by_code.get(codes.pop())
                if len(codes) == 1 and stamp in companions.get(sender, ())
                else None,
            )
            for stamp, codes in sorted(frames.items())
        ]
    return result


def linked_auto_attack_starts(document, starts):
    damage = document["damage"]
    if damage.get("validation", {}).get("status") != "passed":
        return []
    champions = {p["id"]: p["champion"] for p in document["summary"]["participants"]}
    times = {owner: [time for time, _ in records] for owner, records in starts.items()}
    candidates = []
    for index, hit in enumerate(damage["events"]):
        owner, impact = hit["source"], hit["time"]
        if (
            owner not in times
            or hit.get("relation") != "enemy"
            or hit.get("instanceKind") != "attack"
            or hit["amount"] <= 0
            or not AUTO_NAME.search(hit.get("effectName") or "")
        ):
            continue
        lookback = 0.50 if champions[owner] in MELEE else 1.25
        end = bisect_left(times[owner], impact - 0.025)
        if not end or starts[owner][end - 1][1] != hit["target"]:
            continue
        begin = bisect_right(times[owner], impact - lookback, hi=end)
        matched = [start for start, target in starts[owner][begin:end] if target == hit["target"]]
        if len(matched) == 1:
            candidates.append((owner, matched[0], index))
    claimed = Counter((owner, time) for owner, time, _ in candidates)
    return [
        {"eventIndex": index, "start": start}
        for owner, start, index in candidates
        if claimed[owner, start] == 1
    ]


def model_ranged_attack_releases(document, attacks, release_candidates, combat):
    """Estimate the release only when replicated speed and an owner packet agree."""
    champions = {p["id"]: p["champion"] for p in document["summary"]["participants"]}
    speed_by_owner = {owner: combat.get((owner, "attackSpeed"), ()) for owner in release_candidates}
    speed_times = {owner: [ts for ts, _ in rows] for owner, rows in speed_by_owner.items()}
    for attack in attacks:
        hit = document["damage"]["events"][attack["eventIndex"]]
        owner, start = hit["source"], attack["start"]
        profile = RANGED_WINDUP_PROFILES.get(champions[owner])
        if profile is None or owner not in release_candidates:
            continue
        speed, times = speed_by_owner[owner], speed_times[owner]
        before = bisect_right(times, start) - 1
        if before < 0 or start - times[before] > 60 or speed[before][1] is None:
            continue
        baseline = speed[before][1]
        tick = round(start * REPLAY_TICKS_PER_SECOND) + windup_ticks(profile, baseline)
        markers = release_candidates[owner].get(tick, ())
        if len(markers) != 1:
            continue
        release = next(iter(markers))
        if start < release < hit["time"] and all(
            value == baseline for _, value in speed[before : bisect_right(times, release)]
        ):
            attack["estimatedRelease"] = release
