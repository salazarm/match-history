"""Observed ultimate cooldown advances in replay-validated Arcane Axiom matches."""

import json
import math
import struct
from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache
from itertools import chain, groupby

from match_history.analysis.augment_damage import AUTO_NAME, observed_elimination_trigger_times
from match_history.analysis.augment_stat_bonuses import PANDORA_IDS
from match_history.replay.replay_attributes import stable_attribute
from match_history.runtime_paths import APP_ROOT

COOLDOWN_PACKET = 591
ARCANE_AXIOM = 3118
MYSTIC_PUNCH = 1058
RECURSION = 1068
AXIOM_ARC_ITEMS = {6696, 226696}
RECURSION_PROFILES = {
    "Ambessa": ("Lacerate", "AmbessaE", (13, 12, 11, 10, 9), 0, 0),
    "Leblanc": ("Ethereal Chains", "LeblancEMissile", (14, 13.25, 12.5, 11.75, 11), 8, 18),
    "Vladimir": ("Tides of Blood", None, (13, 11, 9, 7, 5), 0, 0),
}
VLADIMIR_E_CHARGE = 0x07B05DA5


def observed_recursion_cooldowns(
    document, acquisitions, timers, native_choices, charge_frames, combat, casts
):
    if not timers or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    upgrades = defaultdict(set)
    for event in (document["summary"].get("details") or {}).get("events", ()):
        if event.get("skillSlot") == 3 and event["participantId"] in timers:
            upgrades[event["participantId"]].add(event["time"])
    cast_times = defaultdict(list)
    for cast in casts:
        cast_times[cast["participantId"], round(cast["time"] * 30)].append(cast["time"])
    impacts = defaultdict(set)
    for hit in document["damage"]["events"]:
        if hit["source"] in timers and hit.get("relation") == "enemy" and hit["amount"] > 0:
            impacts[hit["source"], hit.get("effectName")].add(round(hit["time"] * 30))
    champions = {player["id"]: player["champion"] for player in document["summary"]["participants"]}
    result = []
    for owner, frames in timers.items():
        champion = champions[owner]
        ability, effect, base_by_rank, windup, travel = RECURSION_PROFILES[champion]
        picks = [row for row in acquisitions if row["participantId"] == owner]
        starts = {row["firstObservedAt"] for row in picks if row["augmentId"] == RECURSION}
        ranks = sorted({round(time * 30) for time in upgrades[owner]})
        if not ranks and champion in ("Leblanc", "Vladimir"):
            choices = native_choices.get(owner, ())
            if any(payload[0] >> 4 == 0xE for _, payload in choices):
                continue
            ranks = sorted({round(time * 30) for time, payload in choices if payload[0] >> 4 == 6})
        if len(starts) != 1 or not ranks or len(ranks) > len(base_by_rank):
            continue
        if champion == "Ambessa" and len(ranks) != 5:
            continue
        acquired = next(iter(starts))
        replaced = min(
            (
                row["firstObservedAt"]
                for row in picks
                if row["augmentId"] in PANDORA_IDS and row["firstObservedAt"] >= acquired
            ),
            default=math.inf,
        )
        haste = combat.get((owner, "abilityHaste"), ())
        grants = [
            after_time
            for (before_time, before), (after_time, after) in zip(haste, haste[1:])
            if abs(after_time - acquired) <= 0.15
            and after_time - before_time <= 65
            and before is not None
            and after is not None
            and abs(after - before - 60) <= 0.05
        ]
        if len(grants) != 1:
            continue
        by_tick = defaultdict(set)
        for time, remaining, nominal in frames:
            if (
                max(acquired, grants[0]) < time < replaced
                and 0 < nominal
                and abs(remaining - nominal) <= 0.06
            ):
                by_tick[round(time * 30)].add((time, nominal))
        impact_ticks = impacts[owner, effect]
        for tick, readings in by_tick.items():
            frame = owner, tick - windup
            confirmed = (
                (owner, tick) in charge_frames
                if effect is None
                else any(tick <= impact <= tick + travel for impact in impact_ticks)
            )
            if len(readings) != 1 or len(cast_times[frame]) != 1 or not confirmed:
                continue
            time, nominal = next(iter(readings))
            rank = bisect_left(ranks, tick - windup)
            current = stable_attribute(combat, owner, "abilityHaste", time)
            if not rank or current is None or current < 60:
                continue
            base = base_by_rank[rank - 1]
            modeled = base * 100 / (100 + current)
            if abs(nominal - modeled) <= 0.025:
                result.append(
                    {
                        "participantId": owner,
                        "time": time,
                        "ability": ability,
                        "seconds": base * 100 / (100 + current - 60) - modeled,
                    }
                )
    return sorted(result, key=lambda row: row["time"])


