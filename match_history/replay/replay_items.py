"""Item activations with a verified owner and target in the replay."""

import json
import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import chain, groupby

from match_history.analysis.augment_damage import AUTO_NAME
from match_history.analysis.augment_stat_bonuses import CHAMPIONS, PANDORA_IDS
from match_history.analysis.damage_origin import MARK_DAMAGE_HASH, classify
from match_history.replay.packets.packet530_current import decode as decode_damage
from match_history.replay.replay_attributes import stable_attribute
from match_history.replay.replay_auto_attacks import (
    MELEE,
    RANGED,
    RANGED_WINDUP_PROFILES,
    REPLAY_TICKS_PER_SECOND,
    WINDUP_PROFILES,
    windup_ticks,
)
from match_history.runtime_paths import APP_ROOT

STATIKK_SHIV = 3087
RAPID_FIRECANNON = 3094
ENERGIZED_ITEMS = {STATIKK_SHIV, RAPID_FIRECANNON}
FIRECANNON_DAMAGE = 40
ENERGIZED_CHARGE = 0x05FDC885
STATIKK_ARAM_DAMAGE = 70
THE_COLLECTOR = 6676
BLOODTHIRSTER = 3072
ITEM_PEAK_STATS = {
    6665: ("armor", "magicResistance"),
    226665: ("armor", "magicResistance"),
    3089: ("abilityPower",),
    223089: ("abilityPower",),
    773089: ("abilityPower",),
}
ECLIPSE = 6692
RAGEBLADE = 3124
RAGEBLADE_BUFF = 230252501
RAGEBLADE_WRATH_RIVALS = {3091, 3115, STATIKK_SHIV, RAPID_FIRECANNON}
ECLIPSE_SHIELD_BUFF = 0x099D63E4
ECLIPSE_REVIEWED_MELEE = MELEE | {"Aatrox", "LeeSin", "Pantheon", "Riven", "XinZhao"}
HEARTSTEEL = 3084
WEAPON_OF_DESTINY = 3081
WOOGLET_WITCHCAP = 228002
# Patch 26.23 stat growth per upgrade. Percentages are stored as fractions so
# rates for decoded attributes can be compared directly with replay readings.
DESTINY_STATS = {
    3084: {"maxHealth": 75},
    3072: {"bonusAttackDamage": 3, "lifesteal": 0.025},
    6676: {"bonusAttackDamage": 2, "lethality": 4 / 3, "criticalStrikeChance": 0.05 / 3},
    3089: {"unscaledAbilityPower": 10},
    3157: {"unscaledAbilityPower": 5, "armor": 5},
    4645: {"unscaledAbilityPower": 5, "flatMagicPen": 1.5},
    3135: {"unscaledAbilityPower": 5, "percentMagicPen": 0.009},
    4646: {"unscaledAbilityPower": 10 / 3, "flatMagicPen": 1, "percentMoveSpeed": 0.01},
    6665: {"maxHealth": 25, "armor": 10 / 3, "magicResistance": 10 / 3},
    3748: {"bonusAttackDamage": 3, "maxHealth": 37.5},
    2517: {"bonusAttackDamage": 3, "omnivamp": 0.025},
    WOOGLET_WITCHCAP: {"unscaledAbilityPower": 10 / 3, "armor": 10 / 3, "abilityHaste": 4 / 3},
}
TITANIC_HYDRA = 3748
BLADE_OF_THE_RUINED_KING = 3153
LICH_BANE = 3100
LICH_BANE_SPELLBLADE = 0x0F9E8165
SPELLBLADE_ITEMS = {
    3057: (0x0079EBBE, 1, 0, "Sheen"),
    3078: (0x0448C035, 2, 0, "Trinity Force"),
    LICH_BANE: (LICH_BANE_SPELLBLADE, 0.75, 0.45, "Lich Bane"),
    6662: (0x09989856, 1.5, 0, "Iceborn Gauntlet"),
}
SUNFIRE_AEGIS = 3068
SUNFIRE_AURA = 0x04944CE1
UNENDING_DESPAIR = 2502
STORMSURGE = 4646
STORMSURGE_UPGRADE = 3150
SQUALL_MARK = 0x0EA73E86
HEARTSTEEL_TARGET_COOLDOWN = 128669478
STEEL_YOUR_HEART = 1152
HEARTSTEEL_HEALTH_QUEST = 1589566317
RUNAANS_HURRICANE = 3085
FROZEN_HEART = 3110
FROZEN_HEART_AURA = 55332065
KNIGHTS_VOW = 3109
KNIGHTS_VOW_DAMAGE = 0x073F9097
KNIGHTS_VOW_KNIGHT = 0x0B3B6D64
KNIGHTS_VOW_LIEGE = 0x09B102D5
SORCERY_ELIXIR = 2139
SORCERY_ELIXIR_EFFECT = 0x0A986579
WRATH_ELIXIR = 2140
WRATH_ELIXIR_EFFECT = 0x09EE7858
LUDENS_ECHO_MISSILE = 0x043308E5  # 6655Missile
CIRCLE_OF_DEATH = 1015
# Buff hash -> (item ID, damage hash, replay ticks per hit, display name).
PERIODIC_ITEM_EFFECTS = {
    0x08399FDE: (2503, 0, 16, "Blackfire Torch burn (estimated)"),  # 2503Burn
    0x09899F1E: (6653, 0, 16, "Liandry's Torment burn (estimated)"),  # 6653Burn
    0x0D785486: (3118, 1782721020, 8, "Malignance ground damage (estimated)"),  # 3118VisualDebuff
}
# Damage hashes of installed item SpellObjects, scoped to the verified replay build.
ITEM_DAMAGE_EFFECTS = {
    0x0A79D365: (3074, "Ravenous Hydra active"),  # 3074Active
    0x0D79D365: (3077, "Tiamat active"),  # 3077Active
    0x077949A5: (6631, "Stridebreaker active"),  # 6631Active
    LUDENS_ECHO_MISSILE: (6655, "Luden's Echo"),
    0x0E794905: (6698, "Profane Hydra active"),  # 6698Active
    0x0879D445: (3152, "Hextech Rocketbelt active"),  # 3152Active
    0x043CD8B5: (3152, "Hextech Rocketbelt active"),  # 3152Missile
    KNIGHTS_VOW_DAMAGE: (KNIGHTS_VOW, "Knight's Vow redirection"),  # ItemKnightsVow
}

# Champion-specific bolt effects from the installed spell definitions.
HURRICANE_BOLTS = {
    ("Ashe", 0x02790DDB),  # ItemHurricaneAsheAttack
    ("Jinx", 0x07788A6B),  # ItemHurricaneJinxAttack
    ("Kalista", 0x04D2320B),  # ItemHurricaneKalistaAttack
    ("Yunara", 0x0084BEB4),  # ItemHurricaneYunaraQAttackCrit
    ("Yunara", 0x06F00B44),  # ItemHurricaneYunaraAttackCrit
    ("Yunara", 0x0515B07B),  # ItemHurricaneYunaraQAttack
    ("Yunara", 0x01A246EB),  # ItemHurricaneYunaraAttack
}


def item_inventory_changes(document, item_id):
    if document["summary"].get("mapId") != 12:
        return {}
    progression = document.get("progression", {})
    details = document["summary"].get("details") or {}
    changes = defaultdict(set)
    for row in chain(
        details.get("events", ()), progression.get("events", ()), progression.get("purchases", ())
    ):
        action = row.get("type") or row.get("action")
        if action == "ITEM_UNDO":
            if item_id not in (row.get("beforeId"), row.get("afterId")):
                continue
            owned = row.get("afterId") == item_id
        elif row.get("itemId") != item_id:
            continue
        elif action in ("ITEM_PURCHASED", "buy", "purchased", "purchase"):
            owned = True
        elif action in ("ITEM_SOLD", "ITEM_DESTROYED", "sell", "sold", "destroyed", "destroy"):
            owned = False
        else:
            continue
        changes[row["participantId"]].add((row["time"], owned))
    return {
        owner: [
            (time, {owned for _, owned in readings} == {True})
            for time, readings in groupby(sorted(history), key=lambda change: change[0])
        ]
        for owner, history in changes.items()
        if any(owned for _, owned in history)
    }


def collector_bonus_gold(document, native_ownership=None):
    eliminations = document["eliminations"]
    if eliminations.get("validation", {}).get("status") != "passed":
        return []
    ownership = item_inventory_changes(document, THE_COLLECTOR)
    if native_ownership:
        ownership.update(native_ownership)
    roster = {player["id"]: player["team"] for player in document["summary"]["participants"]}
    result = []
    for owner, changes in ownership.items():
        if owner not in roster:
            continue
        timestamps = [time for time, _ in changes]
        kill_times = []
        for event in eliminations["events"]:
            victim, time = event["victim"], event["time"]
            if (
                event.get("killer") != owner
                or victim not in roster
                or roster[victim] == roster[owner]
            ):
                continue
            index = bisect_left(timestamps, time)
            if (
                index
                and (index == len(timestamps) or timestamps[index] != time)
                and changes[index - 1][1]
            ):
                kill_times.append(time)
        if kill_times:
            result.append({"participantId": owner, "killTimes": kill_times, "goldPerKill": 25})
    return result


def _ability_power_readings(combat, owner):
    fields = ("unscaledAbilityPower", "abilityPowerMultiplierBonus")
    readings = sorted(
        (
            (time, field, amount)
            for field in fields
            for time, amount in combat.get((owner, field), ())
        ),
        key=lambda row: row[0],
    )
    stats = {}
    for time, frame in groupby(readings, key=lambda row: row[0]):
        stats.update((field, amount) for _, field, amount in frame)
        base, multiplier = (stats.get(field) for field in fields)
        if base is not None and multiplier is not None:
            yield time, base * (1 + multiplier)


def observed_item_stat_peaks(inventory, combat):
    peaks = []
    for item_id, owners in inventory.items():
        for owner, history in owners.items():
            for stat in ITEM_PEAK_STATS[item_id]:
                maximum = None
                readings = (
                    _ability_power_readings(combat, owner)
                    if stat == "abilityPower"
                    else combat.get((owner, stat), ())
                )
                for time, amount in readings:
                    if amount is None or (maximum is not None and amount <= maximum):
                        continue
                    before = bisect_left(history, time, key=lambda row: row[0])
                    if (
                        before
                        and history[before - 1][1]
                        and before == bisect_right(history, time, key=lambda row: row[0])
                    ):
                        maximum = amount
                        peaks.append(
                            {
                                "participantId": owner,
                                "itemId": item_id,
                                "stat": stat,
                                "time": time,
                                "value": amount,
                            }
                        )
    return peaks


def non_champion_damage_events(
    packets, owners, champions, tracked_players, build, *, mark_players=()
):
    """Retain outgoing hits and incoming damage for impact and healing attribution only."""
    tracked_entities = {
        entity: player for entity, player in owners.items() if player in tracked_players
    }
    events = []
    for time, payload in packets:
        try:
            packet = decode_damage(payload)
        except ValueError:
            continue
        source, target = packet.get("field40"), packet.get("field24")
        amount = packet.get("amount")
        if not source or not target or amount is None or amount <= 0:
            continue
        if target not in owners and (
            source in tracked_entities or owners.get(source) in mark_players
        ):
            owner = owners[source]
            origin = classify(packet, champions[owner], build)
            if source not in tracked_entities and origin.get("effectHash") != MARK_DAMAGE_HASH:
                continue
            events.append(
                {
                    "time": time,
                    "source": owner,
                    "target": target,
                    "amount": amount,
                    "relation": "enemy",
                    **origin,
                }
            )
        if target in tracked_entities and source not in owners:
            events.append(
                {
                    "time": time,
                    "source": source,
                    "target": tracked_entities[target],
                    "amount": amount,
                }
            )
    return events


