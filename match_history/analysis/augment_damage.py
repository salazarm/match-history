"""Conservative damage-through-augment observations from verified replay effects.

An effect association is not a measurement of extra damage caused by the augment.
"""

import hashlib
import json
import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import chain, groupby, pairwise
from pathlib import Path

from match_history.analysis.augment_stat_bonuses import (
    BIG_BRAIN,
    BIG_BRAIN_CAPACITY,
    JUICEBOX_BASE_OMNIVAMP,
    JUICEBOX_OMNIVAMP,
    PANDORA_IDS,
    WARLOCK_JUICEBOX,
    WITCHFUL_THINKING,
)
from match_history.analysis.augment_stat_bonuses import METADATA_PATH as TRACKER_METADATA_PATH
from match_history.analysis.damage_origin import MARK_DAMAGE_HASH
from match_history.replay.packets.tracker_records_16_24 import BUILDS as CURRENT_BUILDS
from match_history.replay.replay_attributes import stable_attribute
from match_history.runtime_paths import APP_ROOT

PROFILE_PATH = APP_ROOT / "assets/augment-damage-effects-16.23.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
TRACKER_METADATA = TRACKER_METADATA_PATH.read_bytes()
TRACKER_BUILDS = frozenset(json.loads(TRACKER_METADATA)["builds"]) | CURRENT_BUILDS
# Dedicated effects observed after their owner acquired the matching 16.24 augment.
CURRENT_EFFECTS = frozenset(
    {
        0x525F6F2,
        0xF779B11,
        0xF779B13,
        0xF779B12,
        0xDD525F3,
        0xE311555,
        0x91976B5,
        0x84251A5,
        0x94BA1E1,
        0x1474B83,
        0x94BA1E2,
        0x8D2B445,
        0xB16FEB5,
        0x6EA177A,
        0xBDFB8B4,
        0x39781EC,
        0xE363213,
        0x50BF80,
        0x7BDFA1E,
        0x73EBD44,
        0xB6C2282,
        0x3EBC863,
        0x452247C,
        0x2401675,
        0x25ED63B,
        0xAD1C843,
        0x3BFF8F5,
        0xBB6C220,
    }
)
NAMES_PATH = PROFILE_PATH.with_name("augments.json")
HEAVY_HITTER = 1181
STILL_HERE = 3131
GOREDRINK = 1138
STEADFASTER_PRESENCE = 3263
BLUE_BARRIER = 3051
ZEALOT = 2009
EUREKA = 1030
AP_SCALING_COEFFICIENTS = {
    ZEALOT: 0.05,
    EUREKA: 0.30,
    WARLOCK_JUICEBOX: JUICEBOX_OMNIVAMP["coefficient"],
}
BEES = 3086
EN_PASSANT = 2098
GET_JINXED = 3004
GET_JINXED_ROCKET = 121552196
EN_PASSANT_COUNT = 143110884
BEES_COOLDOWN = 81949022
BEES_DAMAGE_TICKS = (34, 42, 49, 57)
XERATH_Q_CHARGE = 210323616
CHAMPION_HIT_HEALING_AUGMENTS = {GOREDRINK, STILL_HERE, WARLOCK_JUICEBOX}
GOREDRINK_SPELLS = {
    "CaitlynQ",
    "DravenR",
    "MalzaharQMissile",
    "MelQMissile1",
    "MelR",
    "VexQ",
}
HEAVY_HITTER_HEALTH_RATIO = 0.035
AUTO_NAME = re.compile(r"(?:BasicAttack|CritAttack)\d*$")
REVISION = hashlib.sha256(
    Path(__file__).read_bytes() + PROFILE_PATH.read_bytes() + TRACKER_METADATA
).hexdigest()[:16]

BIGGEST_SNOWBALL_EVER = 1329
BIG_BRAIN_COOLDOWN = 0x0068253E
HEXTECH_SOUL = 1416
HEXTECH_SOUL_DAMAGE = 163189960
HEXTECH_SOUL_SLOW = 207438887
ACQUISITION_REQUIRED_EFFECTS = {
    "60260844": 1046,  # Infernal Soul explosion, checked against its replay counter
    "138564005": 3048,  # BouncingBees_Bounce
    "148026437": 2103,  # BangBangMissile (From Downtown)
    str(HEXTECH_SOUL_DAMAGE): HEXTECH_SOUL,
}


def observed_hextech_soul_slows(document, buffs, acquisitions):
    if not buffs or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    grants, resets = defaultdict(set), defaultdict(set)
    for row in acquisitions:
        owner, augment, time = row["participantId"], row["augmentId"], row["firstObservedAt"]
        if augment == HEXTECH_SOUL:
            grants[owner].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].add(time)
    ownership = {
        owner: (start, min((time for time in resets[owner] if time >= start), default=math.inf))
        for owner, times in grants.items()
        if len(times) == 1
        for start in times
    }
    impacts = defaultdict(set)
    for hit in document["damage"]["events"]:
        owner, time = hit["source"], hit["time"]
        start, end = ownership.get(owner, (math.inf, math.inf))
        if (
            start <= time < end
            and hit.get("effectHash") == HEXTECH_SOUL_DAMAGE
            and hit.get("relation") == "enemy"
            and hit["amount"] > 0
        ):
            impacts[owner, hit["target"]].add(round(time * 30))
    active, closed = {}, []
    for time, frame in groupby(sorted(set(buffs)), key=lambda row: row[0]):
        changes = defaultdict(set)
        for _, added, target, slot, effect, source in frame:
            changes[target, slot].add((added, effect, source))
        for key, updates in changes.items():
            prior = active.pop(key, None)
            if len(updates) != 1:
                continue
            added, effect, owner = next(iter(updates))
            if effect != HEXTECH_SOUL_SLOW:
                continue
            target, _ = key
            if added:
                tick = round(time * 30)
                hit_ticks = impacts.get((owner, target))
                if hit_ticks and hit_ticks.intersection((tick - 1, tick, tick + 1)):
                    active[key] = owner, time
            elif prior:
                source, start = prior
                if start < time < ownership[source][1]:
                    closed.append(
                        {"participantId": source, "target": target, "start": start, "end": time}
                    )
    return closed


def big_brain_shield_breaks(document, markers):
    if not markers or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    starts, resets = defaultdict(set), defaultdict(set)
    for row in provenance.get("augmentAcquisitions", ()):
        owner, time, augment = row["participantId"], row["firstObservedAt"], row["augmentId"]
        if augment == BIG_BRAIN:
            starts[owner].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].add(time)
    damage_at, deaths = defaultdict(list), defaultdict(list)
    for index, hit in enumerate(document["damage"]["events"]):
        if hit["target"] in starts and hit["amount"] > 0 and hit.get("relation") == "enemy":
            damage_at[hit["target"], round(hit["time"], 3)].append(index)
    for event in document.get("eliminations", {}).get("events", ()):
        deaths[event["victim"]].append(event["time"])
    breaks = []
    for time, owner in sorted(set(markers)):
        acquired = starts[owner]
        hits = damage_at[owner, round(time, 3)]
        if (
            len(acquired) != 1
            or time < min(acquired)
            or any(min(acquired) <= reset <= time for reset in resets[owner])
            or time > document["summary"]["durationSeconds"]
            or not hits
            or any(abs(death - time) <= 0.15 for death in deaths[owner])
        ):
            continue
        row = {"time": time, "participantId": owner}
        if len(hits) == 1:
            row["eventIndex"] = hits[0]
        breaks.append(row)
    return breaks