# These ultimates and co-augments were checked against observed slot-3
# cooldown advances. Recasts and takedown-triggered haste need separate checks.
VERIFIED_CO_AUGMENTS = {
    "Fiddlesticks": {2131, 3059, 1392},
    "Kayn": {1326, 3055, 3123},
    "Khazix": {1011, 1048, 2083},
    "Lucian": {1077, 1328, 1344},
    "Lux": {1323, 1332, 1129, 1048, 3150, 1002, 1415},
    "MissFortune": {1048, 3086, 3063},
}
VERIFIED_ADDITIONAL_LOADOUTS = {
    "Chogath": {1138, 1353, 3081, 3170, 3176},
    "Draven": {1384, 3123, 3159, 3170, 3176},
    "Karthus": {1088, 3059, 3081},
    "Kayle": {1071, 1088, 3085},
    "Lucian": {1048, 1051, 1053},
    "Malphite": {1344, 1373, 3263},
    "Nocturne": {1025, 1214, 1322, 1329},
    "Pyke": {1326, 1392, 2083},
    "Urgot": {1322, 1415, 2140, 3172, 3176},
    "Xerath": {1030, 1154, 3075},
    "Zilean": {1205, 1332, 3081},
}
AXIOM_COOLDOWN_CHAMPIONS = (
    VERIFIED_CO_AUGMENTS.keys() | VERIFIED_ADDITIONAL_LOADOUTS.keys() | {"Cassiopeia", "LeeSin"}
)
# Augment_GoH_PentakillAug ability selections.
CASSIOPEIA_AXIOM_UPGRADES = {87349653, 87349671}  # E and W
CASSIOPEIA_UPGRADE_MARKERS = CASSIOPEIA_AXIOM_UPGRADES | {87349665, 87349666, 143659363}
MAD_SCIENTIST = 1053
KARTHUS_REQUIEM = "Requiem"
KARTHUS_DEATH_DEFIED = 233812518
REQUIEM_WINDUP = 8 / 30
# RISE can grant a recast. Shrink Engine grants haste on takedowns.
COMPETING_COOLDOWN_AUGMENTS = {3159, 1373}
ULTIMATE_REVOLUTION = 1088
ULTIMATE_REVOLUTION_COOLDOWN = 0x07EE1C0E
URGOT_RECAST_EFFECT = 239304212
PYKE_RECAST_BUFF = 0x09F39964
PYKE_EARLY_CLOSURE_LOADOUT = {1007, 1389, 3004}
# Death from Below has a 20-second recast window after its half-second cast.
PYKE_RECAST_WINDOW_FROM_CAST = 20.5


@lru_cache(maxsize=1)
def _profile():
    path = (APP_ROOT / "assets") / "replay-cooldowns-16.23.json"
    profile = json.loads(path.read_bytes())
    byte_maps = {int(field): bytes.fromhex(table) for field, table in profile["byteMaps"].items()}
    forms = {
        (bytes.fromhex(header), int(length)): tuple(
            None if field is None else bytes.fromhex(field) for field in fields
        )
        for key, fields in profile["forms"].items()
        for header, length in (key.split(":"),)
    }
    return byte_maps, forms


def decode_cooldown(payload):
    tables, forms = _profile()
    fields = forms.get((payload[:2], len(payload)))
    if fields is None:
        return None
    position = 2
    decoded = []
    for offset, size, field in zip((16, 20, 24, 32), (4, 4, 1, 4), fields):
        if field is None:
            field = payload[position : position + size]
            position += size
        if offset in tables:
            value = field.translate(tables[offset])
            decoded.append(value[0] if offset == 24 else struct.unpack("<f", value)[0])
    remaining, slot, total = decoded
    return slot, remaining, total