def _isolated_collector_companions(attack, companions, combat, deaths, ownership):
    owner, target, time = attack["source"], attack["target"], attack["time"]
    history = ownership.get(owner, ())
    index = bisect_left(history, time, key=lambda row: row[0])
    if not index or not history[index - 1][1]:
        return False
    if index < len(history) and history[index][0] == time:
        return False
    if any(hit["time"] != time for hit in companions):
        return False
    execute = [hit for hit in companions if hit.get("effectHash") == 1782721020]
    if len(execute) != 1 or execute[0]["target"] != target:
        return False
    if any(hit is not execute[0] and hit.get("effectHash") != 60260844 for hit in companions):
        return False
    amount = execute[0]["amount"]
    recaps = [
        entry
        for death in deaths.get((owner, target), ())
        if abs(death["time"] - time) < 0.05
        for entry in death.get("damageReceived", ())
        if entry.get("participantId") == owner
        and not entry.get("basic")
        and not entry.get("spellName")
        and entry.get("trueDamage") == int(amount)
        and amount >= 1
    ]
    health = combat.get((target, "currentHealth"), ())
    at = bisect_left(health, time, key=lambda row: row[0])
    maximum = stable_attribute(combat, target, "maxHealth", time)
    if len(recaps) != 1 or not maximum or not 0 < at < len(health):
        return False
    (start, before), (end, after) = health[at - 1 : at + 1]
    same_target_total = attack["amount"] + sum(
        hit["amount"] for hit in companions if hit["target"] == target
    )
    return (
        time - start <= 0.1
        and end - time <= 0.1
        and before is not None
        and after == 0
        and abs(before - same_target_total) <= 0.06
        and 0 < amount <= 0.05 * maximum < before - amount
    )


def matched_bloodthirster_healing(document, inventory, combat, non_champion_damage=()):
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    hits, incoming = defaultdict(list), defaultdict(list)
    deaths = defaultdict(list)
    eliminations = document.get("eliminations", {})
    if eliminations.get("validation", {}).get("status") == "passed":
        for death in eliminations["events"]:
            if death.get("damageContributionScope") == "death-recap":
                deaths[death["killer"], death["victim"]].append(death)
    collector = item_inventory_changes(document, THE_COLLECTOR) if deaths else {}
    events = document["damage"]["events"]
    if non_champion_damage:
        events = sorted(chain(events, non_champion_damage), key=lambda event: event["time"])
    for event in events:
        if event["amount"] <= 0:
            continue
        if event["source"] in inventory:
            hits[event["source"]].append(event)
        if event["target"] in inventory:
            incoming[event["target"]].append(event["time"])
    healing = []
    for owner, history in inventory.items():
        health = combat.get((owner, "currentHealth"), ())
        outgoing = hits[owner]
        for event in outgoing:
            time = event["time"]
            owned = bisect_left(history, time, key=lambda row: row[0]) - 1
            if (
                owned < 0
                or not history[owned][1]
                or event.get("relation") != "enemy"
                or event.get("instanceKind") != "attack"
                or not AUTO_NAME.search(event.get("effectName") or "")
            ):
                continue
            left = bisect_left(health, time - 0.12, key=lambda row: row[0])
            right = bisect_right(health, time + 0.12, key=lambda row: row[0])
            if right - left < 2:
                left = bisect_left(health, time - 0.18, key=lambda row: row[0])
                right = bisect_right(health, time + 0.18, key=lambda row: row[0])
            dense_window = right - left > 2
            if dense_window:
                split = bisect_left(health, time, left, right, key=lambda row: row[0])
                if left < split < right:
                    left, right = split - 1, split + 1
            if right - left != 2:
                continue
            (start, before), (end, after) = health[left:right]
            check_end = max(time, end)
            if (
                start >= time
                or end < time - 0.034
                or before is None
                or after is None
                or not 0 < before < after
                or history[owned][0] >= start
                or bisect_left(incoming[owner], start) != bisect_right(incoming[owner], check_end)
                or bisect_right(history, check_end, key=lambda row: row[0]) != owned + 1
            ):
                continue
            lifesteal = stable_attribute(combat, owner, "lifesteal", time)
            maximum = _recent_combat_value(combat, owner, "maxHealth", time, 65)
            if lifesteal is None or abs(lifesteal - 0.15) > 0.0001 or maximum is None:
                continue
            outgoing_start = bisect_left(outgoing, start, key=lambda row: row["time"])
            outgoing_end = bisect_right(outgoing, check_end, key=lambda row: row["time"])
            raw_healing = event["amount"] * 0.15
            missing_health = maximum - before
            if dense_window and missing_health <= raw_healing + 0.06:
                continue
            expected = min(raw_healing, missing_health)
            if outgoing_end - outgoing_start != 1:
                companions = [
                    hit for hit in outgoing[outgoing_start:outgoing_end] if hit is not event
                ]
                if missing_health <= raw_healing + 0.06 or not _isolated_collector_companions(
                    event, companions, combat, deaths, collector
                ):
                    continue
            if expected > 0 and abs(after - before - expected) <= 0.06:
                healing.append({"participantId": owner, "time": time, "amount": after - before})
    return healing


def matched_rageblade_wrath(document, inventory, rivals, combat):
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return {}
    hits = document["damage"]["events"]
    frames = defaultdict(list)
    for index, hit in enumerate(hits):
        owner = hit["source"]
        if owner in inventory and hit.get("relation") == "enemy" and hit["amount"] > 0:
            frames[owner, round(hit["time"] * REPLAY_TICKS_PER_SECOND)].append(index)
    matched = {}
    for (owner, _), indices in frames.items():
        autos = [
            hits[index]
            for index in indices
            if AUTO_NAME.search(hits[index].get("effectName") or "")
        ]
        if len(autos) != 1:
            continue
        auto = autos[0]
        at, target = auto["time"], auto["target"]
        history = inventory[owner]
        before = bisect_left(history, at, key=lambda row: row[0])
        if not before or not history[before - 1][1]:
            continue
        if before < len(history) and history[before][0] == at:
            continue
        competing = False
        for item in rivals.values():
            history = item.get(owner, ())
            before = bisect_left(history, at, key=lambda row: row[0])
            if (before and history[before - 1][1]) or (
                before < len(history) and history[before][0] == at
            ):
                competing = True
                break
        if competing:
            continue
        flat = stable_attribute(combat, owner, "flatMagicPen", at)
        retained = stable_attribute(combat, owner, "magicResistanceRemaining", at)
        resistance = stable_attribute(combat, target, "magicResistance", at)
        if (
            flat is None
            or flat < 0
            or retained is None
            or not 0 <= retained <= 1
            or resistance is None
            or resistance < 0
        ):
            continue
        mitigation = 1 + max(0, resistance * retained - flat) / 100
        candidates = [
            index
            for index in indices
            if hits[index]["target"] == target
            and hits[index].get("effectHash") == 1782721020
            and not hits[index].get("effectName")
            and abs(hits[index]["amount"] * mitigation - 30) <= 0.02
        ]
        if len(candidates) == 1:
            matched[candidates[0]] = (RAGEBLADE, "Rageblade Wrath (estimated)", owner)
    return matched


def _rageblade_full_stack_start(speed, start, end):
    tolerance = 0.0002
    before = bisect_right(speed, start - 0.035, key=lambda row: row[0]) - 1
    if before < 0 or start - speed[before][0] > 4:
        return None
    baseline = speed[before][1]
    if baseline is None:
        return None
    steps = 0
    previous = baseline
    full_at = None
    for time, value in speed[before + 1 :]:
        if value is None or time > end + 0.101:
            break
        if full_at is not None:
            if abs(value - previous) <= tolerance:
                continue
            if start <= full_at and time >= end - 0.101 and abs(value - baseline) <= tolerance:
                return full_at
            break
        if time >= end or (steps == 0 and time > start + 0.201):
            break
        delta = value - previous
        if abs(delta) <= tolerance:
            continue
        if abs(delta - 0.08) > tolerance:
            break
        previous = value
        steps += 1
        if steps == 4:
            full_at = time
    return None


def observed_rageblade_windows(buffs, inventory, duration, combat=None):
    if not inventory:
        return []
    active = {}
    windows = defaultdict(list)
    relevant = {event for event in buffs if event[2] in inventory}
    for time, frame in groupby(sorted(relevant), key=lambda row: row[0]):
        if time > duration:
            break
        slots = defaultdict(list)
        for _, added, owner, slot, effect, source in frame:
            slots[owner, slot].append((added, effect, source))
        for key, transitions in slots.items():
            owner, _ = key
            start = active.pop(key, None)
            if len(transitions) != 1:
                continue
            added, effect, source = transitions[0]
            if effect != RAGEBLADE_BUFF:
                continue
            history = inventory[owner]
            index = bisect_left(history, time, key=lambda row: row[0]) - 1
            if index < 0 or not history[index][1]:
                continue
            if index + 1 < len(history) and history[index + 1][0] == time:
                continue
            if added and source == owner:
                active[key] = start if start is not None and history[index][0] < start else time
            elif not added and start is not None and history[index][0] < start < time:
                windows[owner].append((start, time))

    result = []
    for owner, intervals in windows.items():
        speed = (combat or {}).get((owner, "attackSpeed"), ())
        merged = []
        for start, end in sorted(intervals):
            if merged and start < merged[-1]["end"]:
                merged[-1]["end"] = max(end, merged[-1]["end"])
                merged[-1].pop("fullStackStart", None)
            else:
                window = {"participantId": owner, "start": start, "end": end}
                full_at = _rageblade_full_stack_start(speed, start, end)
                if full_at is not None:
                    window["fullStackStart"] = full_at
                merged.append(window)
        result.extend(merged)
    return sorted(result, key=lambda row: (row["start"], row["participantId"]))