def big_brain_shield_grants(acquisitions, combat, duration):
    """Corroborate the first shield grant with bracketed native AP and a zero shield baseline."""
    starts, resets = defaultdict(set), defaultdict(set)
    for row in acquisitions:
        owner, time, augment = row["participantId"], row["firstObservedAt"], row["augmentId"]
        if augment == BIG_BRAIN:
            starts[owner].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].add(time)

    grants = []
    for owner, stamps in starts.items():
        if len(stamps) != 1:
            continue
        start = next(iter(stamps))
        shield = combat.get((owner, "shield"), ())
        gain = bisect_left(shield, start - 0.001, key=lambda row: row[0])
        if not 0 < gain < len(shield) or shield[gain - 1][1] != 0:
            continue
        time, amount = shield[gain]
        if (
            not amount
            or time - start > 0.067
            or time - shield[gain - 1][0] > 60
            or time > duration
            or any(start <= reset <= time for reset in resets[owner])
        ):
            continue
        ap = []
        for field in ("unscaledAbilityPower", "abilityPowerMultiplierBonus"):
            reads = combat.get((owner, field), ())
            before = bisect_left(reads, start, key=lambda row: row[0]) - 1
            after = bisect_right(reads, time, key=lambda row: row[0])
            if before < 0 or after == len(reads) or reads[after][0] - reads[before][0] > 65:
                break
            value = reads[before][1]
            if value is None or any(
                current != value for _, current in reads[before + 1 : after + 1]
            ):
                break
            ap.append(value)
        if len(ap) == 2:
            expected = ap[0] * (1 + ap[1]) * BIG_BRAIN_CAPACITY["coefficient"]
            if abs(amount - expected) <= 0.02:
                grants.append({"participantId": owner, "time": max(start, time), "amount": amount})
    return grants


def estimated_big_brain_absorption(document, combat, grants, breaks, markers):
    """Attribute an uninterrupted initial shield depletion to the verified grant."""
    eliminations = document.get("eliminations") or {}
    if eliminations.get("validation", {}).get("status") != "passed":
        return []
    deaths = defaultdict(list)
    for event in eliminations.get("events", ()):
        deaths[event["victim"]].append(event["time"])
    absorbed = []
    for grant in grants:
        owner, start, amount = grant["participantId"], grant["time"], grant["amount"]
        first_break = next(
            (row for row in breaks if row["participantId"] == owner and row["time"] > start), None
        )
        if first_break is None or "eventIndex" not in first_break:
            continue
        end = first_break["time"]
        if any(start <= time <= end for time in deaths[owner]) or any(
            start < time < end and player == owner for time, player in markers
        ):
            continue
        meter = combat.get((owner, "shield"), ())
        begin = bisect_left(meter, start - 0.001, key=lambda row: row[0])
        after = bisect_left(meter, end - 0.001, key=lambda row: row[0])
        if (
            after <= begin
            or after >= len(meter)
            or meter[begin][1] != amount
            or meter[after][1] != 0
            or meter[after][0] - end > 0.0675
        ):
            continue
        readings = meter[begin : after + 1]
        if any(
            old is None or new is None or old <= 0 or new > old
            for (_, old), (_, new) in pairwise(readings)
        ):
            continue
        absorbed.extend(
            {"participantId": owner, "time": time, "amount": old - new}
            for (_, old), (time, new) in pairwise(readings)
            if old > new
        )
    return absorbed


def observed_ap_scaling(document, owners, acquisitions, combat):
    ownership = defaultdict(set)
    for row in acquisitions:
        owner, augment = row["participantId"], row["augmentId"]
        if owner in owners and augment in AP_SCALING_COEFFICIENTS:
            ownership[owner, augment].add(row["firstObservedAt"])
    results = []
    duration = document["summary"]["durationSeconds"]
    for (owner, augment), starts in ownership.items():
        if len(starts) != 1:
            continue
        start = starts.pop()
        if start > duration:
            continue
        cutoff = min(
            (
                row["firstObservedAt"]
                for row in acquisitions
                if row["participantId"] == owner
                and row["augmentId"] in PANDORA_IDS
                and row["firstObservedAt"] >= start
            ),
            default=float("inf"),
        )
        timestamps = [
            (time, field, amount)
            for field in ("unscaledAbilityPower", "abilityPowerMultiplierBonus")
            for time, amount in combat.get((owner, field), ())
            if time < cutoff and time <= duration
        ]
        timestamps.append((start, None, None))
        stats = {}
        previous = None
        for time, readings in groupby(
            sorted(timestamps, key=lambda row: row[0]), key=lambda row: row[0]
        ):
            for _, field, amount in readings:
                if field is not None:
                    stats[field] = amount
            ap = stats.get("unscaledAbilityPower")
            multiplier = stats.get("abilityPowerMultiplierBonus")
            if time < start or time >= cutoff or ap is None or multiplier is None:
                continue
            value = AP_SCALING_COEFFICIENTS[augment] * ap * (1 + multiplier)
            if value != previous:
                previous = value
                results.append(
                    {"participantId": owner, "augmentId": augment, "time": time, "amount": value}
                )
    return sorted(results, key=lambda row: row["time"])


def bees_damage_trains(document, acquisitions, buff_events):
    """Find candidate four-hit sequences after a verified hive trigger."""
    if not buff_events or document["damage"].get("validation", {}).get("status") != "passed":
        return
    owned = defaultdict(set)
    resets = defaultdict(list)
    for row in acquisitions:
        owner, augment, time = row["participantId"], row["augmentId"], row["firstObservedAt"]
        if augment == BEES:
            owned[owner].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].append(time)
    hits = defaultdict(lambda: defaultdict(list))
    for index, hit in enumerate(document["damage"]["events"]):
        owner = hit["source"]
        if owner in owned and hit.get("relation") == "enemy" and hit["amount"] > 0:
            hits[owner][hit["target"]].append(
                (hit["time"], index, hit.get("effectHash"), hit["amount"])
            )
    for targets in hits.values():
        for events in targets.values():
            events.sort()
    triggers = {
        (time, owner)
        for time, added, owner, _, effect, source in buff_events
        if added and effect == BEES_COOLDOWN and source == owner and len(owned.get(owner, ())) == 1
    }
    for time, owner in triggers:
        start = next(iter(owned[owner]))
        cutoff = min(
            (reset for reset in resets[owner] if reset >= start),
            default=document["summary"]["durationSeconds"],
        )
        if not start <= time < cutoff - 2:
            continue
        targets = hits[owner].values()
        if not any(
            (i := bisect_left(events, time - 0.034, key=lambda row: row[0])) < len(events)
            and events[i][0] <= time + 0.034
            for events in targets
        ):
            continue
        for events in targets:
            ticks = []
            for tick in BEES_DAMAGE_TICKS:
                at = time + tick / 30
                left = bisect_left(events, at - 0.016, key=lambda row: row[0])
                right = bisect_right(events, at + 0.016, key=lambda row: row[0])
                if right - left != 1:
                    break
                ticks.append(events[left])
            if len(ticks) != len(BEES_DAMAGE_TICKS) or len({row[2] for row in ticks}) != 1:
                continue
            yield tuple(row[1] for row in ticks)


def paired_vital_damage(packets, decoder, owners, eligible, proc_frames=()):
    """Identify named true damage sharing a frame and target with its known trigger."""
    frames = defaultdict(set)
    marked = set()
    incoming = defaultdict(list)
    for time, payload in packets:
        try:
            packet = decoder(payload)
        except ValueError, RuntimeError, IndexError:
            continue
        owner = owners.get(packet["field40"])
        target = owners.get(packet["field24"])
        amount = packet["amount"]
        if target is None or amount <= 0:
            continue
        fields = {field["offset"]: field for field in packet["fields"]}
        effect = fields[44]["value"]
        stamp = round(time, 3)
        kind = fields[20]["selector"]
        incoming[target].append((time, owner, kind, amount))
        if owner not in eligible:
            continue
        if kind == 6 and (stamp, owner) in proc_frames:
            marked.add((stamp, owner, target, effect or 0, amount))
        if effect:
            key = stamp, owner, target, effect
            frames[key].add((kind, amount))
    paired = {
        (*key, amount)
        for key, hits in frames.items()
        if any(kind in (2, 3) for kind, _ in hits)
        or (
            key[-1] == 145375168  # HecarimRamp
            and any(
                kind == 3
                for kind, _ in frames.get((*key[:-1], 237082715), ())  # HecarimRampAttack
            )
        )
        for kind, amount in hits
        if kind == 6
    }
    return paired, marked, incoming


def vital_formula_matches(amount, health):
    return any(
        abs(amount - health * scalar * (0.06 + 0.015 * stack)) <= 0.05
        for scalar in (0.9, 0.95, 1.0, 1.05, 1.1)
        for stack in range(12)
    )