def link_thresh_hook_refunds(document, casts, control, timers, combat):
    if not timers:
        return
    ranks, damage_ticks = defaultdict(list), defaultdict(list)
    for event in (document["summary"].get("details") or {}).get("events", ()):
        if event.get("skillSlot") == 1 and event.get("participantId") in timers:
            ranks[event["participantId"]].append(event["time"])
    for upgrades in ranks.values():
        upgrades.sort()
    damage = document["damage"]["events"]
    for hit in damage:
        if hit["source"] in timers and hit.get("relation") == "enemy" and hit["amount"] > 0:
            damage_ticks[hit["source"]].append(round(hit["time"] * 30))
    for ticks in damage_ticks.values():
        ticks.sort()

    for cast in casts:
        if cast.get("ability") != "Death Sentence":
            continue
        hits = cast.get("hitEventIndices", ())
        intervals = cast.get("controlEventIndices", ())
        if len(hits) != 1 or len(intervals) != 1:
            continue
        owner = cast["participantId"]
        readings = timers.get(owner, {})
        at, impact = cast["time"], damage[hits[0]]["time"]
        _, _, _, _, _, end = control[intervals[0]]
        hit_tick, end_tick = round(impact * 30), round(end * 30)
        lockout = {
            value for tick in range(hit_tick, hit_tick + 3) for value in readings.get(tick, ())
        }
        resumed = [
            (tick, value)
            for tick in range(end_tick - 1, end_tick + 2)
            for value in readings.get(tick, ())
            if 40 <= tick - hit_tick < 50 and value > 1
        ]
        if len(lockout) != 1 or abs(next(iter(lockout)) - 0.5) > 0.001 or len(resumed) != 1:
            continue
        tick, remaining = resumed[0]
        resume_time = tick / 30
        rank = bisect_right(ranks[owner], at)
        if not 1 <= rank <= 5 or bisect_right(ranks[owner], resume_time) != rank:
            continue
        haste = stable_attribute(combat, owner, "abilityHaste", at)
        final_haste = stable_attribute(combat, owner, "abilityHaste", resume_time)
        if haste is None or final_haste is None or not 0 <= haste <= 300:
            continue
        if abs(final_haste - haste) > 0.001 or any(
            value is None or abs(value - haste) > 0.001
            for time, value in combat.get((owner, "abilityHaste"), ())
            if at < time < resume_time
        ):
            continue
        ticks = damage_ticks[owner]
        if bisect_right(ticks, round(at * 30)) != bisect_left(ticks, hit_tick):
            continue
        nominal = (19, 16.5, 14, 11.5, 9)[rank - 1] * 100 / (100 + haste)
        if abs(nominal - (tick - hit_tick) / 30 - remaining - 2) <= 0.067:
            cast["cooldownRefundSeconds"] = 2


def cooldown_advances(records, triggers):
    deadline = total = None
    refunds = {}
    for time, group in groupby(sorted(records, key=lambda row: row[0]), key=lambda row: row[0]):
        updates = {value for _, value in group}
        if None in updates or len(updates) != 1:
            deadline = total = None
            continue
        remaining, nominal = updates.pop()
        if not math.isfinite(remaining) or not math.isfinite(nominal) or remaining <= 0:
            deadline = total = None
            continue
        start = bisect_left(triggers, time - 0.12)
        end = bisect_right(triggers, time - 0.08)
        if end - start == 1 and total is not None and abs(nominal - total) < 0.01:
            saved = deadline - time - remaining
            # Budget for timing quantization. Larger advances can be an
            # intervening reset or another proc, and need an independent witness.
            minimum = 0.1 if remaining <= 0.51 else nominal * 0.15 - 0.12
            if minimum < saved <= nominal * 0.30 + 0.12:
                refunds.setdefault(start, []).append((time, round(saved, 2)))
        deadline = time + remaining
        total = nominal or remaining
    return [events[0] for events in refunds.values() if len(events) == 1]


def _xerath_cooldown_records(records, shots):
    """Keep the full cooldown when the last shot also reports the short firing lockout."""
    for time, group in groupby(sorted(records, key=lambda row: row[0]), key=lambda row: row[0]):
        updates = {value for _, value in group}
        shot = bisect_left(shots, time - 0.001)
        if (
            len(updates) == 2
            and None not in updates
            and shot < len(shots)
            and shots[shot] <= time + 0.001
        ):
            lockout = [
                reading for reading in updates if reading[1] == 0 and abs(reading[0] - 0.6) < 0.001
            ]
            full = [
                reading
                for reading in updates
                if math.isfinite(reading[1]) and reading[0] == reading[1] and reading[1] > 0.6
            ]
            if lockout and full:
                updates.remove(lockout[0])
        yield from ((time, reading) for reading in updates)