def observed_eclipse_shields(document, buffs, inventory, combat):
    if not inventory:
        return []
    champions = {p["id"]: p["champion"] for p in document["summary"]["participants"]}
    activations = []
    slots = defaultdict(list)
    for time, added, owner, slot, effect, source in sorted(set(buffs), key=lambda row: row[0]):
        if owner in inventory:
            slots[owner, slot].append((time, added, effect, source))
    starts = defaultdict(list)
    for (owner, _), transitions in slots.items():
        for index, (time, added, effect, source) in enumerate(transitions):
            if added and effect == ECLIPSE_SHIELD_BUFF and source == owner:
                following = transitions[index + 1 : index + 3]
                ambiguous = len(following) == 2 and following[0][0] == following[1][0]
                starts[time, owner].append(following[0] if following and not ambiguous else None)
    if not starts:
        return []

    deaths = defaultdict(list)
    eliminations = document["eliminations"]
    validated = (
        document["damage"].get("validation", {}).get("status") == "passed"
        and eliminations.get("validation", {}).get("status") == "passed"
    )
    incoming = defaultdict(list)
    if validated:
        for event in eliminations["events"]:
            deaths[event["victim"]].append(event["time"])
        for event in document["damage"]["events"]:
            if event.get("relation") == "enemy" and event["amount"] > 0:
                incoming[event["target"]].append(event["time"])

    for (time, owner), following in sorted(starts.items()):
        history = inventory[owner]
        before = bisect_left(history, time, key=lambda row: row[0])
        if (
            not before
            or not history[before - 1][1]
            or (before < len(history) and history[before][0] == time)
        ):
            continue
        activation = {"participantId": owner, "time": time}
        activations.append(activation)
        champion = champions[owner]
        if champion not in ECLIPSE_REVIEWED_MELEE and champion not in RANGED:
            continue
        bonus = stable_attribute(combat, owner, "bonusAttackDamage", time)
        if bonus is None or bonus < 0:
            continue
        meter = combat.get((owner, "shield"), ())
        start = bisect_left(meter, time - 0.15, key=lambda row: row[0])
        finish = bisect_right(meter, time + 0.15, key=lambda row: row[0])
        if not start or meter[start - 1][1] != 0:
            continue
        for observed, amount in meter[start:finish]:
            if amount is None:
                break
            if amount <= 0:
                continue
            expected = (150 + 0.4 * bonus) * (0.5 if champion in RANGED else 1)
            if abs(amount - expected) <= 0.15:
                activation["grant"] = {"time": max(time, observed), "amount": amount}
                if len(following) == 1 and following[0] is not None:
                    end, added, effect, _ = following[0]
                    if (
                        not added
                        and effect == ECLIPSE_SHIELD_BUFF
                        and time < end < time + 1.9
                        and not any(time - 0.15 <= death <= end + 0.105 for death in deaths[owner])
                        and any(abs(hit - end) <= 0.105 for hit in incoming[owner])
                    ):
                        broken = _observed_shield_break(meter, observed, end)
                        if broken is not None:
                            activation["breakObservedAt"] = broken
            break
    return activations


def _observed_shield_break(meter, observed, end):
    first = bisect_left(meter, observed, key=lambda row: row[0])
    last = bisect_right(meter, end + 0.105, key=lambda row: row[0])
    previous = meter[first][1]
    for time, amount in meter[first + 1 : last]:
        if amount is None or amount > previous + 0.01:
            return None
        if amount == 0:
            return max(end, time) if abs(end - time) <= 0.105 else None
        previous = amount
    return None


def observed_squall_counter_boundaries(
    document, acquisitions, inventory, events, damage_types, trackers
):
    if (
        not events
        or not damage_types
        or not trackers
        or document["damage"]["validation"]["status"] != "passed"
    ):
        return []
    marks = defaultdict(set)
    removals = defaultdict(set)
    for time, added, target, slot, _, owner in events:
        if added:
            marks[owner, time].add((target, slot))
        else:
            removals[target, slot].add(time)
    boundaries = []
    for player in trackers.get("players", ()):
        owner = player["participantId"]
        starts = {
            a["firstObservedAt"]
            for a in acquisitions
            if a["participantId"] == owner and a["augmentId"] == STORMSURGE_UPGRADE
        }
        if len(starts) != 1 or owner not in inventory:
            continue
        acquired = next(iter(starts))
        for item in player["items"]:
            if item["itemId"] != STORMSURGE:
                continue
            for metric in item["metrics"]:
                if metric["kind"] != "damage-dealt" or metric["scope"] != "champions":
                    continue
                for lifetime in metric.get("history", ()):
                    if lifetime["start"] >= acquired:
                        continue
                    samples = lifetime["samples"]
                    left = bisect_left(samples, acquired, key=lambda sample: sample["time"])
                    if not 0 < left < len(samples):
                        continue
                    before, after = samples[left - 1 : left + 1]
                    time = after["time"]
                    history = inventory[owner]
                    held = bisect_left(history, acquired, key=lambda row: row[0])
                    if (
                        not held
                        or not history[held - 1][1]
                        or bisect_right(history, time, key=lambda row: row[0]) != held
                    ):
                        continue
                    primaries = {
                        target
                        for (caster, start), readings in marks.items()
                        if caster == owner and acquired <= start and 1.96 <= time - start <= 2.09
                        for target, slot in readings
                        if min((end for end in removals[target, slot] if end > start), default=None)
                        == time
                    }
                    if len(primaries) != 1:
                        continue
                    targets = primaries | {target for target, _ in marks[owner, time]}
                    hits = [
                        hit
                        for hit in document["damage"]["events"]
                        if hit["time"] == time
                        and hit["source"] == owner
                        and hit["target"] in targets
                        and hit["relation"] == "enemy"
                        and hit.get("effectHash") == 1782721020
                        and damage_types.get((round(time, 3), owner, hit["target"], hit["amount"]))
                        == 2
                    ]
                    delta = after["value"] - before["value"]
                    if (
                        delta > 0
                        and {hit["target"] for hit in hits} == targets
                        and len(hits) == len(targets)
                        and abs(sum(hit["amount"] for hit in hits) - delta) <= 0.003
                    ):
                        boundaries.append(
                            {
                                "participantId": owner,
                                "itemStart": lifetime["start"],
                                "firstSampleAt": time,
                                "baseline": before["value"],
                            }
                        )
    return boundaries


def observed_squall_spreads(document, acquisitions, inventory, events, damage_types=None):
    damage = document["damage"]
    if not events or damage.get("validation", {}).get("status") != "passed":
        return []
    roster = {row["id"]: row["team"] for row in document["summary"]["participants"]}
    duration = document["summary"]["durationSeconds"]
    marks = defaultdict(list)
    removals = defaultdict(list)
    for time, added, target, slot, _, owner in sorted(set(events)):
        if added and owner in roster and target in roster and roster[owner] != roster[target]:
            marks[owner].append((time, target, slot))
        elif not added:
            removals[target, slot].append(time)
    impacts = defaultdict(list)
    splash_candidates = defaultdict(list)
    for index, hit in enumerate(damage["events"]):
        if hit.get("relation") == "enemy" and hit["amount"] > 0:
            impacts[hit["source"], hit["target"]].append(hit["time"])
            if hit.get("effectHash") != 1782721020 or not damage_types:
                continue
            key = round(hit["time"], 3), hit["source"], hit["target"], hit["amount"]
            if damage_types.get(key) == 2:
                splash_candidates[hit["source"], hit["target"], hit["time"]].append(index)

    def damaged(owner, target, time):
        return any(abs(hit - time) <= 0.06 for hit in impacts[owner, target])

    spreads = set()
    delayed_hits = defaultdict(set)
    for acquisition in acquisitions:
        owner = acquisition["participantId"]
        if acquisition["augmentId"] != STORMSURGE_UPGRADE or owner not in inventory:
            continue
        acquired = acquisition["firstObservedAt"]
        expires = min(
            (
                row["firstObservedAt"]
                for row in acquisitions
                if row["participantId"] == owner
                and row["augmentId"] in PANDORA_IDS
                and row["firstObservedAt"] >= acquired
            ),
            default=duration,
        )
        history = inventory[owner]
        for time, target, target_slot in marks[owner]:
            if not acquired < time < expires or not damaged(owner, target, time):
                continue
            candidates = []
            for start, primary, slot in marks[owner]:
                if primary == target or start < acquired or abs(time - start - 2) > 0.09:
                    continue
                left = bisect_left(history, start, key=lambda row: row[0])
                right = bisect_right(history, time, key=lambda row: row[0])
                if not left or left != right or not history[left - 1][1]:
                    continue
                ends = [end for end in removals[primary, slot] if end > start]
                if ends and abs(ends[0] - time) <= 0.001 and damaged(owner, primary, time):
                    candidates.append(primary)
            if len(candidates) == 1:
                spread = time, owner, candidates[0], target
                spreads.add(spread)
                end = next((end for end in removals[target, target_slot] if end > time), None)
                if end is None or not 2.1 <= end - time <= 2.18 or end >= expires:
                    continue
                if any(time < stamp <= end for stamp, _ in history):
                    continue
                if any(
                    time < stamp < end and recipient == target and slot == target_slot
                    for stamp, recipient, slot in marks[owner]
                ):
                    continue
                followup = splash_candidates[owner, target, end]
                if len(followup) == 1:
                    delayed_hits[spread].add(followup[0])
    result = []
    for time, owner, primary, target in sorted(spreads):
        row = {"time": time, "participantId": owner, "primaryId": primary, "targetId": target}
        primary_hits = splash_candidates[owner, primary, time]
        secondary_hits = splash_candidates[owner, target, time]
        if len(primary_hits) == len(secondary_hits) == 1:
            row["damageEventIndex"] = secondary_hits[0]
            followups = delayed_hits[time, owner, primary, target]
            if len(followups) == 1:
                row["delayedDamageEventIndex"] = next(iter(followups))
        result.append(row)
    return result


def observed_heartsteel_procs(document, markers, ownership, combat=None):
    teams = {person["id"]: person["team"] for person in document["summary"]["participants"]}
    times_by_owner = {owner: [time for time, _ in history] for owner, history in ownership.items()}
    duration = document["summary"]["durationSeconds"]
    procs = []
    damage = document.get("damage", {})
    candidate_hits = defaultdict(list)
    if combat and ownership and damage.get("validation", {}).get("status") == "passed":
        for index, hit in enumerate(damage["events"]):
            if (
                hit["source"] in ownership
                and hit.get("effectHash") == 1782721020
                and hit.get("relation") == "enemy"
                and hit["amount"] > 0
            ):
                candidate_hits[hit["source"], hit["target"], hit["time"]].append(index)
    for time, owner, target in sorted(set(markers)):
        times = times_by_owner.get(owner)
        if not times or time < 0 or time > duration or teams[owner] == teams[target]:
            continue
        before = bisect_left(times, time)
        if before == 0 or before != bisect_right(times, time):
            continue
        if ownership[owner][before - 1][1]:
            proc = {"time": time, "participantId": owner, "targetId": target}
            procs.append(proc)
            if not combat:
                continue
            health = combat.get((owner, "maxHealth"), ())
            start = bisect_left(health, time, key=lambda row: row[0])
            if not start:
                continue
            observed_at, before_hp = health[start - 1]
            if before_hp is None or time - observed_at > 65:
                continue
            raw = 70 + 0.06 * before_hp
            end = bisect_right(health, time + 0.20, key=lambda row: row[0])
            readings = {value for _, value in health[start:end] if value != before_hp}
            if len(readings) == 1 and candidate_hits[owner, target, time]:
                value = next(iter(readings))
                if value is not None and abs(value - before_hp - round(raw * 0.1)) <= 0.02:
                    proc["healthGain"] = value - before_hp
            armor = _recent_combat_value(combat, target, "armor", time, 60)
            pen = _recent_combat_value(combat, owner, "lethality", time, 60)
            remaining = _recent_combat_value(combat, owner, "armorRemaining", time, 60)
            if None in (armor, pen, remaining) or armor < 0 or pen < 0 or not 0 <= remaining <= 1:
                continue
            expected = raw * 100 / (100 + max(0, armor * remaining - pen))
            matches = [
                index
                for index in candidate_hits[owner, target, time]
                if abs(damage["events"][index]["amount"] - expected) <= 0.02
            ]
            if len(matches) == 1:
                proc["damageEventIndex"] = matches[0]
    return procs