def clipped_vital_deaths(document, combat):
    eliminations = document.get("eliminations") or {}
    if eliminations.get("validation", {}).get("status") != "passed":
        return {}
    increases = defaultdict(set)
    trackers = document.get("analysis", {}).get("augmentTrackers") or {}
    for player in trackers.get("players", ()):
        for augment in player.get("augments", ()):
            if augment["augmentId"] != EN_PASSANT:
                continue
            for metric in augment.get("metrics", ()):
                if metric.get("variableIndex") != 0:
                    continue
                for lifetime in metric.get("history", ()):
                    best = 0
                    for sample in lifetime["samples"]:
                        if sample["value"] > best:
                            best = sample["value"]
                            increases[player["participantId"]].add(round(sample["time"], 3))
    frames = defaultdict(list)
    for event in document["damage"]["events"]:
        if event["amount"] > 0:
            frames[event["target"], round(event["time"], 3)].append(event)
    clipped = {}
    for death in eliminations.get("events", ()):
        owner, target, time = death["killer"], death["victim"], round(death["time"], 3)
        if time not in increases.get(owner, ()):
            continue
        hits = frames[target, time]
        if len(hits) != 2 or any(hit["source"] != owner for hit in hits):
            continue
        at = min(hit["time"] for hit in hits)
        health = combat.get((target, "currentHealth"), ())
        after = bisect_left(health, at, key=lambda point: point[0])
        if not 0 < after < len(health):
            continue
        before, value = health[after - 1]
        following, remaining = health[after]
        if value is not None and value > 1 and at - before <= 0.035 and remaining == 0:
            if following - at <= 0.0675:
                clipped[time, owner, target] = value - 1
    return clipped


def matched_en_passant_damage(document, acquisitions, buffs, combat, paired=(), marked=()):
    if document["damage"].get("validation", {}).get("status") != "passed":
        return set()
    starts, resets = defaultdict(set), defaultdict(list)
    for entry in acquisitions:
        owner, augment, time = entry["participantId"], entry["augmentId"], entry["firstObservedAt"]
        if augment == EN_PASSANT:
            starts[owner].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].append(time)
    multipliers = {"Garen": 0.95, "Alistar": 1.0, "Viego": 1.05}
    owners = {
        row["id"]: multipliers[row["champion"]]
        for row in document["summary"]["participants"]
        if row["champion"] in multipliers and len(starts[row["id"]]) == 1
    }
    events = document["damage"]["events"]
    clipped = clipped_vital_deaths(document, combat) if paired else {}
    paired_indices = defaultdict(list)
    marked_indices = defaultdict(set)
    for index, hit in enumerate(events):
        owner, at = hit["source"], hit["time"]
        stamp = round(at, 3)
        key = stamp, owner, hit["target"], hit.get("effectHash") or 0, hit["amount"]
        paired_hit = bool(hit.get("effectName")) and key in paired
        marked_hit = key in marked
        if (
            hit.get("relation") != "enemy"
            or len(starts.get(owner, ())) != 1
            or not (paired_hit or marked_hit)
        ):
            continue
        start = next(iter(starts[owner]))
        if at < start or any(start <= reset <= at for reset in resets[owner]):
            continue
        clipped_amount = clipped.get((round(at, 3), owner, hit["target"]))
        if (
            paired_hit
            and clipped_amount is not None
            and abs(hit["amount"] - clipped_amount) <= 0.05
        ):
            paired_indices[owner].append(index)
            continue
        max_health = combat.get((hit["target"], "maxHealth"), ())
        prior = bisect_right(max_health, at, key=lambda row: row[0]) - 1
        if prior < 0 or max_health[prior][1] is None or at - max_health[prior][0] > 65:
            continue
        health = max_health[prior][1]
        if vital_formula_matches(hit["amount"], health):
            if paired_hit:
                paired_indices[owner].append(index)
            if marked_hit:
                marked_indices[stamp, owner].add(index)
    impacts = defaultdict(list)
    for index, hit in enumerate(events):
        if (
            hit["source"] in owners
            and hit.get("relation") == "enemy"
            and hit.get("effectHash") == 0
            and not hit.get("effectName")
            and hit["amount"] > 0
        ):
            impacts[hit["source"]].append((hit["time"], index))
    candidates = defaultdict(set)
    triggers = {
        (time, owner)
        for time, added, owner, _, effect, source in buffs
        if added and owner == source and owner in owners and effect == EN_PASSANT_COUNT
    }
    for time, owner in triggers:
        start = next(iter(starts[owner]))
        if time < start or any(start <= reset <= time + 0.07 for reset in resets[owner]):
            continue
        hits = impacts[owner]
        first = bisect_left(hits, time - 0.07, key=lambda row: row[0])
        last = bisect_right(hits, time + 0.07, key=lambda row: row[0])
        for at, index in hits[first:last]:
            if at < start:
                continue
            hit = events[index]
            max_health = combat.get((hit["target"], "maxHealth"), ())
            prior = bisect_left(max_health, at, key=lambda row: row[0]) - 1
            if prior < 0 or max_health[prior][1] is None or at - max_health[prior][0] > 65:
                continue
            amount = 0.06 * max_health[prior][1] * owners[owner]
            if abs(hit["amount"] - amount) <= 0.05:
                candidates[owner, time].add(index)
    claims = Counter(next(iter(matches)) for matches in candidates.values() if len(matches) == 1)
    matched = {index for index, count in claims.items() if count == 1} | {
        index for indices in paired_indices.values() if len(indices) >= 2 for index in indices
    }
    covered = {(round(events[i]["time"], 3), events[i]["source"]) for i in matched}
    return matched | {
        next(iter(indices))
        for frame, indices in marked_indices.items()
        if frame not in covered and len(indices) == 1
    }


def matched_vital_shield_damage(document, acquisitions, combat, marked, incoming, matched):
    if (
        not marked
        or document["damage"].get("validation", {}).get("status") != "passed"
        or document["eliminations"].get("validation", {}).get("status") != "passed"
    ):
        return {}
    starts, resets = defaultdict(set), defaultdict(set)
    for row in acquisitions:
        owner, time = row["participantId"], row["firstObservedAt"]
        if row["augmentId"] == EN_PASSANT:
            starts[owner].add(time)
        elif row["augmentId"] in PANDORA_IDS:
            resets[owner].add(time)
    deaths = defaultdict(list)
    for row in document["eliminations"]["events"]:
        deaths[row["victim"]].append(row["time"])
    events = document["damage"]["events"]
    covered = {(round(events[i]["time"], 3), events[i]["source"]) for i in matched}
    candidates = defaultdict(dict)
    for index, hit in enumerate(events):
        time, owner, target, amount = hit["time"], hit["source"], hit["target"], hit["amount"]
        stamp = round(time, 3)
        if (
            (stamp, owner) in covered
            or hit.get("relation") != "enemy"
            or (stamp, owner, target, hit.get("effectHash") or 0, amount) not in marked
            or len(starts[owner]) != 1
        ):
            continue
        acquired = next(iter(starts[owner]))
        if time < acquired or any(acquired <= reset <= time for reset in resets[owner]):
            continue
        shield = combat.get((target, "shield"), ())
        prior = bisect_left(shield, time, key=lambda row: row[0]) - 1
        if prior < 0 or prior + 1 == len(shield):
            continue
        (before, charge), (after, remainder) = shield[prior : prior + 2]
        if not charge or remainder != 0 or time - before > 0.51 or after - time > 0.034:
            continue
        if any(before <= death <= after for death in deaths[target]):
            continue
        damage = [row for row in incoming[target] if before <= row[0] <= after]
        if (
            len(damage) != 2
            or any(round(at, 3) != stamp or source != owner for at, source, _, _ in damage)
            or damage[0][2] != 6
            or damage[1][2] not in (2, 3)
        ):
            continue
        health = dict(combat.get((target, "currentHealth"), ()))
        start_hp, end_hp = health.get(before), health.get(after)
        if start_hp is None or end_hp is None or not 0 < end_hp < start_hp:
            continue
        if abs(start_hp - end_hp - sum(row[3] for row in damage)) > 2:
            continue
        maximum = combat.get((target, "maxHealth"), ())
        cap = bisect_right(maximum, time, key=lambda row: row[0]) - 1
        if cap >= 0 and maximum[cap][1] and time - maximum[cap][0] <= 65:
            if vital_formula_matches(amount + charge, maximum[cap][1]):
                candidates[stamp, owner][index] = charge
    return {
        index: charge
        for values in candidates.values()
        if len(values) == 1
        for index, charge in values.items()
    }