def _closed_buff_windows(events, effect_hash):
    active = {}
    windows = defaultdict(list)
    for time, added, owner, slot, effect, source in sorted(set(events)):
        prior = active.pop((owner, slot), None)
        if effect != effect_hash:
            continue
        if added and source == owner:
            active[owner, slot] = time
        elif not added and prior is not None and 0 < time - prior <= 90.2:
            windows[owner].append((prior, time))
    return windows


def revolution_cooldown_windows(events):
    return _closed_buff_windows(events, ULTIMATE_REVOLUTION_COOLDOWN)


def death_defied_windows(events):
    return _closed_buff_windows(events, KARTHUS_DEATH_DEFIED)


def _karthus_cooldown_advances(records, triggers, windows, requiem_casts):
    grouped = [
        (time, {value for _, value in group})
        for time, group in groupby(sorted(records, key=lambda row: row[0]), key=lambda row: row[0])
    ]
    refunds = []
    for (baseline, before), (time, after) in zip(grouped, grouped[1:]):
        if not 0 < time - baseline <= 1 or len(before) != 1 or len(after) != 1:
            continue
        previous, current = next(iter(before)), next(iter(after))
        if previous is None or current is None or previous[0] <= 0 or previous[1] != 0:
            continue
        starts = {
            cast
            for opened, closed in windows
            if abs(closed - baseline) <= 0.001 and 0 < closed - opened <= 8
            for cast in requiem_casts
            if opened <= cast < closed
        }
        if len(starts) != 1:
            continue
        cast = starts.pop()
        nominal = previous[0] + baseline - cast - REQUIEM_WINDUP
        if math.isfinite(nominal) and abs(nominal - current[1]) <= 0.035:
            refunds.extend(
                cooldown_advances(
                    [(baseline, (previous[0], current[1])), (time, current)], triggers
                )
            )
    counts = defaultdict(list)
    for time, amount in refunds:
        counts[bisect_right(triggers, time - 0.08) - 1].append((time, amount))
    return sorted(values[0] for values in counts.values() if len(values) == 1)


def observed_mad_scientist_forms(document, acquisitions, combat):
    holders = {
        row["participantId"]: row["firstObservedAt"]
        for row in acquisitions
        if row["augmentId"] == MAD_SCIENTIST
    }
    eliminations = document["eliminations"]
    if not holders or eliminations.get("validation", {}).get("status") != "passed":
        return []
    deaths, purchases = defaultdict(list), defaultdict(list)
    for event in eliminations["events"]:
        deaths[event["victim"]].append(event["time"])
    for event in document.get("progression", {}).get("purchases", ()):
        purchases[event["participantId"]].append(event["time"])
    for event in (document["summary"].get("details") or {}).get("events", ()):
        if event.get("type", "").startswith("ITEM_"):
            purchases[event["participantId"]].append(event["time"])
    forms = []
    for owner, acquired in holders.items():
        cutoff = min(
            (
                row["firstObservedAt"]
                for row in acquisitions
                if row["participantId"] == owner
                and row["augmentId"] in (317, 12317)
                and row["firstObservedAt"] >= acquired
            ),
            default=math.inf,
        )
        health = combat.get((owner, "currentHealth"), ())
        haste = combat.get((owner, "abilityHaste"), ())
        maximum = combat.get((owner, "maxHealth"), ())
        owner_deaths = sorted(deaths[owner])
        last_death = None
        for (old_at, old), (at, value) in zip(health, health[1:]):
            if not acquired <= at < cutoff or old != 0 or value is None or value <= 0:
                continue
            index = bisect_right(owner_deaths, old_at + 0.105) - 1
            if index < 0 or index == last_death or not acquired <= owner_deaths[index] < at:
                continue
            last_death = index
            if any(owner_deaths[index] <= time <= at + 0.15 for time in purchases[owner]):
                continue
            haste_before = bisect_left(haste, at - 0.15, key=lambda row: row[0])
            haste_after = bisect_right(haste, at + 0.15, key=lambda row: row[0])
            hp_before = bisect_left(maximum, at - 0.15, key=lambda row: row[0])
            hp_after = bisect_right(maximum, at + 0.15, key=lambda row: row[0])
            if not (0 < haste_before < haste_after and 0 < hp_before < hp_after):
                continue
            old_haste, new_haste = haste[haste_before - 1][1], haste[haste_after - 1][1]
            old_hp, new_hp = maximum[hp_before - 1][1], maximum[hp_after - 1][1]
            if None in (old_haste, new_haste, old_hp, new_hp):
                continue
            delta = new_haste - old_haste
            if abs(abs(delta) - 70) > 0.01:
                continue
            expected = old_hp / 1.2 if delta > 0 else old_hp * 1.2
            if abs(new_hp - expected) <= 0.05:
                forms.append(
                    {
                        "participantId": owner,
                        "time": max(at, haste[haste_after - 1][0], maximum[hp_after - 1][0]),
                        "form": "tiny" if delta > 0 else "large",
                    }
                )
    return sorted(forms, key=lambda row: row["time"])