def observed_item_damage(document):
    from match_history.replay.packets.tracker_records_16_24 import BUILDS

    modern = document["source"].get("build") in BUILDS
    damage = document["damage"]
    if (not modern and document["source"].get("build") != "16.23.841.8428") or damage.get(
        "validation", {}
    ).get("status") != "passed":
        return {}
    inventory = {}
    changes = {}
    observed = {}
    champions = {player["id"]: player["champion"] for player in document["summary"]["participants"]}
    for index, hit in enumerate(damage["events"]):
        effect_hash = hit.get("effectHash")
        if modern and effect_hash not in {
            0xA79D365,
            0x7788A6B,
            0xD79D365,
            0x77949A5,
            0xE794905,
            0x2790DDB,
            0x43CD8B5,
            0x4D2320B,
            0x879D445,
            0x84BEB4,
            0x6F00B44,
            0x73F9097,
            0x515B07B,
        }:
            continue
        effect = ITEM_DAMAGE_EFFECTS.get(effect_hash)
        if (champions.get(hit["source"]), effect_hash) in HURRICANE_BOLTS:
            effect = (RUNAANS_HURRICANE, "Runaan's Hurricane")

        if not effect or hit.get("relation") != "enemy" or hit["amount"] <= 0:
            continue
        item_id, _ = effect
        if item_id not in inventory:
            inventory[item_id] = item_inventory_changes(document, item_id)
            changes[item_id] = {
                owner: [time for time, _ in history]
                for owner, history in inventory[item_id].items()
            }
        # Redirection keeps the original attacker as source. The holder takes the damage.
        owner = hit["target"] if item_id == KNIGHTS_VOW else hit["source"]
        time = hit["time"]
        times = changes[item_id].get(owner, ())
        before = bisect_left(times, time)
        if (
            before
            and before == bisect_right(times, time)
            and inventory[item_id][owner][before - 1][1]
        ):
            observed[index] = (item_id, effect[1], owner)
    return observed


def _knights_vow_links(document, snapshots):
    teams = {p["id"]: p["team"] for p in document["summary"]["participants"]}
    knights, lieges = set(), defaultdict(set)
    for time, added, target, _, effect, owner in snapshots:
        if added and effect == KNIGHTS_VOW_KNIGHT and target == owner:
            knights.add((owner, time))
        elif added and effect == KNIGHTS_VOW_LIEGE and target != owner:
            if owner in teams and teams[owner] == teams[target]:
                lieges[owner, time].add(target)
    links = defaultdict(list)
    for (owner, time), candidates in sorted(lieges.items()):
        if (owner, time) in knights and len(candidates) == 1:
            links[owner].append((time, next(iter(candidates))))
    return links


def knights_vow_protected_allies(document, snapshots):
    if not snapshots or document["damage"].get("validation", {}).get("status") != "passed":
        return {}
    links = _knights_vow_links(document, snapshots)
    timestamps = {owner: [time for time, _ in rows] for owner, rows in links.items()}
    damage = document["damage"]["events"]
    received = set()
    for hit in damage:
        if (
            hit.get("effectHash") != KNIGHTS_VOW_DAMAGE
            and hit.get("relation") == "enemy"
            and hit["amount"] > 0
        ):
            received.add((hit["source"], hit["target"], round(hit["time"], 3)))
    matched = {}
    for index, hit in enumerate(damage):
        owner, time = hit["target"], hit["time"]
        if hit.get("effectHash") != KNIGHTS_VOW_DAMAGE or owner not in links:
            continue
        after = bisect_left(timestamps[owner], time)
        if not 0 < after < len(links[owner]):
            continue
        start, target = links[owner][after - 1]
        end, next_target = links[owner][after]
        if (
            target == next_target
            and end - start <= 61
            and (hit["source"], target, round(time, 3)) in received
        ):
            matched[index] = target
    return matched


def replicated_damage_types(packets, owners):
    """Return unambiguous native damage types for champion-to-champion records."""
    readings = defaultdict(set)
    for time, payload in packets:
        try:
            packet = decode_damage(payload)
        except ValueError:
            continue
        source, target = owners.get(packet["field40"]), owners.get(packet["field24"])
        if source is None or target is None or packet["amount"] <= 0:
            continue
        kind = next(field["selector"] for field in packet["fields"] if field["offset"] == 20)
        readings[round(time, 3), source, target, packet["amount"]].add(kind)
    return {
        key: next(iter(kinds))
        for key, kinds in readings.items()
        if len(kinds) == 1 and kinds <= {2, 3, 6}
    }


def matched_knights_vow_impact(document, inventory, combat, snapshots, allies, damage_types=None):
    if (
        not inventory
        or not snapshots
        or document["damage"].get("validation", {}).get("status") != "passed"
    ):
        return []
    links = _knights_vow_links(document, snapshots)
    damage = document["damage"]["events"]
    received, dealt, frames = defaultdict(list), defaultdict(list), defaultdict(list)
    for hit in damage:
        if hit["amount"] > 0:
            received[hit["target"]].append(hit)
            dealt[hit["source"]].append(hit)
            if hit.get("relation") == "enemy" and hit.get("effectHash") != KNIGHTS_VOW_DAMAGE:
                frames[hit["source"], hit["target"], round(hit["time"], 3)].append(hit)
    receive_times = {target: [hit["time"] for hit in hits] for target, hits in received.items()}
    deal_times = {source: [hit["time"] for hit in hits] for source, hits in dealt.items()}

    def owned(owner, time):
        history = inventory.get(owner, ())
        left = bisect_left(history, time, key=lambda row: row[0])
        return (
            left
            and left == bisect_right(history, time, key=lambda row: row[0])
            and history[left - 1][1]
        )

    def recent(owner, field, time):
        rows = combat.get((owner, field), ())
        before = bisect_left(rows, time, key=lambda row: row[0]) - 1
        return rows[before][1] if before >= 0 and time - rows[before][0] <= 65 else None

    def health_change(owner, time):
        rows = combat.get((owner, "currentHealth"), ())
        after = bisect_left(rows, time - 0.001, key=lambda row: row[0])
        if not 0 < after < len(rows):
            return None
        start, old = rows[after - 1]
        end, new = rows[after]
        if None in (old, new) or min(old, new) <= 0 or time - start > 0.21 or end - time > 0.101:
            return None
        return start, end, new, new - old

    def events_between(index, times, owner, start, end):
        readings = times.get(owner, ())
        return index[owner][bisect_right(readings, start) : bisect_right(readings, end)]

    def confirmed_loss(owner, time, hit, typed):
        changed = health_change(owner, time)
        if changed is None:
            return False
        start, end, _, delta = changed
        window = events_between(received, receive_times, owner, start, end)
        if not typed and window != [hit]:
            return False
        return (
            hit in window
            and all(round(event["time"], 3) == round(time, 3) for event in window)
            and abs(delta + sum(event["amount"] for event in window)) <= 0.025
            and recent(owner, "shield", start) == 0
            and all(
                value == 0
                for stamp, value in combat.get((owner, "shield"), ())
                if start <= stamp <= end
            )
        )

    def multiplier(source, target, time, fields):
        resist, fraction, flat = (
            recent(owner, field, time)
            for owner, field in zip((target, source, source), fields, strict=True)
        )
        if None in (resist, fraction, flat) or not 0 <= fraction <= 1 or flat < 0:
            return None
        if resist < 0:
            return 2 - 100 / (100 - resist)
        return 100 / (100 + max(0, resist * fraction - flat))

    impact = []
    types = damage_types or {}
    resistance_fields = {
        3: ("armor", "armorRemaining", "lethality"),
        2: ("magicResistance", "magicResistanceRemaining", "flatMagicPen"),
    }
    for index, ally in allies.items():
        redirect = damage[index]
        owner, source, time = redirect["target"], redirect["source"], redirect["time"]
        originals = frames.get((source, ally, round(time, 3)), ())
        if len(originals) != 1 or not owned(owner, time):
            continue
        original = originals[0]
        kind = types.get((round(original["time"], 3), source, ally, original["amount"]))
        redirect_kind = types.get((round(time, 3), source, owner, redirect["amount"]))
        if kind is not None and redirect_kind is not None and kind != redirect_kind:
            continue
        typed = kind is not None and kind == redirect_kind
        if not (
            confirmed_loss(owner, time, redirect, typed)
            and confirmed_loss(ally, time, original, typed)
        ):
            continue
        avoided = original["amount"] * 0.14 / 0.86
        candidates = (kind,) if typed else (6, 3, 2)
        matches = 0
        for candidate in candidates:
            holder = protected = 1
            if candidate != 6:
                fields = resistance_fields[candidate]
                holder = multiplier(source, owner, time, fields)
                protected = multiplier(source, ally, time, fields)
                if not holder or not protected:
                    break
            matches += abs(redirect["amount"] / holder - avoided / protected) <= 0.02
        else:
            if matches == 1:
                impact.append(
                    {
                        "participantId": owner,
                        "allyId": ally,
                        "time": time,
                        "kind": "avoided",
                        "amount": avoided,
                    }
                )

    for owner, intervals in links.items():
        if owner not in inventory:
            continue
        for (start, ally), (end, next_ally) in zip(intervals, intervals[1:]):
            if ally != next_ally or end - start > 61:
                continue
            outgoing_times = deal_times.get(ally, ())
            begin = bisect_right(outgoing_times, start)
            stop = bisect_left(outgoing_times, end)
            for time, hits in groupby(dealt[ally][begin:stop], key=lambda hit: hit["time"]):
                expected = 0.12 * sum(
                    hit["amount"]
                    for hit in hits
                    if hit.get("relation") == "enemy"
                    and hit.get("effectHash") != KNIGHTS_VOW_DAMAGE
                )
                if expected < 1 or not owned(owner, time):
                    continue
                changed = health_change(owner, time)
                if changed is None:
                    continue
                left, right, health, delta = changed
                maximum = recent(owner, "maxHealth", time)
                if (
                    maximum is not None
                    and health < maximum - 0.025
                    and abs(delta - expected) <= 0.025
                    and not events_between(received, receive_times, owner, left, right)
                    and not events_between(dealt, deal_times, owner, left, right)
                    and all(
                        value == maximum
                        for at, value in combat.get((owner, "maxHealth"), ())
                        if left <= at <= right
                    )
                    and len(
                        {
                            round(stamp, 3)
                            for stamp in outgoing_times[
                                bisect_right(outgoing_times, left) : bisect_right(
                                    outgoing_times, right
                                )
                            ]
                        }
                    )
                    == 1
                ):
                    impact.append(
                        {
                            "participantId": owner,
                            "allyId": ally,
                            "time": max(time, right),
                            "kind": "healing",
                            "amount": delta,
                        }
                    )
    return impact


SERYLDA_GRUDGE = 6694
SERYLDA_SLOW = 0x09CBA2F7  # 6694Slow