def confirmed_vital_activations_without_damage(document, acquisitions, buffs, markers, indices):
    starts, resets = defaultdict(set), defaultdict(list)
    for row in acquisitions:
        owner, augment, time = row["participantId"], row["augmentId"], row["firstObservedAt"]
        if augment == EN_PASSANT:
            starts[owner].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].append(time)

    counts = {
        (round(time, 3), owner)
        for time, added, owner, _, effect, source in buffs
        if added and owner == source and effect == EN_PASSANT_COUNT
    }
    covered = defaultdict(list)
    for index in indices:
        hit = document["damage"]["events"][index]
        covered[hit["source"]].append(hit["time"])

    activations = []
    for time, owner in sorted(markers & counts):
        if len(starts[owner]) != 1:
            continue
        start = next(iter(starts[owner]))
        if time < start or any(start <= reset <= time for reset in resets[owner]):
            continue
        if any(abs(time - hit_time) <= 0.034 for hit_time in covered[owner]):
            continue
        activations.append({"participantId": owner, "time": time})
    return activations


def estimated_en_passant_healing(
    document, indices, combat, non_champion_damage, marker_activations=()
):
    if not indices and not marker_activations:
        return []
    damage = document["damage"]["events"]
    vitals = Counter((damage[index]["source"], damage[index]["time"]) for index in indices)
    marker_vitals = {
        (row["participantId"], row["time"]) for row in marker_activations
    } - vitals.keys()
    vitals.update(marker_vitals)
    owners = {owner for owner, _ in vitals}
    incoming, outgoing = defaultdict(list), defaultdict(list)
    for hit in chain(damage, non_champion_damage):
        if hit["amount"] <= 0:
            continue
        if hit["target"] in owners:
            incoming[hit["target"]].append(hit["time"])
        if hit["source"] in owners:
            outgoing[hit["source"]].append(hit["time"])
    for times in chain(incoming.values(), outgoing.values()):
        times.sort()
    levels = defaultdict(list)
    for point in document.get("progression", {}).get("events", ()):
        if point["participantId"] in owners and 1 <= (point.get("level") or 0) <= 18:
            levels[point["participantId"]].append((point["time"], point["level"]))
    healing = []
    for (owner, at), count in sorted(vitals.items(), key=lambda row: row[0][1]):
        health = combat.get((owner, "currentHealth"), ())
        prior = bisect_left(health, at, key=lambda row: row[0]) - 1
        if prior < 0:
            continue
        before, current = health[prior]
        if current is None or current <= 0 or at - before > 0.51:
            continue
        times = incoming[owner]
        if bisect_right(times, before) != bisect_right(times, at):
            continue
        caps = combat.get((owner, "maxHealth"), ())
        cap = bisect_right(caps, at, key=lambda row: row[0]) - 1
        if cap < 0 or caps[cap][1] is None or at - caps[cap][0] > 65:
            continue
        level = bisect_right(levels[owner], at, key=lambda row: row[0]) - 1
        if level < 0:
            continue
        base = 50 + 150 * (levels[owner][level][1] - 1) / 17
        if (owner, at) in marker_vitals:
            if at - before > 0.2 or prior + 1 >= len(health):
                continue
            after, restored = health[prior + 1]
            if (
                restored is None
                or after - at > 0.1
                or caps[cap][0] > before
                or levels[owner][level][0] > before
                or bisect_right(times, before) != bisect_right(times, after)
                or bisect_right(outgoing[owner], before) != bisect_right(outgoing[owner], after)
            ):
                continue
            missing = max(0, caps[cap][1] - current)
            estimate = min(missing, base + 0.05 * missing)
            if not estimate or abs(restored - current - estimate) > 0.1 * estimate:
                continue
        elif at - before > 0.2:
            if count != 1 or prior == 0 or prior + 1 >= len(health):
                continue
            earlier, previous = health[prior - 1]
            after, restored = health[prior + 1]
            if (
                previous is None
                or restored is None
                or not 0 < previous <= current < restored
                or not 0 < before - earlier <= 0.51
                or after - at > 0.1
                or caps[cap][0] > before
                or levels[owner][level][0] > before
                or current - previous > max(2, caps[cap][1] * 0.002)
                or bisect_left(times, earlier) != bisect_right(times, after)
                or bisect_left(outgoing[owner], before) != bisect_left(outgoing[owner], at)
            ):
                continue
            projected = current + (current - previous) * (at - before) / (before - earlier)
            missing = max(0, caps[cap][1] - projected)
            estimate = min(missing, base + 0.05 * missing)
            # The larger gap needs corroboration from the first post-hit health reading.
            if not estimate or abs(restored - current - estimate) > 0.1 * estimate:
                continue
            current = projected
        missing = max(0, caps[cap][1] - current)
        remaining = missing
        for _ in range(count):
            remaining -= min(remaining, base + 0.05 * remaining)
        healing.append(
            {"participantId": owner, "time": at, "amount": missing - remaining, "hits": count}
        )
    return healing


def matched_blue_barrier_shields(document, owners, acquisitions, events, combat):
    """Match fresh shield grants at Xerath Q charge using the acquisition-level formula."""
    grants = []
    for owner in owners:
        starts = {
            row["firstObservedAt"]
            for row in acquisitions
            if row["participantId"] == owner and row["augmentId"] == BLUE_BARRIER
        }
        if len(starts) != 1:
            continue
        start = starts.pop()
        cutoff = min(
            (
                row["firstObservedAt"]
                for row in acquisitions
                if row["participantId"] == owner
                and row["augmentId"] in PANDORA_IDS
                and row["firstObservedAt"] >= start
            ),
            default=document["summary"]["durationSeconds"],
        )
        levels = [
            (row["time"], row["level"])
            for row in document.get("progression", {}).get("events", ())
            if row["participantId"] == owner and row["time"] <= start and "level" in row
        ]
        if not levels:
            continue
        _, level = max(levels)
        # The saved Xerath replay matches the level at acquisition across subsequent rank-ups.
        factor = 2 + 2.5 * (level - 1) / 17
        cap = 300 + 500 * (level - 1) / 17
        amounts = [min(cap, factor * cost) for cost in (80, 90, 100, 110, 120)]
        shield = combat.get((owner, "shield"), ())
        matched = {}
        for time, added, target, _, effect, source in events:
            if not added or target != owner or source != owner or effect != XERATH_Q_CHARGE:
                continue
            if not start <= time < cutoff:
                continue
            index = bisect_left(shield, time - 0.001, key=lambda row: row[0])
            if not 0 < index < len(shield):
                continue
            stamp, amount = shield[index]
            if (
                not start <= shield[index - 1][0]
                or shield[index - 1][1] != 0
                or stamp >= cutoff
                or stamp - time > 0.07
                or amount is None
                or amount <= 0
            ):
                continue
            if any(abs(amount - expected) < 0.03 for expected in amounts):
                matched[stamp] = {
                    "participantId": owner,
                    "time": max(stamp, time),
                    "amount": amount,
                }
        grants.extend(matched.values())
    return sorted(grants, key=lambda row: row["time"])


