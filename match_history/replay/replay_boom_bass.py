"""Bind a Boom and Bass charge consumption to an identified champion auto."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import groupby

from match_history.analysis.augment_damage import AUTO_NAME
from match_history.replay.replay_auto_attacks import (
    RANGED_WINDUP_PROFILES,
    REPLAY_TICKS_PER_SECOND,
    WINDUP_PROFILES,
    windup_ticks,
)

AUGMENT = 3078
CHARGE = 93655668
MOVE_SPEED = 227387396
EFFECTS = {CHARGE, MOVE_SPEED}


def boom_bass_windows(document):
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    acquisitions = provenance.get("augmentAcquisitions", ())
    starts = defaultdict(set)
    resets = defaultdict(list)
    for row in acquisitions:
        owner, time = row["participantId"], row["firstObservedAt"]
        if row["augmentId"] == AUGMENT:
            starts[owner].add(time)
        elif row["augmentId"] in (317, 12317):
            resets[owner].append(time)
    return {
        owner: (
            start,
            min((reset for reset in resets[owner] if reset >= start), default=float("inf")),
        )
        for owner, times in starts.items()
        if len(times) == 1
        for start in times
    }


def linked_boom_bass_hits(
    document,
    packets,
    windows,
    combat,
    *,
    attack_starts=(),
    frozen_heart_hits=(),
    release_candidates=None,
):
    damage = document["damage"]
    if not windows or damage.get("validation", {}).get("status") != "passed":
        return []
    champions = {
        p["id"]: p["champion"] for p in document.get("summary", {}).get("participants", ())
    }
    attack_start = {row["eventIndex"]: row["start"] for row in attack_starts}
    aura_start = {row["eventIndex"]: row["auraStart"] for row in frozen_heart_hits}
    active = {}
    charge_windows = defaultdict(list)
    activations = set()
    for time, simultaneous in groupby(sorted(packets), key=lambda row: row[0]):
        changes = defaultdict(set)
        for _, added, target, slot, effect, source in simultaneous:
            window = windows.get(target)
            if window and window[0] <= time < window[1] and (not added or source == target):
                changes[target, slot, effect].add(added)
        for (target, slot, effect), kinds in changes.items():
            if effect == MOVE_SPEED:
                if True in kinds:
                    activations.add((target, time))
                continue
            key = target, slot
            previous = active.pop(key, None)
            if kinds == {True}:
                active[key] = time
            elif kinds == {False} and previous is not None and 0.065 < time - previous < 5.9:
                charge_windows[target].append((previous, time))
    attacks = defaultdict(list)
    for index, hit in enumerate(damage["events"]):
        if (
            hit["source"] in windows
            and hit.get("relation") == "enemy"
            and hit.get("instanceKind") == "attack"
            and hit["amount"] > 0
            and AUTO_NAME.search(hit.get("effectName") or "")
        ):
            attacks[hit["source"]].append((hit["time"], index))
    result = {}
    ranged_attacks = defaultdict(list)
    for index, launched in attack_start.items():
        hit = damage["events"][index]
        if hit.get("effectName") == "EzrealBasicAttack":
            ranged_attacks[hit["source"]].append((index, launched, hit["time"]))
    for owner, time in sorted(activations):
        matching = [
            (start, end) for start, end in charge_windows[owner] if abs(end - time) <= 0.034
        ]
        if len(matching) != 1:
            continue
        nearby = [(at, index) for at, index in attacks[owner] if abs(at - time) <= 0.10]
        contrast = combat.get((owner, "attackSpeed"), ())
        times = [stamp for stamp, _ in contrast]
        start, end = matching[0]
        if len(nearby) != 1 or abs(nearby[0][0] - time) > 0.001:
            charged = [
                (index, launched, impact)
                for index, launched, impact in ranged_attacks[owner]
                if start <= launched < time < impact and abs(time - launched) <= 0.10
            ]
            if not nearby and len(charged) == 1:
                index, launched, impact = charged[0]
                markers = (release_candidates or {}).get(owner, {})
                evidence = _ezreal_ranged_windup(
                    markers, contrast, times, start, launched, time, impact
                )
                if evidence is not None:
                    result[index] = (
                        {"eventIndex": index, **evidence} if index not in result else None
                    )
            continue
        index = nearby[0][1]
        before = bisect_left(times, start)
        during = bisect_right(times, min(end, start + 0.10))
        evidence = {"eventIndex": index}
        if before and during > before and start - times[before - 1] <= 3:
            original = contrast[before - 1][1]
            observed = {value for _, value in contrast[before:during]}
            if original is not None and len(observed) == 1:
                value = observed.pop()
                if value is not None and value > original:
                    evidence["attackSpeedPercent"] = [round(100 * original), round(100 * value)]
                    profile = WINDUP_PROFILES.get(champions.get(owner))
                    launched = attack_start.get(index)
                    aura = aura_start.get(index)
                    expected_boost = 2.0 if aura is None else 1.6
                    if (
                        profile
                        and launched is not None
                        and start <= launched < time
                        and (aura is None or aura < times[before - 1])
                        and abs(value - original - expected_boost) <= 0.075
                    ):
                        speed_at_start = bisect_right(times, launched) - 1
                        last = bisect_left(times, time)
                        stable = all(speed == value for _, speed in contrast[speed_at_start:last])
                        modeled = windup_ticks(profile, value)
                        observed_ticks = round((time - launched) * REPLAY_TICKS_PER_SECOND)
                        if speed_at_start >= 0 and stable and modeled == observed_ticks:
                            saved = windup_ticks(profile, original) - modeled
                            if saved > 0:
                                evidence["estimatedWindupTicksSaved"] = saved
        if index in result:
            result[index] = None
        else:
            result[index] = evidence
    return [evidence for evidence in result.values() if evidence is not None]


def _ezreal_ranged_windup(markers, contrast, times, charged_at, started, consumed, impact):
    releases = [
        stamp
        for tick in range(
            round(started * REPLAY_TICKS_PER_SECOND) + 1, round(impact * REPLAY_TICKS_PER_SECOND)
        )
        for stamp in markers.get(tick, ())
    ]
    if len(releases) != 1 or not consumed < (released := releases[0]) < impact:
        return None
    before = bisect_left(times, charged_at) - 1
    at_start = bisect_right(times, started) - 1
    after = bisect_left(times, released)
    if not 0 <= before < at_start < after < len(contrast):
        return None
    if charged_at - times[before] > 3 or times[after] - released > 0.034:
        return None
    baseline = contrast[before][1]
    boosted = contrast[at_start][1]
    restored = contrast[after][1]
    if None in (baseline, boosted, restored) or min(baseline, boosted, restored) <= 0:
        return None
    if abs(boosted - baseline - 2) > 0.001 or abs(restored - baseline) > 0.101:
        return None
    if any(value != boosted for _, value in contrast[before + 1 : after]):
        return None
    profile = RANGED_WINDUP_PROFILES["Ezreal"]
    normal = windup_ticks(profile, baseline)
    fast = windup_ticks(profile, boosted)
    if (
        normal != windup_ticks(profile, restored)
        or fast != round((released - started) * REPLAY_TICKS_PER_SECOND)
        or normal <= fast
    ):
        return None
    return {
        "attackSpeedPercent": [round(100 * baseline), round(100 * boosted)],
        "estimatedWindupTicksSaved": normal - fast,
    }