def observed_serylda_slows(document, buffs, inventory):
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    impacts = defaultdict(set)
    for hit in document["damage"]["events"]:
        if hit.get("relation") == "enemy" and hit["amount"] > 0 and hit["source"] in inventory:
            impacts[hit["source"], hit["target"]].add(round(hit["time"] * REPLAY_TICKS_PER_SECOND))
    deaths = defaultdict(set)
    eliminations = document.get("eliminations", {})
    if eliminations.get("validation", {}).get("status") == "passed":
        for event in eliminations["events"]:
            deaths[event["victim"]].add(event["time"])
    active, result = {}, []
    transitions = sorted(
        {
            (time, target, slot, added, effect, source)
            for time, added, target, slot, effect, source in buffs
        }
    )
    for (time, target, slot), frame in groupby(transitions, key=lambda row: row[:3]):
        key = target, slot
        prior = active.pop(key, None)
        rows = list(frame)
        if len(rows) != 1:
            continue
        _, _, _, added, effect, source = rows[0]
        if effect != SERYLDA_SLOW:
            continue
        if added:
            if source in inventory:
                active[key] = time, source
            continue
        if prior is None:
            continue
        start, owner = prior
        history = inventory[owner]
        start_index = bisect_left(history, start, key=lambda row: row[0])
        end_index = bisect_right(history, time, key=lambda row: row[0])
        tick = round(start * REPLAY_TICKS_PER_SECOND)
        elapsed = round((time - start) * REPLAY_TICKS_PER_SECOND)
        ended_on_death = 0 < elapsed < 28 and any(
            abs(death - time) <= 2 / REPLAY_TICKS_PER_SECOND for death in deaths[target]
        )
        if (
            start_index
            and start_index == end_index
            and history[start_index - 1][1]
            and (28 <= elapsed <= 34 or ended_on_death)
            and impacts[owner, target].intersection((tick - 1, tick, tick + 1))
        ):
            result.append({"participantId": owner, "target": target, "start": start, "end": time})
    return result


SHADOWFLAME = 4645
SHADOWFLAME_PERIODIC_SPELLS = {
    "AurelionSol": {"AurelionSolE": (8, 8)},
    "Karthus": {"KarthusDefile": (7, 9)},
    "Malzahar": {"MalzaharE": (8, 8)},
    "Rumble": {"RumbleFlameThrower": (8, 8), "RumbleCarpetBomb": (8, 8)},
    "Teemo": {"TeemoE": (32, 32)},
}


def _recent_combat_value(combat, participant_id, field, time, max_age):
    readings = combat.get((participant_id, field), ())
    index = bisect_left(readings, time, key=lambda row: row[0]) - 1
    if index >= 0 and time - readings[index][0] <= max_age:
        return readings[index][1]
    return None


def shadowflame_periodic_bonus(events, indices, owner, target, combat):
    prior = None
    for index in indices:
        time, amount = events[index]["time"], events[index]["amount"]
        health = _recent_combat_value(combat, target, "currentHealth", time, 0.32)
        max_health = _recent_combat_value(combat, target, "maxHealth", time, 65)
        if not health or not max_health:
            prior = None
            continue
        fraction = health / max_health
        inputs = (
            max_health,
            _recent_combat_value(combat, target, "magicResistance", time, 65),
            _recent_combat_value(combat, owner, "flatMagicPen", time, 65),
            _recent_combat_value(combat, owner, "unscaledAbilityPower", time, 65),
        )
        if prior and 0.2 <= fraction <= 0.395 and inputs == prior[2] and None not in inputs:
            above_threshold, base, _ = prior
            if above_threshold and abs(amount - base * 1.2) <= 0.01:
                yield index, amount / 6
                continue
        prior = (0.405 <= fraction <= 0.53, amount, inputs)


def shadowflame_spell_damage(document, inventory, combat):
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    profiles = {
        player["id"]: SHADOWFLAME_PERIODIC_SPELLS[player["champion"]]
        for player in document["summary"]["participants"]
        if player["champion"] in SHADOWFLAME_PERIODIC_SPELLS and player["id"] in inventory
    }
    if not profiles:
        return []

    events = document["damage"]["events"]
    hits = defaultdict(lambda: defaultdict(list))
    for index, event in enumerate(events):
        owner = event["source"]
        effect = event.get("effectName")
        if (
            owner not in profiles
            or event.get("relation") != "enemy"
            or effect not in profiles[owner]
            or event["amount"] <= 0
        ):
            continue
        history = inventory[owner]
        time = event["time"]
        tenure = bisect_left(history, time, key=lambda row: row[0]) - 1
        if (
            tenure >= 0
            and history[tenure][1]
            and tenure + 1 == bisect_right(history, time, key=lambda row: row[0])
        ):
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            hits[owner, event["target"], effect, tenure][tick].append(index)

    result = []
    for (owner, target, effect, _), frames in hits.items():
        min_ticks, max_ticks = profiles[owner][effect]
        run = []
        previous = -100
        for tick, indices in sorted(frames.items()):
            contiguous = min_ticks <= tick - previous <= max_ticks
            if not contiguous or len(indices) != 1:
                result.extend(shadowflame_periodic_bonus(events, run, owner, target, combat))
                run = []
            if len(indices) == 1:
                run.append(indices[0])
            previous = tick
        result.extend(shadowflame_periodic_bonus(events, run, owner, target, combat))
    return [{"eventIndex": index, "bonusDamage": bonus} for index, bonus in sorted(result)]


def shadowflame_velkoz_passive_damage(document, inventory, combat):
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return []
    owners = {
        player["id"]
        for player in document["summary"]["participants"]
        if player["champion"] == "Velkoz" and player["id"] in inventory
    }
    if not owners:
        return []
    levels = defaultdict(list)
    for row in document.get("progression", {}).get("events", ()):
        if row["participantId"] in owners and "level" in row:
            levels[row["participantId"]].append((row["time"], row["level"]))
    for readings in levels.values():
        readings.sort()

    result = []
    for index, event in enumerate(document["damage"]["events"]):
        owner, target, time = event["source"], event["target"], event["time"]
        if (
            owner not in owners
            or event.get("relation") != "enemy"
            or event.get("effectName") != "VelkozPassive"
        ):
            continue
        history = inventory[owner]
        before = bisect_left(history, time, key=lambda row: row[0])
        if (
            not before
            or not history[before - 1][1]
            or before != bisect_right(history, time, key=lambda row: row[0])
        ):
            continue
        recorded_level = bisect_left(levels[owner], time, key=lambda row: row[0]) - 1
        maximum = _recent_combat_value(combat, target, "maxHealth", time, 65)
        health = _recent_combat_value(combat, target, "currentHealth", time, 0.32)
        ap = _recent_combat_value(combat, owner, "unscaledAbilityPower", time, 65)
        if (
            recorded_level < 0
            or not maximum
            or health is None
            or not 0 < health / maximum <= 0.395
            or ap is None
        ):
            continue
        level = min(levels[owner][recorded_level][1], 18)
        ap_bonus = _recent_combat_value(combat, owner, "abilityPowerMultiplierBonus", time, 65) or 0
        # Organic Deconstruction's level and AP scaling, with Vel'Koz's ARAM damage modifier.
        baseline = 0.95 * (35 + 10 * (level - 1) + 0.65 * ap * (1 + ap_bonus))
        if abs(event["amount"] - 1.2 * baseline) <= 0.025:
            result.append({"eventIndex": index, "bonusDamage": event["amount"] / 6})
    return result


def matched_bees_and_shadowflame_damage(events, trains, inventory, combat):
    claims = Counter()
    boosted = []
    for indices in trains:
        first, last = events[indices[0]], events[indices[-1]]
        amounts = [events[index]["amount"] for index in indices]
        if max(amounts) - min(amounts) <= 0.025:
            claims.update(indices)
            continue

        owner = first["source"]
        history = inventory.get(owner, ())
        before = bisect_left(history, first["time"], key=lambda row: row[0])
        after = bisect_right(history, last["time"], key=lambda row: row[0])
        if not before or before != after or not history[before - 1][1]:
            continue
        bonuses = dict(shadowflame_periodic_bonus(events, indices, owner, first["target"], combat))
        adjusted = [events[index]["amount"] - bonuses.get(index, 0) for index in indices]
        if bonuses and max(adjusted) - min(adjusted) <= 0.025:
            boosted.append((indices, bonuses))

    matched = {index for index, count in claims.items() if count == 1}
    boosted_claims = Counter(index for indices, _ in boosted for index in indices)
    shadowflame = []
    for indices, bonuses in boosted:
        if all(index not in claims and boosted_claims[index] == 1 for index in indices):
            matched.update(indices)
            shadowflame.extend(
                {"eventIndex": index, "bonusDamage": amount} for index, amount in bonuses.items()
            )
    return matched, shadowflame


def estimated_periodic_item_damage(document, buffs, inventory, shadowflame=None, combat=None):
    if not buffs or document["damage"].get("validation", {}).get("status") != "passed":
        return {}, []
    active, windows = {}, []
    burn_intervals = defaultdict(list)
    for (time, target, slot), batch in groupby(
        sorted(
            {
                (t, target, slot, added, effect, owner)
                for t, added, target, slot, effect, owner in buffs
            }
        ),
        key=lambda row: row[:3],
    ):
        prior = active.pop((target, slot), None)
        updates = list(batch)
        if prior and PERIODIC_ITEM_EFFECTS[prior[2]][1] == 0:
            previous_item = PERIODIC_ITEM_EFFECTS[prior[2]][0]
            burn_intervals[prior[1], target].append((previous_item, prior[0], time))
        if len(updates) != 1:
            continue
        _, _, _, added, effect, owner = updates[0]
        profile = PERIODIC_ITEM_EFFECTS.get(effect)
        if profile is None or profile[0] not in inventory:
            continue
        if added:
            active[target, slot] = (time, owner, effect, prior is not None)
        elif prior and effect == prior[2]:
            start, source, _, refreshed = prior
            if not refreshed and 3 * profile[2] / REPLAY_TICKS_PER_SECOND <= time - start <= 3.25:
                windows.append((profile, source, target, start, time))
    for (target, _), (start, owner, effect, _) in active.items():
        item, damage_hash, *_ = PERIODIC_ITEM_EFFECTS[effect]
        if damage_hash == 0:
            burn_intervals[owner, target].append((item, start, float("inf")))
    if not windows:
        return {}, []

    events = document["damage"]["events"]
    frames = defaultdict(list)
    hashes = {profile[1] for profile, *_ in windows}
    for index, hit in enumerate(events):
        effect = hit.get("effectHash")
        if hit.get("relation") == "enemy" and effect in hashes and hit["amount"] > 0:
            frames[hit["source"], hit["target"], effect].append((hit["time"], index))
    times = {pair: [time for time, _ in rows] for pair, rows in frames.items()}
    change_times = {
        (item, owner): [time for time, _ in history]
        for item, owners in inventory.items()
        for owner, history in owners.items()
    }
    claims = defaultdict(list)
    tail_claims = defaultdict(list)
    shadow_claims = defaultdict(list)
    for (item, damage_effect, stride, label), owner, target, start, end in windows:
        changes = change_times.get((item, owner), ())
        before = bisect_left(changes, start)
        if (
            not before
            or before != bisect_right(changes, end)
            or not inventory[item][owner][before - 1][1]
        ):
            continue
        if damage_effect == 0 and any(
            other_item != item and other_start <= end and start <= other_end
            for other_item, other_start, other_end in burn_intervals[owner, target]
        ):
            continue
        pair = owner, target, damage_effect
        timestamps = times.get(pair, ())
        first, last = bisect_right(timestamps, start), bisect_left(timestamps, end)
        ticks = defaultdict(list)
        for time, index in frames[pair][first:last]:
            ticks[round((time - start) * REPLAY_TICKS_PER_SECOND)].append(index)
        shadow_history = (shadowflame or {}).get(owner, ())
        shadow_start = bisect_left(shadow_history, start, key=lambda row: row[0])
        if (
            shadow_start
            and shadow_history[shadow_start - 1][1]
            and shadow_start == bisect_right(shadow_history, end, key=lambda row: row[0])
        ):
            ordered_ticks = []
            for tick in range(stride, round((end - start) * REPLAY_TICKS_PER_SECOND), stride):
                hits = ticks[tick]
                if len(hits) != 1:
                    break
                ordered_ticks.append(hits[0])
            for index, bonus in shadowflame_periodic_bonus(
                events, ordered_ticks, owner, target, combat
            ):
                shadow_claims[index].append(bonus)
        expected = [ticks[tick] for tick in (stride, 2 * stride, 3 * stride)]
        if any(len(hits) != 1 for hits in expected):
            continue
        indices = tuple(hits[0] for hits in expected)
        amounts = [events[index]["amount"] for index in indices]
        if max(amounts) - min(amounts) <= 0.01:
            for index in indices:
                claims[index].append((indices, item, label))
            for tick in range(4 * stride, round((end - start) * REPLAY_TICKS_PER_SECOND), stride):
                hits = ticks[tick]
                if len(hits) != 1:
                    break
                amount = events[hits[0]]["amount"]
                if max(abs(amount - established) for established in amounts) > 0.01:
                    break
                tail_claims[hits[0]].append((indices, item, label))
    result = {
        index: (matches[0][1], matches[0][2], events[index]["source"])
        for index, matches in claims.items()
        if len(matches) == 1 and all(len(claims[tick]) == 1 for tick in matches[0][0])
    }
    for index, matches in tail_claims.items():
        if index not in claims and len(matches) == 1:
            opening, item, label = matches[0]
            if all(tick in result for tick in opening):
                result[index] = (item, label, events[index]["source"])
    return result, [
        {"eventIndex": index, "bonusDamage": amounts[0]}
        for index, amounts in sorted(shadow_claims.items())
        if len(amounts) == 1
    ]