def observed_steadfaster_entries(acquisitions, combat):
    """Report health crossings corroborated by both replicated resistance gains."""
    entries = {}
    for grant in acquisitions:
        if grant["augmentId"] != STEADFASTER_PRESENCE:
            continue
        owner, start = grant["participantId"], grant["firstObservedAt"]
        cutoff = min(
            (
                event["firstObservedAt"]
                for event in acquisitions
                if event["participantId"] == owner
                and event["augmentId"] in PANDORA_IDS
                and event["firstObservedAt"] >= start
            ),
            default=float("inf"),
        )
        health = combat.get((owner, "currentHealth"), ())
        caps = combat.get((owner, "maxHealth"), ())
        resistances = [
            combat.get((owner, field), ()) for field in ("bonusArmor", "bonusMagicResistance")
        ]
        for (previous, before), (time, after) in zip(health, health[1:]):
            if not start <= previous < time < cutoff or time - previous > 0.2:
                continue
            if before is None or after is None or after <= 0:
                continue
            cap = bisect_right(caps, previous, key=lambda row: row[0]) - 1
            if cap < 0 or caps[cap][1] is None:
                continue
            max_health = caps[cap][1]
            cap_end = bisect_right(caps, time + 0.105, key=lambda row: row[0])
            if any(value != max_health for _, value in caps[cap + 1 : cap_end]):
                continue
            if not before >= 0.4 * max_health > after:
                continue
            gains = []
            frame = []
            for values in resistances:
                end = bisect_right(values, min(time + 0.105, cutoff), key=lambda row: row[0]) - 1
                if end < 1:
                    break
                stamp, active = values[end]
                prior_stamp, passive = values[end - 1]
                if not start <= prior_stamp < stamp < cutoff or abs(stamp - time) > 0.105:
                    break
                if passive is None or active is None or passive <= 0 or active <= passive:
                    break
                if abs(active - passive * 1.32 / 1.16) >= 0.03:
                    break
                gains.append(active - passive)
                frame.append(stamp)
            if len(gains) == 2 and frame[0] == frame[1]:
                entries.setdefault(
                    (owner, frame[0]),
                    {
                        "participantId": owner,
                        "time": max(time, frame[0]),
                        "armor": gains[0],
                        "magicResistance": gains[1],
                    },
                )
    return sorted(entries.values(), key=lambda entry: entry["time"])


def matched_augment_hit_healing(document, acquisitions, combat):
    damage = document["damage"]
    if (
        document["summary"].get("mapId") != 12
        or damage.get("validation", {}).get("status") != "passed"
    ):
        return []
    windows = {}
    duration = document["summary"]["durationSeconds"]
    for row in acquisitions:
        augment = row["augmentId"]
        if augment not in CHAMPION_HIT_HEALING_AUGMENTS:
            continue
        owner, start = row["participantId"], row["firstObservedAt"]
        cutoff = min(
            (
                later["firstObservedAt"]
                for later in acquisitions
                if later["participantId"] == owner
                and later["augmentId"] in PANDORA_IDS
                and later["firstObservedAt"] >= start
            ),
            default=duration,
        )
        windows.setdefault(owner, []).append((start, cutoff, augment))
    if not windows:
        return []
    related = defaultdict(list)
    outgoing = defaultdict(list)
    for hit in damage["events"]:
        if hit.get("relation") != "enemy" or hit["amount"] <= 0:
            continue
        owner, target, time = hit["source"], hit["target"], hit["time"]
        if owner in windows:
            related[owner].append(time)
            effect = hit.get("effectName") or ""
            if AUTO_NAME.search(effect) or effect in GOREDRINK_SPELLS:
                outgoing[owner].append(hit)
        if target in windows:
            related[target].append(time)

    matched = []
    for owner, hits in outgoing.items():
        health = combat.get((owner, "currentHealth"), ())
        events = sorted(related[owner])
        for hit in hits:
            time = hit["time"]
            index = bisect_left(health, time - 0.002, key=lambda row: row[0])
            if not 0 < index < len(health):
                continue
            earlier, before = health[index - 1]
            later, after = health[index]
            if (
                time - earlier > 0.20
                or later - time > 0.12
                or before is None
                or after is None
                or before <= 0
                or after - before <= 2
            ):
                continue
            owned = {
                augment
                for start, end, augment in windows[owner]
                if start <= earlier and later < end
            }
            if len(owned) != 1:
                continue
            augment = owned.pop()
            effect = hit["effectName"]
            spell = effect in GOREDRINK_SPELLS
            if spell and (augment != GOREDRINK or min(after - before, hit["amount"] * 0.15) < 10):
                continue
            start = bisect_right(events, earlier)
            end = bisect_right(events, max(time, later))
            if end - start != 1 or events[start] != time:
                continue
            cap = stable_attribute(combat, owner, "maxHealth", time)
            if cap is None or after >= cap - 0.1:
                continue
            if augment == STILL_HERE:
                ratio = 0.35 * (1 - before / cap)
            elif augment == GOREDRINK:
                ratio = 0.15
            else:
                ap = stable_attribute(combat, owner, "unscaledAbilityPower", time)
                multiplier = stable_attribute(combat, owner, "abilityPowerMultiplierBonus", time)
                if ap is None or multiplier is None or ap < 0 or multiplier < 0:
                    continue
                ratio = (
                    JUICEBOX_BASE_OMNIVAMP
                    + JUICEBOX_OMNIVAMP["coefficient"] * ap * (1 + multiplier)
                ) / 100
            if abs(after - before - hit["amount"] * ratio) <= 0.025:
                matched.append(
                    {
                        "participantId": owner,
                        "augmentId": augment,
                        "time": max(later, time),
                        "amount": after - before,
                        **({"spell": effect} if spell else {}),
                    }
                )
    return matched


def heavy_hitter_hits(document):
    """Return confirmed landed champion autos during observed ownership."""
    damage = document["damage"]
    if (
        document["source"].get("build") not in PROFILE["builds"]
        or document["summary"].get("mapId") != 12
        or damage.get("validation", {}).get("status") != "passed"
    ):
        return {}
    sources = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    windows = {}
    acquisitions = sources.get("augmentAcquisitions", [])
    for row in acquisitions:
        if row["augmentId"] != HEAVY_HITTER:
            continue
        owner, start = row["participantId"], row["firstObservedAt"]
        end = min(
            (
                later["firstObservedAt"]
                for later in acquisitions
                if later["participantId"] == owner
                and later["augmentId"] in (317, 12317)
                and later["firstObservedAt"] > start
            ),
            default=math.inf,
        )
        windows[owner] = (start, end)
    if not windows:
        return {}

    teams = {player["id"]: player["team"] for player in document["summary"]["participants"]}
    landed = defaultdict(set)
    for hit in damage["events"]:
        owner, target, time = hit["source"], hit["target"], hit["time"]
        if (
            owner in windows
            and target in teams
            and owner in teams
            and teams[owner] != teams[target]
            and windows[owner][0] <= time < windows[owner][1]
            and hit.get("relation") == "enemy"
            and hit["amount"] > 0
            and hit.get("instanceKind") == "attack"
            and AUTO_NAME.search(hit.get("effectName") or "")
        ):
            landed[owner].add((time, target))
    return {owner: sorted(hits) for owner, hits in landed.items()}


def matched_goliath_attacks(document, acquisitions, channels, combat):
    if document["damage"].get("validation", {}).get("status") != "passed":
        return []
    ad_intervals = {}
    for owner, acquired, stat, confirmed in channels:
        if stat != "AD":
            continue
        reroll = min(
            (
                row["firstObservedAt"]
                for row in acquisitions
                if row["participantId"] == owner
                and row["augmentId"] in PANDORA_IDS
                and row["firstObservedAt"] > acquired
            ),
            default=float("inf"),
        )
        departure = next(
            (
                time
                for time, value in combat.get((owner, "attackDamageMultiplierBonus"), ())
                if time > confirmed and value is not None and abs(value - 0.15) > 0.0001
            ),
            float("inf"),
        )
        ad_intervals[owner] = max(acquired + 0.15, confirmed), min(reroll, departure)
    attacks = defaultdict(list)
    for hit in document["damage"]["events"]:
        source, time = hit["source"], hit["time"]
        if source not in ad_intervals or not hit["amount"] > 0 or hit.get("relation") != "enemy":
            continue
        start, end = ad_intervals[source]
        if start <= time < end and hit.get("instanceKind") == "attack":
            attacks[source, round(time * 30)].append(hit)
    result = []
    for (owner, _), frame in attacks.items():
        if len(frame) != 1:
            continue
        (hit,) = frame
        effect = hit.get("effectName") or ""
        if not AUTO_NAME.search(effect) or "crit" in effect.lower():
            continue
        time, target = hit["time"], hit["target"]
        readings = (
            (owner, "baseAttackDamage"),
            (owner, "bonusAttackDamage"),
            (owner, "attackDamageMultiplierBonus"),
            (owner, "armorRemaining"),
            (owner, "lethality"),
            (target, "armor"),
            (target, "shield"),
        )
        values = [stable_attribute(combat, player, field, time) for player, field in readings]
        if None in values or not all(math.isfinite(value) for value in values):
            continue
        base, bonus, multiplier, retained, penetration, armor, shield = values
        if (
            abs(multiplier - 0.15) > 0.0001
            or not 0 <= retained <= 1
            or min(armor, penetration) < 0
            or shield != 0
        ):
            continue
        unscaled = base + bonus
        factor = 100 / (100 + max(0, armor * retained - penetration))
        if unscaled > 0 and abs(hit["amount"] - unscaled * (1 + multiplier) * factor) <= 0.05:
            result.append(
                {"participantId": owner, "time": time, "amount": unscaled * 0.15 * factor}
            )
    return sorted(result, key=lambda row: row["time"])