def observed_mystic_punch_refunds(document, acquisitions, records, non_champion_damage=()):
    if not records or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    starts = defaultdict(set)
    rerolls = defaultdict(list)
    for row in acquisitions:
        owner, augment, at = row["participantId"], row["augmentId"], row["firstObservedAt"]
        if augment == MYSTIC_PUNCH:
            starts[owner].add(at)
        elif augment in PANDORA_IDS:
            rerolls[owner].append(at)
    attacks = defaultdict(list)
    sources = chain(
        ((hit, "champion") for hit in document["damage"]["events"]),
        ((hit, "other") for hit in non_champion_damage),
    )
    for hit, target in sources:
        owner = hit["source"]
        if (
            owner in records
            and hit.get("relation") == "enemy"
            and hit["amount"] > 0
            and hit.get("instanceKind") == "attack"
        ):
            attacks[owner, round(hit["time"] * 30)].append((hit, target))
    refunds = []
    for owner, frames in records.items():
        if len(starts[owner]) != 1:
            continue
        (acquired,) = starts[owner]
        replaced = min((time for time in rerolls[owner] if time > acquired), default=math.inf)
        prior = {}
        for time, batch in groupby(sorted(frames, key=lambda row: row[0]), key=lambda row: row[0]):
            updates = defaultdict(set)
            uncertain = False
            for _, reading in batch:
                if reading is None:
                    uncertain = True
                elif reading[0] in (0, 1, 2, 3):
                    updates[reading[0]].add(reading[1:])
            if uncertain:
                prior.clear()
            advances = {}
            for slot, values in updates.items():
                previous = prior.pop(slot, None)
                if len(values) != 1:
                    continue
                remaining, nominal = next(iter(values))
                if not 0 <= remaining <= 400 or not 0 <= nominal <= 400:
                    continue
                prior[slot] = time, remaining, nominal
                if previous is None or remaining <= 0.51:
                    continue
                observed_at, old_remaining, old_nominal = previous
                age = time - observed_at
                if not 0 < age <= old_remaining or (
                    nominal > 0 and old_nominal > 0 and abs(nominal - old_nominal) > 0.01
                ):
                    continue
                advance = old_remaining - age - remaining
                if abs(advance - 1.25) <= 0.035:
                    advances[slot] = advance
            if not acquired <= time < replaced or len(advances) < 2 or 3 not in advances:
                continue
            hits = attacks[owner, round(time * 30)]
            if len(hits) != 1 or not AUTO_NAME.search(hits[0][0].get("effectName") or ""):
                continue
            refunds.append(
                {
                    "participantId": owner,
                    "time": time,
                    "hitTarget": hits[0][1],
                    "basicSeconds": sum(value for slot, value in advances.items() if slot != 3),
                    "ultimateSeconds": advances[3],
                    "abilities": len(advances),
                }
            )
    return sorted(refunds, key=lambda row: row["time"])