def matched_unending_pulses(document, inventory, combat):
    """Check that one damage pulse accounts for the wearer's observed health gain."""
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return [], {}
    events = document["damage"]["events"]
    incoming, candidates = defaultdict(list), defaultdict(list)
    for index, hit in enumerate(events):
        owner, target, time = hit["source"], hit["target"], hit["time"]
        if hit["amount"] <= 0:
            continue
        if target in inventory:
            incoming[target].append((time, hit["amount"], hit.get("relation") == "enemy"))
        if (
            owner in inventory
            and hit.get("relation") == "enemy"
            and hit.get("effectHash") == 1782721020
            and not hit.get("effectName")
        ):
            candidates[owner, time].append(index)
    for times in incoming.values():
        times.sort()

    def recent(owner, field, time):
        rows = combat.get((owner, field), ())
        i = bisect_left(rows, time, key=lambda row: row[0]) - 1
        return rows[i][1] if i >= 0 and time - rows[i][0] <= 65 else None

    claims = defaultdict(list)
    for (owner, time), hits in candidates.items():
        if len(hits) < 2:
            continue
        history = inventory[owner]
        before = bisect_left(history, time, key=lambda row: row[0])
        if (
            not before
            or before != bisect_right(history, time, key=lambda row: row[0])
            or not history[before - 1][1]
        ):
            continue
        readings = combat.get((owner, "currentHealth"), ())
        next_reading = bisect_left(readings, time - 0.001, key=lambda row: row[0])
        if not 0 < next_reading < len(readings):
            continue
        start, old = readings[next_reading - 1]
        end, new = readings[next_reading]
        maximum = recent(owner, "maxHealth", time)
        if None in (old, new, maximum) or not (0 < old < maximum and 0 < new < maximum - 0.025):
            continue
        if time - start > 0.21 or end - time > 0.10:
            continue
        damage = incoming[owner]
        left = bisect_right(damage, start, key=lambda hit: hit[0])
        right = bisect_right(damage, end, key=lambda hit: hit[0])
        received = damage[left:right]
        if any(not enemy or abs(stamp - time) > 0.001 for stamp, _, enemy in received):
            continue
        if received:
            if recent(owner, "shield", start) != 0 or any(
                start <= stamp <= end and value != 0
                for stamp, value in combat.get((owner, "shield"), ())
            ):
                continue
            if any(
                start <= stamp <= end and value != maximum
                for stamp, value in combat.get((owner, "maxHealth"), ())
            ):
                continue
        lost = sum(amount for _, amount, _ in received)
        gain = new - old + lost
        # Discard any frame that could cap the heal or kill the wearer in either event order.
        if gain <= 0 or old - lost <= 0 or old + gain >= maximum - 0.025:
            continue
        penetration = recent(owner, "flatMagicPen", time)
        remaining = recent(owner, "magicResistanceRemaining", time)
        if None in (penetration, remaining) or penetration < 0 or not 0 <= remaining <= 1:
            continue
        normalized = {}
        for index in hits:
            target = events[index]["target"]
            resistance = recent(target, "magicResistance", time)
            if resistance is not None and resistance >= 0 and recent(target, "shield", time) == 0:
                normalized[index] = events[index]["amount"] * (
                    1 + max(0, resistance * remaining - penetration) / 100
                )
        matches = set()
        for raw in normalized.values():
            group = tuple(index for index, value in normalized.items() if abs(raw - value) <= 0.02)
            if len(group) < 2 or len({events[i]["target"] for i in group}) != len(group):
                continue
            if abs(gain - 2.5 * sum(events[i]["amount"] for i in group)) <= 0.025:
                matches.add(group)
        if len(matches) == 1:
            claims[owner, start, end].append((time, gain, next(iter(matches))))
    healing, damage = [], {}
    for (owner, _, end), options in sorted(claims.items()):
        if len(options) != 1:
            continue
        time, amount, indices = options[0]
        healing.append(
            {
                "time": max(time, end),
                "participantId": owner,
                "amount": amount,
                "eventIndices": indices,
            }
        )
        for index in indices:
            damage[index] = (UNENDING_DESPAIR, "Unending Despair drain (matched)", owner)
    return healing, dict(sorted(damage.items()))


def matched_energized_damage(document, buffs, inventory, combat):
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return {}
    owners = {owner for history in inventory.values() for owner in history}
    procs = {
        (owner, round(time * REPLAY_TICKS_PER_SECOND))
        for time, added, owner, _, effect, _ in buffs
        if not added and effect == ENERGIZED_CHARGE and owner in owners
    }
    frames = defaultdict(list)
    events = document["damage"]["events"]
    for index, hit in enumerate(events):
        key = (hit["source"], round(hit["time"] * REPLAY_TICKS_PER_SECOND))
        if key in procs and hit.get("relation") == "enemy" and hit["amount"] > 0:
            frames[key].append(index)
    matched = {}
    for (owner, _), indices in frames.items():
        autos = [
            index for index in indices if AUTO_NAME.search(events[index].get("effectName") or "")
        ]
        if len(autos) != 1:
            continue
        auto = events[autos[0]]
        at = auto["time"]
        owned = set()
        for item, people in inventory.items():
            history = people.get(owner, ())
            before = bisect_left(history, at, key=lambda change: change[0])
            if (
                before
                and history[before - 1][1]
                and (before == len(history) or history[before][0] != at)
            ):
                owned.add(item)
        if not owned:
            continue
        flat = stable_attribute(combat, owner, "flatMagicPen", at)
        retained = stable_attribute(combat, owner, "magicResistanceRemaining", at)
        if flat is None or retained is None or flat < 0 or not 0 <= retained <= 1:
            continue
        targets = defaultdict(list)
        firecannon = []
        for index in indices:
            hit = events[index]
            if hit.get("effectHash") != 1782721020 or hit.get("effectName"):
                continue
            target = hit["target"]
            resistance = stable_attribute(combat, target, "magicResistance", at)
            if resistance is None or resistance < 0:
                continue
            raw = hit["amount"] * (1 + max(0, resistance * retained - flat) / 100)
            if STATIKK_SHIV in owned and abs(raw - STATIKK_ARAM_DAMAGE) <= 0.02:
                targets[target].append(index)
            if (
                RAPID_FIRECANNON in owned
                and target == auto["target"]
                and abs(raw - FIRECANNON_DAMAGE) <= 0.02
            ):
                firecannon.append(index)
        if len(firecannon) == 1:
            matched[firecannon[0]] = (RAPID_FIRECANNON, "Rapid Firecannon proc (estimated)", owner)
        unique = {target: hits[0] for target, hits in targets.items() if len(hits) == 1}
        if len(unique.keys() - {auto["target"]}) >= 2:
            for index in unique.values():
                matched[index] = (STATIKK_SHIV, "Statikk Shiv chain damage (estimated)", owner)
    return matched


def matched_sunfire_damage(document, buffs, inventory, combat):
    """Match consecutive multi-target burn pulses using bonus health and mitigation."""
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return {}
    active, windows = {}, defaultdict(list)
    for (time, target, slot), batch in groupby(
        sorted(
            {
                (t, target, slot, added, effect, source)
                for t, added, target, slot, effect, source in buffs
            }
        ),
        key=lambda row: row[:3],
    ):
        if target not in inventory:
            continue
        prior = active.pop((target, slot), None)
        rows = list(batch)
        if len(rows) != 1:
            continue
        _, _, _, added, effect, source = rows[0]
        if effect != SUNFIRE_AURA:
            continue
        if added and source == target:
            active[target, slot] = time
        elif not added and prior is not None:
            history = inventory[target]
            before = bisect_left(history, prior, key=lambda row: row[0])
            if (
                before
                and before == bisect_right(history, time, key=lambda row: row[0])
                and history[before - 1][1]
            ):
                windows[target].append((prior, time))
    if not windows:
        return {}
    stats = {
        p["id"]: CHAMPIONS[p["champion"]]["stats"]
        for p in document["summary"]["participants"]
        if p["champion"] in CHAMPIONS
    }
    levels = defaultdict(list)
    for event in document.get("progression", {}).get("events", ()):
        if "level" in event and event["participantId"] in windows:
            levels[event["participantId"]].append((event["time"], event["level"]))
    for rows in levels.values():
        rows.sort()

    def recent(owner, field, time):
        rows = combat.get((owner, field), ())
        last = bisect_left(rows, time, key=lambda row: row[0]) - 1
        return rows[last][1] if last >= 0 and time - rows[last][0] <= 65 else None

    pulses = defaultdict(lambda: defaultdict(list))
    for index, hit in enumerate(document["damage"]["events"]):
        owner, target, time = hit["source"], hit["target"], hit["time"]
        if (
            owner not in stats
            or owner not in levels
            or hit.get("effectHash") != 1782721020
            or hit.get("effectName")
            or hit.get("relation") != "enemy"
            or hit["amount"] <= 0
        ):
            continue
        intervals = [interval for interval in windows[owner] if interval[0] <= time < interval[1]]
        if len(intervals) != 1:
            continue
        progression = levels[owner]
        level_at = bisect_left(progression, time, key=lambda row: row[0]) - 1
        if level_at < 0 or recent(target, "shield", time) != 0:
            continue
        health = recent(owner, "maxHealth", time)
        resistance = recent(target, "magicResistance", time)
        flat = recent(owner, "flatMagicPen", time)
        retained = recent(owner, "magicResistanceRemaining", time)
        if (
            None in (health, resistance, flat, retained)
            or resistance < 0
            or flat < 0
            or not 0 <= retained <= 1
        ):
            continue
        level = progression[level_at][1]
        base_health = stats[owner]["hp"] + stats[owner]["hpperlevel"] * (level - 1) * (
            0.65 + 0.035 * level
        )
        expected = (
            (20 + 0.015 * max(0, health - base_health))
            * 100
            / (100 + max(0, resistance * retained - flat))
        )
        if abs(hit["amount"] - expected) <= 0.025:
            key = owner, intervals[0], round(time * REPLAY_TICKS_PER_SECOND)
            pulses[key][target].append(index)

    result = {}
    for (owner, interval, tick), targets in pulses.items():
        following = pulses.get((owner, interval, tick + 32), {})
        recurring = [
            target
            for target in targets.keys() & following.keys()
            if len(targets[target]) == len(following[target]) == 1
        ]
        if len(recurring) >= 2:
            for target in recurring:
                for index in (*targets[target], *following[target]):
                    result[index] = (SUNFIRE_AEGIS, "Sunfire Aegis burn (matched)", owner)
    return dict(sorted(result.items()))