WITCHFUL_ANNIE_SPELLS = {
    "AnnieQ": (1, (80, 125, 170, 215, 260), 0.8),
    "AnnieW": (2, (70, 110, 150, 190, 230), 0.8),
    "AnnieE": (3, (25, 35, 45, 55, 65), 0.4),
    "AnnieR": (4, (2.5, 3.75, 5), 0.01),
}


def _witchful_tibbers_aura(candidates, witnesses):
    trains = []
    run = []
    for time, snapshots, level, row in sorted(candidates):
        if run and (round(time * 30) - round(run[-1][0] * 30) != 8 or snapshots != run[-1][1]):
            trains.append(run)
            run = []
        run.append((time, snapshots, level, row))
    trains.append(run)
    return [
        row
        for train in trains
        if len(train) >= 3
        for time, snapshots, level, row in train
        if any(
            snapshots == other_snapshots and level == other_level and abs(time - other_time) <= 2
            for other_time, other_snapshots, other_level in witnesses
        )
    ]


def matched_witchful_annie_damage(document, acquisitions, combat):
    if (
        document["summary"].get("mapId") != 12
        or document["damage"]["validation"]["status"] != "passed"
    ):
        return []
    holders = {
        player["id"]
        for player in document["summary"]["participants"]
        if player["champion"] == "Annie"
    }
    intervals = {}
    for owner in holders:
        picks = [row for row in acquisitions if row["participantId"] == owner]
        starts = {row["firstObservedAt"] for row in picks if row["augmentId"] == WITCHFUL_THINKING}
        if len(starts) == 1:
            start = next(iter(starts))
            end = min(
                (
                    row["firstObservedAt"]
                    for row in picks
                    if row["augmentId"] in PANDORA_IDS and row["firstObservedAt"] >= start
                ),
                default=math.inf,
            )
            intervals[owner] = start, end
    if not intervals:
        return []
    skills, levels = defaultdict(list), defaultdict(list)
    for row in (document["summary"].get("details") or {}).get("events", ()):
        if row.get("skillSlot") in (1, 2, 3, 4) and row["participantId"] in intervals:
            skills[row["participantId"], row["skillSlot"]].append(row["time"])
    for key in skills:
        skills[key] = sorted(set(skills[key]))
    for row in document.get("progression", {}).get("events", ()):
        if row["participantId"] in intervals and "level" in row:
            levels[row["participantId"]].append((row["time"], row["level"]))
    for readings in levels.values():
        readings.sort()
    hits = [
        hit
        for hit in document["damage"]["events"]
        if hit["source"] in intervals
        and hit.get("effectName") in WITCHFUL_ANNIE_SPELLS
        and hit.get("relation") == "enemy"
    ]
    frames = Counter((hit["source"], hit["target"], hit["time"], hit["effectName"]) for hit in hits)
    aura, witnesses = defaultdict(list), defaultdict(list)
    result = []
    for hit in hits:
        owner, target, time = hit["source"], hit["target"], hit["time"]
        effect = hit["effectName"]
        slot, base_by_rank, ratio = WITCHFUL_ANNIE_SPELLS[effect]
        start, end = intervals[owner]
        if (
            not start < time < end
            or frames[owner, target, time, effect] != 1
            or len(skills[owner, slot]) != len(base_by_rank)
        ):
            continue
        rank = bisect_left(skills[owner, slot], time)
        prior_level = bisect_right(levels[owner], time, key=lambda row: row[0]) - 1
        if rank == 0 or prior_level < 0:
            continue
        level = levels[owner][prior_level][1]
        if not 1 <= level <= 21:
            continue
        fields = (
            (owner, "unscaledAbilityPower"),
            (owner, "abilityPowerMultiplierBonus"),
            (target, "magicResistance"),
            (owner, "magicResistanceRemaining"),
            (owner, "flatMagicPen"),
        )
        snapshots = []
        for key in fields:
            readings = combat.get(key, ())
            before = bisect_left(readings, time, key=lambda row: row[0]) - 1
            if before >= 0 and time - readings[before][0] <= 65:
                snapshots.append(readings[before])
        if len(snapshots) != len(fields):
            continue
        snapshots = tuple(snapshots)
        ap, multiplier, resistance, retained, penetration = (value for _, value in snapshots)
        if None in (ap, multiplier, resistance, retained, penetration):
            continue
        bonus_ap = 20 + 60 * (level - 1) / 17
        if (
            ap < bonus_ap
            or multiplier < 0
            or min(resistance, penetration) < 0
            or not 0 <= retained <= 1
        ):
            continue
        factor = 0.95 * 100 / (100 + max(0, resistance * retained - penetration))
        ap_ratio = ratio * (1 + multiplier)
        base = base_by_rank[rank - 1]
        if abs(hit["amount"] - (base + ap_ratio * ap) * factor) > 0.025:
            continue
        row = {
            "participantId": owner,
            "time": time,
            "effect": effect,
            "amount": bonus_ap * ap_ratio * factor,
        }
        if effect == "AnnieR":
            aura[owner, target].append((time, snapshots, level, row))
            continue
        witnesses[owner, target].append((time, snapshots, level))
        if all(
            stable_attribute(combat, participant, field, time) is not None
            for participant, field in fields
        ):
            result.append(row)
    for key, candidates in aura.items():
        result.extend(_witchful_tibbers_aura(candidates, witnesses[key]))
    return sorted(result, key=lambda row: row["time"])


def heavy_hitter_damage(landed, observations, events=()):
    """Model bonus damage from attributes observed consistently around impact."""
    timestamps = {key: [time for time, _ in rows] for key, rows in observations.items()}

    def stable(owner, field, time):
        key = owner, field
        readings = observations.get(key, ())
        stamps = timestamps.get(key, ())
        before = bisect_left(stamps, time) - 1
        after = bisect_right(stamps, time)
        if before < 0 or after == len(readings) or stamps[after] - stamps[before] > 65:
            return None
        value = readings[before][1]
        if all(current == value for _, current in readings[before + 1 : after + 1]):
            return value
        return None

    landed_frames = {
        (owner, target, time) for owner, hits in landed.items() for time, target in hits
    }
    frames = defaultdict(list)
    for index, event in enumerate(events):
        key = event["source"], event["target"], event["time"]
        if key in landed_frames and event.get("relation") == "enemy" and event["amount"] > 0:
            frames[key].append((index, event))

    def match_bonus(owner, target, time, scale, bonus):
        frame = frames[owner, target, time]
        if len(frame) != 2 or stable(target, "shield", time) != 0:
            return None
        for primary, extra in (frame, frame[::-1]):
            attack = primary[1]
            name = attack.get("effectName") or ""
            if (
                attack.get("instanceKind") != "attack"
                or not AUTO_NAME.search(name)
                or "crit" in name.lower()
                or extra[1].get("effectHash") != 0
                or extra[1].get("effectName")
            ):
                continue
            base, bonus_ad, modifier = (
                stable(owner, field, time)
                for field in (
                    "baseAttackDamage",
                    "bonusAttackDamage",
                    "attackDamageMultiplierBonus",
                )
            )
            if None in (base, bonus_ad, modifier):
                return None
            baseline = (base + bonus_ad) * (1 + modifier) * scale
            if abs(attack["amount"] - baseline) <= 0.02 and abs(extra[1]["amount"] - bonus) <= 0.02:
                return extra[0]
        return None

    estimates = []
    for owner, hits in landed.items():
        covered = []
        for time, target in hits:
            health = stable(owner, "maxHealth", time)
            if health is None:
                continue
            raw = health * HEAVY_HITTER_HEALTH_RATIO
            estimate = {"time": time, "rawBonus": raw}
            armor = stable(target, "armor", time)
            retained = stable(owner, "armorRemaining", time)
            lethality = stable(owner, "lethality", time)
            if armor is not None and retained is not None and lethality is not None:
                if armor >= 0:
                    effective = max(0, armor * retained - lethality)
                    scale = 100 / (100 + effective)
                else:
                    scale = 2 - 100 / (100 - armor)
                estimate["armorAdjustedBonus"] = raw * scale
                if (index := match_bonus(owner, target, time, scale, raw * scale)) is not None:
                    estimate["recordedDamageIndex"] = index
            covered.append(estimate)
        if covered:
            estimates.append({"participantId": owner, "hits": covered})
    return estimates