def observed_axiom_cooldowns(
    document,
    records,
    *,
    casts=(),
    revolution_windows=None,
    pyke_recast_events=(),
    karthus_passive_windows=None,
    cassiopeia_upgrades=None,
):
    if not records or document["summary"].get("mapId") != 12:
        return []
    if document["damage"].get("validation", {}).get("status") != "passed":
        return []
    people = {player["id"]: player for player in document["summary"]["participants"]}
    purchases = document.get("progression", {}).get("purchases")
    # Require replay inventory to identify competing Axiom Arc refunds.
    if not purchases:
        return []
    competing_starts = {}
    for row in purchases:
        if row["itemId"] in AXIOM_ARC_ITEMS:
            owner = row["participantId"]
            time = row["time"] if row.get("action") == "purchase" else 0
            competing_starts[owner] = min(time, competing_starts.get(owner, math.inf))
    details = document["summary"].get("details", {}).get("players", [])
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    received_grants = {
        row["participantId"]
        for kind in ("pandoraGrants", "transmuteGrants")
        for row in provenance.get(kind, ())
    }
    competing_augment_starts = {}
    revolution_start = {}
    acquisitions = defaultdict(list)
    for row in provenance.get("augmentAcquisitions", ()):
        acquisitions[row["participantId"]].append((row["firstObservedAt"], row["augmentId"]))
        if row["augmentId"] == ULTIMATE_REVOLUTION:
            owner = row["participantId"]
            revolution_start[owner] = min(
                row["firstObservedAt"], revolution_start.get(owner, math.inf)
            )
        if row["augmentId"] in COMPETING_COOLDOWN_AUGMENTS:
            owner = row["participantId"]
            competing_augment_starts[owner] = min(
                row["firstObservedAt"], competing_augment_starts.get(owner, math.inf)
            )
    selected = {}
    replaced_at = {}
    deaths_near_refund = {}
    deaths = defaultdict(list)
    for event in document.get("eliminations", {}).get("events", ()):
        deaths[event["victim"]].append(event["time"])
    pyke_casts = {}
    xerath_shots = {}
    karthus_casts = {}
    pyke_recast_windows = _closed_buff_windows(pyke_recast_events, PYKE_RECAST_BUFF)
    pyke_recast_starts = defaultdict(list)
    for time, added, owner, _, effect, source in pyke_recast_events:
        if added and effect == PYKE_RECAST_BUFF and owner == source:
            pyke_recast_starts[owner].append(time)
    early_closure_only = set()
    urgot_recasts = {}
    revolution_owners = set()
    revolution_windows = revolution_windows or {}
    cassiopeia_upgrades = cassiopeia_upgrades or {}
    for row in details:
        owner = row["id"]
        augments = set(row.get("augments") or ()) - {0}
        champion = people[owner]["champion"]
        allowed = VERIFIED_CO_AUGMENTS.get(champion)
        co_augments = augments - {ARCANE_AXIOM}
        supported = (allowed is not None and co_augments <= allowed) or (
            co_augments == VERIFIED_ADDITIONAL_LOADOUTS.get(champion)
        )
        historical = False
        timeline = acquisitions.get(owner, ())
        starts = {time for time, augment in timeline if augment == ARCANE_AXIOM}
        if len(starts) == 1:
            acquired = next(iter(starts))
            if champion == "Cassiopeia" and augments == {3176, 3172, 1029, 1116, 1205, 1243}:
                grants = {
                    (entry["firstObservedAt"], entry["grantingAugmentId"], entry["augmentId"])
                    for entry in provenance.get("transmuteGrants", ())
                    if entry["participantId"] == owner
                }
                historical = (
                    grants == {(acquired, 1243, 2054), (acquired, 1243, ARCANE_AXIOM)}
                    and {augment for _, augment in timeline} <= augments | {2054, ARCANE_AXIOM}
                    and cassiopeia_upgrades.get(owner) == CASSIOPEIA_AXIOM_UPGRADES
                )
            elif champion == "Lucian" and co_augments == {3176, 3170, 1238, 1336, 1315}:
                grants = {
                    (entry["firstObservedAt"], entry["grantingAugmentId"], entry["augmentId"])
                    for entry in provenance.get("transmuteGrants", ())
                    if entry["participantId"] == owner
                }
                transmute_starts = {time for time, augment in timeline if augment == 1238}
                historical = (
                    len(transmute_starts) == 1
                    and acquired < (transmuted := next(iter(transmute_starts)))
                    and grants == {(transmuted, 1238, 2072)}
                    and {augment for _, augment in timeline} <= augments | {2072}
                    and not any(
                        entry["participantId"] == owner
                        for entry in provenance.get("pandoraGrants", ())
                    )
                )
            elif champion == "LeeSin" and co_augments == {12317, 2078, 3004}:
                swaps = {time for time, augment in timeline if augment == 12317}
                if len(swaps) == 1 and acquired < (swap := next(iter(swaps))):
                    historical = {augment for time, augment in timeline if time < swap} == {
                        3004,
                        ARCANE_AXIOM,
                    } and any(
                        entry["participantId"] == owner
                        and entry["pandoraId"] == 12317
                        and entry["firstObservedAt"] >= swap
                        for entry in provenance.get("pandoraGrants", ())
                    )
                    if historical:
                        replaced_at[owner] = swap
                        competing_augment_starts[owner] = min(
                            swap, competing_augment_starts.get(owner, math.inf)
                        )
        needs_early_closure = champion == "Pyke" and co_augments == PYKE_EARLY_CLOSURE_LOADOUT
        if (
            owner in records
            and (
                historical
                or (
                    (supported or needs_early_closure)
                    and owner not in received_grants
                    and ARCANE_AXIOM in augments
                )
            )
            and (
                not (co_augments & COMPETING_COOLDOWN_AUGMENTS) or owner in competing_augment_starts
            )
            and (
                owner in competing_starts
                or not AXIOM_ARC_ITEMS.intersection(row.get("items") or ())
            )
        ):
            selected[owner] = {ARCANE_AXIOM}
            if champion == "Karthus":
                competing_augment_starts[owner] = min(
                    competing_augment_starts.get(owner, math.inf), revolution_start.get(owner, 0)
                )
                karthus_casts[owner] = [
                    cast["time"]
                    for cast in casts
                    if cast["participantId"] == owner
                    and cast.get("ability") == KARTHUS_REQUIEM
                    and cast.get("hitEventIndices")
                ]
            elif ULTIMATE_REVOLUTION in co_augments:
                revolution_owners.add(owner)
            if needs_early_closure:
                early_closure_only.add(owner)
            if champion == "Pyke":
                pyke_casts[owner] = sorted(
                    cast["time"]
                    for cast in casts
                    if cast["participantId"] == owner and cast.get("ability") == "Death from Below"
                )
            if champion == "Urgot":
                urgot_recasts[owner] = [
                    hit["time"]
                    for hit in document["damage"].get("events", ())
                    if hit["source"] == owner and hit.get("effectHash") == URGOT_RECAST_EFFECT
                ]
            if champion == "Xerath":
                xerath_shots[owner] = sorted(
                    cast["time"]
                    for cast in casts
                    if cast["participantId"] == owner
                    and cast.get("ability") == "Rite of the Arcane"
                )
            if MAD_SCIENTIST in co_augments:
                deaths_near_refund[owner] = deaths[owner]
    triggers = observed_elimination_trigger_times(
        document, people, selected, provenance, verified_damage=True
    )

    def advances(owner, times):
        if owner in karthus_casts:
            return _karthus_cooldown_advances(
                records[owner],
                times,
                (karthus_passive_windows or {}).get(owner, ()),
                karthus_casts[owner],
            )
        owner_records = records[owner]
        if owner in xerath_shots:
            owner_records = _xerath_cooldown_records(owner_records, xerath_shots[owner])
        return cooldown_advances(owner_records, times)

    return [
        {
            "participantId": owner,
            **({"replacedAt": replaced_at[owner]} if owner in replaced_at else {}),
            "qualifyingDeaths": times,
            "refunds": [
                {"time": time, "seconds": seconds}
                for time, seconds in advances(owner, times)
                if time <= document["summary"]["durationSeconds"]
                and time < competing_starts.get(owner, math.inf)
                and time < competing_augment_starts.get(owner, math.inf)
                and not any(abs(time - hit) <= 0.25 for hit in urgot_recasts.get(owner, ()))
                and not any(abs(time - death) <= 1 for death in deaths_near_refund.get(owner, ()))
                and (
                    owner not in revolution_owners
                    or any(
                        start < time < end
                        and not any(start <= death <= time for death in deaths[owner])
                        for start, end in revolution_windows.get(owner, ())
                    )
                )
                and (
                    owner not in pyke_casts
                    or (
                        (index := bisect_right(pyke_casts[owner], time)) > 0
                        and (
                            (
                                owner not in early_closure_only
                                and time - pyke_casts[owner][index - 1]
                                > PYKE_RECAST_WINDOW_FROM_CAST
                            )
                            or owner in early_closure_only
                            and any(
                                start - 0.12 <= pyke_casts[owner][index - 1] <= end < time
                                and not any(
                                    end < opened <= time for opened in pyke_recast_starts[owner]
                                )
                                for start, end in pyke_recast_windows.get(owner, ())
                            )
                        )
                    )
                )
            ],
        }
        for (owner, augment), times in triggers.items()
        if augment == ARCANE_AXIOM
    ]