def matched_spellblade_damage(document, item_id, inventory, buffs, combat):
    damage = document["damage"]
    if not inventory or not buffs or damage.get("validation", {}).get("status") != "passed":
        return {}
    marker, ad_ratio, ap_ratio, item_name = SPELLBLADE_ITEMS[item_id]
    resist_field, retained_field, penetration_field = (
        ("magicResistance", "magicResistanceRemaining", "flatMagicPen")
        if ap_ratio
        else ("armor", "armorRemaining", "lethality")
    )
    frames = defaultdict(list)
    for index, hit in enumerate(damage["events"]):
        if hit["source"] in inventory and hit.get("relation") == "enemy" and hit["amount"] > 0:
            frames[hit["source"], round(hit["time"] * 30)].append((index, hit))

    attributed = {}
    active = {}
    for time, added, owner, slot, effect, source in sorted(set(buffs)):
        if owner not in inventory:
            continue
        charging = active.pop((owner, slot), None)
        if effect != marker:
            continue
        if added:
            if source == owner:
                active[owner, slot] = time
            continue
        if charging is None or not 0 < time - charging <= 10:
            continue
        history = inventory[owner]
        before = bisect_left(history, charging, key=lambda row: row[0])
        after = bisect_right(history, time, key=lambda row: row[0])
        if not before or before != after or not history[before - 1][1]:
            continue
        hits = frames[owner, round(time * 30)]
        autos = [hit for _, hit in hits if AUTO_NAME.search(hit.get("effectName") or "")]
        if len(autos) != 1:
            continue
        target = autos[0]["target"]
        impact = autos[0]["time"]
        ad, resistance, retained, flat, shield = (
            stable_attribute(combat, identity, field, impact)
            for identity, field in (
                (owner, "baseAttackDamage"),
                (target, resist_field),
                (owner, retained_field),
                (owner, penetration_field),
                (target, "shield"),
            )
        )
        if None in (ad, resistance, retained, flat, shield) or shield != 0:
            continue
        if ad <= 0 or resistance < 0 or flat < 0 or not 0 <= retained <= 1:
            continue
        raw = ad_ratio * ad
        if ap_ratio:
            ap = stable_attribute(combat, owner, "unscaledAbilityPower", impact)
            bonus = stable_attribute(combat, owner, "abilityPowerMultiplierBonus", impact)
            if ap is None or bonus is None or ap < 0 or bonus < 0:
                continue
            raw += ap_ratio * ap * (1 + bonus)
        expected = raw * 100 / (100 + max(0, resistance * retained - flat))
        candidates = [
            index
            for index, hit in hits
            if hit["target"] == target
            and hit.get("effectHash") == 1782721020
            and not hit.get("effectName")
            and abs(hit["amount"] - expected) <= 0.06
        ]
        if len(candidates) == 1:
            attributed[candidates[0]] = (item_id, f"{item_name} Spellblade (matched)", owner)
    return attributed


def matched_blade_damage(document, inventory, combat):
    """Isolate a current-health proc attached to a named ordinary attack."""
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return {}
    frames = defaultdict(list)
    for index, hit in enumerate(document["damage"]["events"]):
        if hit["source"] in inventory and hit.get("relation") == "enemy" and hit["amount"] > 0:
            frames[hit["source"], hit["target"], hit["time"]].append((index, hit))

    def stable(owner, field, time):
        return stable_attribute(combat, owner, field, time)

    attributed = {}
    for (owner, target, time), hits in frames.items():
        candidates = [
            (index, hit["amount"])
            for index, hit in hits
            if hit.get("effectHash") == 1782721020
            and not hit.get("effectName")
            and hit["amount"] > 1
        ]
        if (
            not candidates
            or sum(
                hit.get("instanceKind") == "attack"
                and bool(AUTO_NAME.search(hit.get("effectName") or ""))
                and "crit" not in hit["effectName"].lower()
                for _, hit in hits
            )
            != 1
        ):
            continue
        history = inventory[owner]
        before = bisect_left(history, time, key=lambda row: row[0])
        if not before or before != bisect_right(history, time, key=lambda row: row[0]):
            continue
        if not history[before - 1][1] or stable(target, "shield", time) != 0:
            continue
        readings = combat.get((target, "currentHealth"), ())
        last = bisect_left(readings, time, key=lambda row: row[0]) - 1
        if last < 0:
            continue
        stamp, health = readings[last]
        if not health or time - stamp > 0.201:
            continue
        armor = stable(target, "armor", time)
        retained = stable(owner, "armorRemaining", time)
        lethality = stable(owner, "lethality", time)
        if None in (armor, retained, lethality):
            continue
        scale = (
            100 / (100 + max(0, armor * retained - lethality))
            if armor >= 0
            else 2 - 100 / (100 - armor)
        )
        # Installed 3153 melee and ranged coefficients; use the unique observed fit.
        matches = [
            index
            for index, amount in candidates
            if any(
                abs(amount - health * coefficient * scale) <= 0.015 for coefficient in (0.09, 0.06)
            )
        ]
        if len(matches) == 1:
            attributed[matches[0]] = (
                BLADE_OF_THE_RUINED_KING,
                "Blade of the Ruined King on-hit (matched)",
                owner,
            )
    return attributed


def matched_titanic_cleave(document, inventory, combat):
    """Isolate cleave by matching the ordinary attack and each separate item component."""
    if not inventory or document["damage"].get("validation", {}).get("status") != "passed":
        return {}
    frames = defaultdict(list)
    for index, hit in enumerate(document["damage"]["events"]):
        if hit["source"] in inventory and hit.get("relation") == "enemy" and hit["amount"] > 0:
            frames[hit["source"], hit["time"]].append((index, hit))

    def observed(owner, field, time, *, allow_recent):
        rows = combat.get((owner, field), ())
        before = bisect_left(rows, time, key=lambda row: row[0]) - 1
        after = bisect_right(rows, time, key=lambda row: row[0])
        if before < 0:
            return None
        stamp, value = rows[before]
        if any(other != value for _, other in rows[before + 1 : after]):
            return None
        if after < len(rows) and rows[after][0] - stamp <= 65 and rows[after][1] == value:
            return value
        return value if allow_recent and time - stamp <= 30 else None

    result = {}
    for (owner, time), hits in frames.items():
        if len(hits) not in (3, 5):
            continue
        passive_only = len(hits) == 3
        history = inventory[owner]
        before = bisect_left(history, time, key=lambda row: row[0])
        if not before or before != bisect_right(history, time, key=lambda row: row[0]):
            continue
        if not history[before - 1][1]:
            continue
        attacks = [
            (index, hit)
            for index, hit in hits
            if hit.get("instanceKind") == "attack"
            and AUTO_NAME.search(hit.get("effectName") or "")
            and "crit" not in hit["effectName"].lower()
        ]
        if len(attacks) != 1:
            continue
        auto_index, auto = attacks[0]
        main = auto["target"]
        targets = {hit["target"] for _, hit in hits}
        if len(targets) != 2:
            continue
        splash = (targets - {main}).pop()
        base, bonus, multiplier, health, retained, pen = (
            observed(owner, field, time, allow_recent=passive_only)
            for field in (
                "baseAttackDamage",
                "bonusAttackDamage",
                "attackDamageMultiplierBonus",
                "maxHealth",
                "armorRemaining",
                "lethality",
            )
        )
        if None in (base, bonus, multiplier, health, retained, pen):
            continue
        scales = {}
        for target in targets:
            armor = observed(target, "armor", time, allow_recent=passive_only)
            if (
                armor is not None
                and observed(target, "shield", time, allow_recent=passive_only) == 0
            ):
                scales[target] = (
                    100 / (100 + max(0, armor * retained - pen))
                    if armor >= 0
                    else 2 - 100 / (100 - armor)
                )
        if (
            len(scales) != 2
            or abs(auto["amount"] - (base + bonus) * (1 + multiplier) * scales[main]) > 0.025
        ):
            continue
        # Installed 3748 coefficients, with distinct replay hashes for each component.
        expected = {
            (main, 1782721020): 0.01,
            (splash, 1782721020): 0.03,
        }
        if not passive_only:
            expected.update({(main, 0): 0.04, (splash, 0): 0.09})
        components = {
            (hit["target"], hit.get("effectHash")): (index, hit)
            for index, hit in hits
            if index != auto_index and not hit.get("effectName")
        }
        if components.keys() != expected.keys() or any(
            abs(hit["amount"] - health * expected[key] * scales[key[0]]) > 0.025
            for key, (_, hit) in components.items()
        ):
            continue
        for index, _ in components.values():
            result[index] = (TITANIC_HYDRA, "Titanic Hydra cleave (matched)", owner)
    return result


def observed_sorcery_elixir_damage(document, buffs):
    return {
        index: (SORCERY_ELIXIR, "Elixir of Sorcery", owner)
        for index, owner in _elixir_hits(document, buffs, SORCERY_ELIXIR_EFFECT).items()
    }


def _elixir_hits(document, buffs, effect_hash, *, require_self=False):
    damage = document["damage"]
    if not buffs or damage.get("validation", {}).get("status") != "passed":
        return {}
    hits = defaultdict(list)
    for index, event in enumerate(damage["events"]):
        if (
            event.get("effectHash") == effect_hash
            and event.get("relation") == "enemy"
            and event["amount"] > 0
        ):
            hits[event["source"]].append((event["time"], index))
    updates = defaultdict(list)
    for time, added, target, slot, effect, source in buffs:
        if target in hits:
            updates[target].append(
                (
                    time,
                    slot,
                    added and effect == effect_hash and (not require_self or source == target),
                )
            )
    observed = {}
    for owner, events in hits.items():
        changes = groupby(sorted(updates[owner]), key=lambda row: row[0])
        pending = next(changes, None)
        active = set()
        for time, index in sorted(events):
            while pending is not None and pending[0] <= time:
                by_slot = defaultdict(set)
                for _, slot, enabled in pending[1]:
                    by_slot[slot].add(enabled)
                for slot, readings in by_slot.items():
                    if readings == {True}:
                        active.add(slot)
                    else:
                        active.discard(slot)
                pending = next(changes, None)
            if active:
                observed[index] = owner
    return observed