def observed_elimination_trigger_times(document, people, selected, provenance, *, verified_damage):
    """Find validated events meeting the published trigger conditions."""
    eliminations = document.get("eliminations", {})
    if (
        eliminations.get("status") != "available"
        or eliminations.get("validation", {}).get("status") != "passed"
    ):
        return {}
    rules = {1322}
    if verified_damage:
        rules.update((3118, 1326))
    if document["summary"].get("mapId") == 12:
        rules.add(1388)
    acquisitions = provenance.get("augmentAcquisitions", [])
    pandora = {
        row["participantId"]: row["firstObservedAt"]
        for row in acquisitions
        if row["augmentId"] in (317, 12317)
    }
    windows = {}
    for row in acquisitions:
        owner, augment = row["participantId"], row["augmentId"]
        start = row["firstObservedAt"]
        if augment not in rules or augment not in selected.get(owner, ()):
            continue
        transmuted = pandora.get(owner)
        if transmuted is None and selected[owner].intersection((317, 12317)):
            continue
        end = transmuted if transmuted is not None and transmuted >= start else math.inf
        windows.setdefault(owner, {})[augment] = (start, end)
    if not windows:
        return {}

    counts = {}
    recent = {}
    previous_death = {}
    recorded_hits = document["damage"].get("events", []) if verified_damage else []
    needs_damage = any(set(owned) & {3118, 1326} for owned in windows.values())
    events = (
        iter(sorted(recorded_hits, key=lambda event: event["time"])) if needs_damage else iter(())
    )
    hit = next(events, None)
    for death in sorted(eliminations["events"], key=lambda event: event["time"]):
        time = death["time"]
        while hit is not None and hit["time"] < time:
            source, target = hit["source"], hit["target"]
            if (
                source in windows
                and target in people
                and people[source]["team"] != people[target]["team"]
                and hit["amount"] > 0
                and hit["time"] > previous_death.get(target, -math.inf)
            ):
                recent.setdefault(target, {})[source] = hit["time"]
            hit = next(events, None)
        victim = death["victim"]
        last_hits = recent.pop(victim, {})
        if victim in people:
            credited = {death.get("killer"), *(death.get("assists") or [])}
            for owner in last_hits.keys() | (credited & windows.keys()):
                if people[owner]["team"] == people[victim]["team"]:
                    continue
                for augment, (start, end) in windows[owner].items():
                    if not start <= time < end or (augment != 3118 and owner not in credited):
                        continue
                    if augment in (3118, 1326) and last_hits.get(owner, -math.inf) < max(
                        start, time - 3
                    ):
                        continue
                    if augment in (1322, 1388) and time == start:
                        continue
                    key = (owner, augment)
                    counts.setdefault(key, []).append(time)
        previous_death[victim] = time
    return counts


def _observed_elimination_triggers(document, people, selected, provenance, *, verified_damage):
    return {
        key: (len(times), times[-1], times)
        for key, times in observed_elimination_trigger_times(
            document, people, selected, provenance, verified_damage=verified_damage
        ).items()
    }


def _biggest_snowball_damage(document, casts, lifetimes):
    levels = defaultdict(list)
    for row in document.get("progression", {}).get("events", ()):
        levels[row["participantId"]].append((row["time"], row["level"]))
    for history in levels.values():
        history.sort()
    events = document["damage"]["events"]
    bonus_indices = set()
    for cast in casts:
        owner = cast["participantId"]
        window = lifetimes.get((owner, BIGGEST_SNOWBALL_EVER))
        if cast.get("ability") != "Mark" or not window:
            continue
        groups = defaultdict(list)
        for index in cast.get("hitEventIndices", ()):
            event = events[index]
            if event.get("effectHash") == MARK_DAMAGE_HASH:
                groups[event["target"], event["time"]].append(index)
        for (_, time), indices in groups.items():
            if len(indices) != 2 or not window[0] <= cast["time"] <= time < window[1]:
                continue
            history = levels[owner]
            level_index = bisect_right(history, (time, math.inf)) - 1
            if level_index < 0:
                continue
            base = 10 + 5 * history[level_index][1]
            first, second = indices
            if events[first]["amount"] == base and events[second]["amount"] != base:
                bonus_indices.add(second)
    return bonus_indices


def _get_jinxed_eliminations(document, observations):
    """Count owner-credited kills with an isolated rocket hit and an agreeing recap."""
    credited_hits = defaultdict(list)
    for hit in document["damage"]["events"]:
        if hit["amount"] > 0:
            credited_hits[hit["source"], hit["target"]].append(hit["time"])
    for times in credited_hits.values():
        times.sort()

    by_victim = defaultdict(list)
    for event in document.get("eliminations", {}).get("events", ()):
        by_victim[event["victim"]].append(event)

    result = {}
    for owner, augments in observations.items():
        witnessed = set()
        for amount, effect, target, time in augments.get(GET_JINXED, ()):
            if effect != GET_JINXED_ROCKET:
                continue
            for event in by_victim[target]:
                if event["killer"] != owner or abs(event["time"] - time) > 0.002:
                    continue
                times = credited_hits[owner, target]
                if (
                    bisect_right(times, event["time"] + 0.002)
                    - bisect_left(times, event["time"] - 0.002)
                    != 1
                ):
                    continue
                if any(
                    row.get("participantId") == owner
                    and (row.get("spellName") or "").lower() == "augment_getjinxed"
                    and row.get("physicalDamage") == math.floor(amount)
                    for row in event.get("damageReceived", ())
                ):
                    witnessed.add((event["time"], target))
        if witnessed:
            times = [time for time, _ in sorted(witnessed)]
            result[owner, GET_JINXED] = (len(times), times[-1], times)
    return result


def analyze_augment_damage(
    document,
    *,
    include_events=False,
    casts=(),
    heavy_hitter_indices=(),
    bees_indices=(),
    en_passant_indices=(),
):
    build = document["source"].get("build")
    modern = build in CURRENT_BUILDS
    supported = modern or build in PROFILE["builds"]
    damage = document.get("damage", {})
    verified = (
        damage.get("status") == "available"
        and damage.get("validation", {}).get("status") == "passed"
    )
    validated_sources = {
        row["participantId"]
        for row in damage.get("validation", {}).get("participants", ())
        if row.get("matches") is True
    }
    partial = modern and damage.get("status") == "partial" and bool(validated_sources)
    people = {player["id"]: player for player in document["summary"]["participants"]}
    details = {
        player["id"]: player
        for player in (document["summary"].get("details") or {}).get("players", [])
    }
    selected = {
        identity: set(
            value
            for value in details.get(identity, {}).get("augments", [])
            if type(value) is int and value > 0
        )
        for identity in people
    }
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    granted_at = {}
    soul_grants = provenance.get("soulGrants", ())
    for grant in (
        *provenance.get("pandoraGrants", ()),
        *provenance.get("transmuteGrants", ()),
        *soul_grants,
    ):
        participant, augment = grant["participantId"], grant["augmentId"]
        if participant in selected:
            selected[participant].add(augment)
            key = (participant, augment)
            granted_at[key] = min(granted_at.get(key, math.inf), grant["firstObservedAt"])
    mapped = {row["augmentId"] for rows in PROFILE["effects"].values() for row in rows}
    if heavy_hitter_indices:
        mapped.add(HEAVY_HITTER)
    if bees_indices:
        mapped.add(BEES)
    if en_passant_indices:
        mapped.add(EN_PASSANT)
    mapped.update(ACQUISITION_REQUIRED_EFFECTS.values())
    mapped.add(BIGGEST_SNOWBALL_EVER)
    if modern:
        mapped = {
            row["augmentId"]
            for key, rows in PROFILE["effects"].items()
            if int(key) in CURRENT_EFFECTS
            for row in rows
        }
        mapped.update(
            value
            for key, value in ACQUISITION_REQUIRED_EFFECTS.items()
            if int(key) in CURRENT_EFFECTS
        )
    acquisitions, resets = defaultdict(set), defaultdict(set)
    for row in provenance.get("augmentAcquisitions", ()):
        identity, augment, time = row["participantId"], row["augmentId"], row["firstObservedAt"]
        if (
            (modern and augment not in PANDORA_IDS)
            or augment in ACQUISITION_REQUIRED_EFFECTS.values()
            or augment == BIGGEST_SNOWBALL_EVER
        ):
            acquisitions[identity, augment].add(time)
        elif augment in PANDORA_IDS:
            resets[identity].add(time)
    for grant in soul_grants:
        acquisitions[grant["participantId"], grant["augmentId"]].add(grant["firstObservedAt"])
    lifetimes = {
        (identity, augment): (
            start,
            min((reset for reset in resets[identity] if reset > start), default=math.inf),
        )
        for (identity, augment), times in acquisitions.items()
        if len(times) == 1
        for start in times
    }
    observations = {
        identity: {augment: [] for augment in augments} for identity, augments in selected.items()
    }
    triggers = (
        _observed_elimination_triggers(
            document, people, selected, provenance, verified_damage=verified
        )
        if build in TRACKER_BUILDS
        else {}
    )
    attributions = []
    if supported and (verified or partial):
        snowball_bonuses = _biggest_snowball_damage(document, casts, lifetimes) if casts else ()
        for index, event in enumerate(damage.get("events", [])):
            source = event["source"]
            target = event["target"]
            amount = event["amount"]
            if (
                source not in people
                or target not in people
                or people[source]["team"] == people[target]["team"]
            ):
                continue
            if not math.isfinite(amount) or amount <= 0:
                continue
            effect = event.get("effectHash")
            if type(effect) is not int:
                continue
            if modern and (
                effect not in CURRENT_EFFECTS or partial and source not in validated_sources
            ):
                continue
            effect_key = str(effect)
            if people[source]["champion"] in PROFILE.get("blockedChampionHashes", {}).get(
                effect_key, []
            ):
                continue
            candidates = {
                row["augmentId"]
                for row in PROFILE["effects"].get(effect_key, [])
                if row["augmentId"] in selected[source]
                and event.get("time", 0) >= granted_at.get((source, row["augmentId"]), 0)
            }
            acquired_effect = ACQUISITION_REQUIRED_EFFECTS.get(effect_key)
            if acquired_effect in selected[source]:
                lifetime = lifetimes.get((source, acquired_effect))
                if lifetime and lifetime[0] <= event.get("time", 0) < lifetime[1]:
                    candidates.add(acquired_effect)
            if index in snowball_bonuses and BIGGEST_SNOWBALL_EVER in selected[source]:
                candidates.add(BIGGEST_SNOWBALL_EVER)
            if index in heavy_hitter_indices and HEAVY_HITTER in selected[source]:
                candidates.add(HEAVY_HITTER)
            if index in bees_indices and BEES in selected[source]:
                candidates.add(BEES)
            if index in en_passant_indices and EN_PASSANT in selected[source]:
                candidates.add(EN_PASSANT)
            if len(candidates) != 1:
                continue
            augment = next(iter(candidates))
            if modern:
                window = lifetimes.get((source, augment))
                if not window or not window[0] <= event["time"] < window[1]:
                    continue
            observations[source][augment].append((amount, effect, target, event.get("time")))
            if include_events:
                attributions.append({"eventIndex": index, "augmentId": augment})
    players = []
    if build == "16.23.841.8428" and any(
        augments.get(GET_JINXED) for augments in observations.values()
    ):
        triggers.update(_get_jinxed_eliminations(document, observations))
    for identity, augments in selected.items():
        rows = []
        for augment in sorted(augments):
            hits = observations[identity][augment]
            times = [
                time for _, _, _, time in hits if type(time) in (int, float) and math.isfinite(time)
            ]
            if not supported:
                status = "unsupported-build"
                reason = "Augment effect identities have not been verified for this replay build."
            elif not verified and not (partial and identity in validated_sources):
                status = "events-unavailable"
                reason = "Verified individual damage events are unavailable for this replay."
            elif augment not in mapped:
                status = "unmapped"
                reason = "No unambiguous dedicated effect mapping is available. Shared item effects and stat amplification are excluded."
            elif hits:
                status = "observed"
                reason = "Damage through augment-associated effects, including modifiers on those hits. This is not extra damage caused by the augment."
            else:
                status = "not-observed"
                reason = "No matching positive damage event was observed. This does not establish zero damage; indirect bonuses are not reconstructed."
            if augment == BIGGEST_SNOWBALL_EVER and hits:
                reason = (
                    "Additional damage records from confirmed Mark impacts whose first record "
                    "matches base Mark damage at the observed level. Partial coverage."
                )
            if augment == HEAVY_HITTER and hits:
                reason = "Recorded bonus records isolated from the normal attack on the same replay frame. Partial coverage."
            if augment == BEES and hits:
                reason = "Associated damage from matching four-tick hive trains. Includes modifiers applied to those hits and covers only unambiguous trains."
            if augment == EN_PASSANT and hits:
                reason = "Matched true damage from vital hits. Partial replay coverage."
            rows.append(
                {
                    "augmentId": augment,
                    "damage": math.fsum(amount for amount, _, _, _ in hits) if hits else None,
                    "instances": len(hits),
                    "championsHit": len({target for _, _, target, _ in hits}) if hits else None,
                    "firstHitAt": min(times, default=None),
                    "lastHitAt": max(times, default=None),
                    "largestHit": max((amount for amount, _, _, _ in hits), default=None),
                    "method": "reconstructed",
                    "metric": "direct"
                    if augment in (HEAVY_HITTER, EN_PASSANT) and hits
                    else "associated",
                    "status": status,
                    "effectHashes": sorted({effect for _, effect, _, _ in hits}),
                    "reason": reason,
                }
            )
            if (identity, augment) in triggers:
                count, last_at, times = triggers[(identity, augment)]
                rows[-1]["eliminationTriggers"] = {
                    "count": count,
                    "lastObservedAt": last_at,
                    "times": times,
                }
        players.append({"participantId": identity, "augments": rows})
    result = {
        "schema": "league-augment-damage/v1",
        "revision": REVISION,
        "status": "partial" if supported and (verified or partial) else "unavailable",
        "scope": "enemy-champions",
        "players": players,
        "provenance": {
            "source": "rofl-effect-events",
            "profileSchema": PROFILE["schema"],
            "build": build,
            "effectField": "effectHash",
            "mappingMethod": PROFILE["mappingMethod"],
            "coverage": "Positive damage events with a unique selected-augment association. No builtin counters, stat/haste benefits, amplification estimates, minion damage or monster damage.",
            "metricMeaning": PROFILE["metricMeaning"],
        },
    }
    if attributions:
        names = json.loads(NAMES_PATH.read_bytes())
        ids = sorted({str(event["augmentId"]) for event in attributions})
        result["eventAttributions"] = attributions
        result["effectNames"] = {
            identity: names[identity]["name"] for identity in ids if identity in names
        }
    return result