def matched_wrath_circle_damage(document, buffs, combat, acquisitions):
    """Identify uniquely paired Circle of Death damage triggered through Wrath."""
    tagged = _elixir_hits(document, buffs, WRATH_ELIXIR_EFFECT, require_self=True)
    if not tagged:
        return {}
    owners = set(tagged.values())
    ownership = defaultdict(set)
    for entry in acquisitions:
        owner, augment = entry["participantId"], entry["augmentId"]
        if owner in owners and (augment == CIRCLE_OF_DEATH or augment in PANDORA_IDS):
            ownership[owner].add((entry["firstObservedAt"], augment))
    events = document["damage"]["events"]
    frames = defaultdict(list)
    for event in events:
        if event["source"] in owners and event.get("relation") == "enemy" and event["amount"] > 0:
            frames[event["source"], event["time"]].append(event)

    def recent(owner, field, time):
        readings = combat.get((owner, field), ())
        stop = bisect_right(readings, time, key=lambda row: row[0])
        if stop and time - readings[stop - 1][0] <= 65:
            return readings[stop - 1][1]
        return None

    matched = {}
    for index, owner in tagged.items():
        hit = events[index]
        time, target = hit["time"], hit["target"]
        held = [
            stamp
            for stamp, augment in ownership[owner]
            if augment == CIRCLE_OF_DEATH and stamp <= time
        ]
        if len(held) != 1 or any(
            held[0] <= stamp <= time and augment in PANDORA_IDS
            for stamp, augment in ownership[owner]
        ):
            continue
        frame = frames[owner, time]
        if sum(event.get("effectHash") == WRATH_ELIXIR_EFFECT for event in frame) != 1:
            continue
        armor = recent(target, "magicResistance", time)
        flat = recent(owner, "flatMagicPen", time)
        remaining = recent(owner, "magicResistanceRemaining", time)
        if None in (armor, flat, remaining) or armor < 0 or flat < 0 or not 0 <= remaining <= 1:
            continue
        normalized = hit["amount"] * (1 + max(0, armor * remaining - flat) / 100)
        # Exact-build observation: 12% Wrath coefficient times the 0.70 conversion.
        candidates = [
            event
            for event in frame
            if event["target"] == target
            and event.get("effectHash") == 1782721020
            and abs(normalized - event["amount"] * 0.084) <= 0.01
        ]
        if len(candidates) == 1:
            matched[index] = (WRATH_ELIXIR, "Circle of Death via Elixir of Wrath", owner)
    return matched


def observed_heartsteel_health(document, observations, ownership):
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    acquired = {}
    for row in provenance.get("augmentAcquisitions", ()):
        if row["augmentId"] == STEEL_YOUR_HEART:
            acquired.setdefault(row["participantId"], set()).add(row["firstObservedAt"])
    duration = document["summary"]["durationSeconds"]
    health = []
    for owner, observation in observations.items():
        starts = acquired.get(owner, ())
        if owner not in ownership or len(starts) != 1:
            continue
        first_seen = next(iter(starts))
        if observation["policy"] == "absolute-snapshot":
            by_time = defaultdict(set)
            for time, value in observation["history"]:
                by_time[time].add(value)
            readings = [
                (time, min(values)) for time, values in sorted(by_time.items()) if len(values) == 1
            ]
        else:
            readings = observation["history"]
        history = [
            {"time": time, "health": value}
            for time, value in readings
            if first_seen <= time <= duration and value != 0xFFFFFFFF
        ]
        if history:
            health.append({"participantId": owner, "observations": history})
    return health


@lru_cache(maxsize=1)
def _destiny_item_catalog():
    path = (APP_ROOT / "assets") / "items-16.15.json"
    return json.loads(path.read_bytes())["data"]


def _destiny_components(item_id, catalog):
    components = set()
    pending = list(catalog.get(str(item_id), {}).get("from", ()))
    while pending:
        part = pending.pop()
        if part in components:
            continue
        components.add(part)
        pending.extend(catalog.get(part, {}).get("from", ()))
    return {int(part) for part in components}


def _destiny_stat_witness(stat, rate, owner, samples, combat):
    readings = combat.get((owner, stat), ())
    changes = [
        time
        for (_, before), (time, after) in zip(readings, readings[1:])
        if before is not None
        and after is not None
        and abs(after - before - rate) <= max(0.0001, rate * 0.001)
    ]
    return (
        sum(any(abs(time - sample["time"]) <= 0.18 for time in changes) for sample in samples) >= 2
    )


def weapon_destiny_stats(document, combat, native_wooglet=()):
    summary = document["summary"]
    if summary.get("mapId") != 12:
        return []
    trackers = document.get("analysis", {}).get("augmentTrackers", {}) or {}
    acquisitions = trackers.get("provenance", {}).get("augmentAcquisitions", ())
    events = (summary.get("details") or {}).get("events", ())
    champions = {player["id"]: player["champion"] for player in summary.get("participants", ())}
    catalog = _destiny_item_catalog()
    result = []
    for player in trackers.get("players", ()):
        owner = player["participantId"]
        starts = [
            row["firstObservedAt"]
            for row in acquisitions
            if row["participantId"] == owner and row["augmentId"] == WEAPON_OF_DESTINY
        ]
        if len(starts) != 1:
            continue
        upgrades = [
            sample
            for augment in player.get("augments", ())
            if augment["augmentId"] == WEAPON_OF_DESTINY
            for metric in augment.get("metrics", ())
            if metric["label"] == "Upgrades" and metric.get("variableIndex") == 0
            for history in metric.get("history", ())
            for sample in history["samples"]
            if starts[0] <= sample["time"] <= summary["durationSeconds"]
            and float(sample["value"]).is_integer()
            and sample["value"] > 0
        ]
        if len(upgrades) < 2:
            continue
        purchases = [
            (event["time"], event["itemId"])
            for event in events
            if event["participantId"] == owner and event["type"] == "ITEM_PURCHASED"
        ]
        first_upgrade = min(row["time"] for row in upgrades)
        last_upgrade = max(row["time"] for row in upgrades)
        wooglet = sorted(
            {
                time
                for identity, time in native_wooglet
                if identity == owner and time <= last_upgrade
            }
        )
        prior_upgrades = 0
        if wooglet:
            item_id = WOOGLET_WITCHCAP
            start = max(starts[0], wooglet[0])
            prior_upgrades = int(
                max((row["value"] for row in upgrades if row["time"] < start), default=0)
            )
        else:
            candidates = sorted(
                (time, item)
                for time, item in purchases
                if time <= first_upgrade and item in DESTINY_STATS
            )
            if not candidates:
                continue
            purchase, item_id = candidates[0]
            start = max(starts[0], purchase)
            harmless = {1001, 2003, 2055, 3070} | _destiny_components(item_id, catalog)
            if any(
                other != item_id and other not in harmless
                for time, other in purchases
                if time <= start
            ):
                continue
            if item_inventory_changes(document, item_id).get(owner) != [(purchase, True)]:
                continue
        if item_id == HEARTSTEEL and champions.get(owner) == "Pyke":
            continue
        cutoff = min(
            (
                row["firstObservedAt"]
                for row in acquisitions
                if row["participantId"] == owner
                and row["augmentId"] in PANDORA_IDS
                and row["firstObservedAt"] > start
            ),
            default=math.inf,
        )
        samples = sorted(
            (row for row in upgrades if start <= row["time"] < cutoff), key=lambda row: row["time"]
        )
        stats = [
            {
                "stat": stat,
                "perUpgrade": rate,
                "corroborated": _destiny_stat_witness(stat, rate, owner, samples, combat),
            }
            for stat, rate in DESTINY_STATS[item_id].items()
        ]
        if any(stat["corroborated"] for stat in stats):
            result.append(
                {
                    "participantId": owner,
                    "itemId": item_id,
                    **({"validBefore": cutoff} if math.isfinite(cutoff) else {}),
                    "observations": [
                        {"time": row["time"], "upgrades": int(row["value"]) - prior_upgrades}
                        for row in samples
                        if row["value"] > prior_upgrades
                    ],
                    "stats": stats,
                }
            )
    return result


def linked_frozen_heart_hits(document, buffs, ownership):
    damage = document["damage"]
    if not ownership or damage.get("validation", {}).get("status") != "passed":
        return []
    teams = {person["id"]: person["team"] for person in document["summary"]["participants"]}
    changes = {owner: [time for time, _ in history] for owner, history in ownership.items()}
    active = {}
    intervals = defaultdict(list)
    for time, simultaneous in groupby(sorted(buffs), key=lambda event: event[0]):
        slots = defaultdict(set)
        for _, added, target, slot, effect, source in simultaneous:
            slots[target, slot].add((added, effect, source))
        for (target, slot), events in slots.items():
            key = target, slot
            additions = {(effect, source) for added, effect, source in events if added}
            removed = any(not added and effect == FROZEN_HEART_AURA for added, effect, _ in events)
            if len(additions) > 1:
                active.pop(key, None)
                continue
            previous = active.get(key)
            if previous and additions == {(FROZEN_HEART_AURA, previous[0])}:
                continue
            if previous and (removed or additions):
                owner, start = active.pop(key)
                if removed and start < time:
                    intervals[target].append((start, time, owner))
            if not additions:
                continue
            effect, source = next(iter(additions))
            if (
                effect != FROZEN_HEART_AURA
                or source not in changes
                or teams[source] == teams[target]
            ):
                continue
            times = changes[source]
            before = bisect_left(times, time)
            if before and before == bisect_right(times, time) and ownership[source][before - 1][1]:
                active[key] = source, time
    hits = []
    for index, hit in enumerate(damage["events"]):
        if (
            hit.get("relation") != "enemy"
            or hit.get("instanceKind") != "attack"
            or hit["amount"] <= 0
            or not AUTO_NAME.search(hit.get("effectName") or "")
        ):
            continue
        time = hit["time"]
        owners = defaultdict(list)
        for start, end, owner in intervals[hit["source"]]:
            if start < time < end and (
                bisect_right(changes[owner], start) == bisect_right(changes[owner], time)
            ):
                owners[owner].append(start)
        if len(owners) == 1:
            owner, starts = owners.popitem()
            hits.append({"eventIndex": index, "itemOwnerId": owner, "auraStart": min(starts)})
    return hits


def model_frozen_heart_windup(document, hits, attack_starts, combat):
    champions = {p["id"]: p["champion"] for p in document["summary"]["participants"]}
    starts = {row["eventIndex"]: row for row in attack_starts}
    source_hits = document["damage"]["events"]
    for hit in hits:
        index = hit["eventIndex"]
        source = source_hits[index]["source"]
        champion = champions[source]
        melee_profile = WINDUP_PROFILES.get(champion)
        profile = melee_profile or RANGED_WINDUP_PROFILES.get(champion)
        attack = starts.get(index)
        aura = hit["auraStart"]
        if profile is None or attack is None or aura >= attack["start"]:
            continue
        attack_start = attack["start"]
        windup_end = source_hits[index]["time"] if melee_profile else attack.get("estimatedRelease")
        if windup_end is None:
            continue
        readings = combat.get((source, "attackSpeed"), ())
        times = [time for time, _ in readings]
        before = bisect_left(times, aura) - 1
        first_attack_speed = bisect_right(times, attack_start) - 1
        end = bisect_left(times, windup_end) if melee_profile else bisect_right(times, windup_end)
        if before < 0 or first_attack_speed <= before or aura - times[before] > 8:
            continue
        if times[before + 1] > min(aura + 0.1, attack_start):
            continue
        original = readings[before][1]
        speeds = {value for _, value in readings[before + 1 : end]}
        if original is None or len(speeds) != 1:
            continue
        slowed = speeds.pop()
        if slowed is None or abs(slowed / original - 0.8) > 0.011:
            continue
        modeled = windup_ticks(profile, slowed)
        observed = round((windup_end - attack_start) * REPLAY_TICKS_PER_SECOND)
        delay = modeled - windup_ticks(profile, original)
        if modeled == observed and delay > 0:
            hit["estimatedWindupTicksAdded"] = delay
