"""Sampled stat-conversion bonuses, separate from recorded augment counters."""

import hashlib
import json
import math
from bisect import bisect_left
from pathlib import Path

from match_history.replay.packets.tracker_records_16_24 import BUILDS as CURRENT_BUILDS
from match_history.replay.replay_attributes import stable_attribute
from match_history.runtime_paths import APP_ROOT

METADATA_PATH = APP_ROOT / "assets/augment-tracker-metadata-16.23.json"
METADATA = json.loads(METADATA_PATH.read_text(encoding="utf8"))
CHAMPIONS_PATH = METADATA_PATH.with_name("champions.json")
CHAMPIONS = json.loads(CHAMPIONS_PATH.read_bytes())["data"]
REVISION = hashlib.sha256(
    Path(__file__).read_bytes() + METADATA_PATH.read_bytes() + CHAMPIONS_PATH.read_bytes()
).hexdigest()[:20]

MIND_TO_MATTER = 1056
BIG_BRAIN = 1180
GOLIATH = 1041
WARLOCK_JUICEBOX = 2132
WITCHFUL_THINKING = 1097
BIG_BRAIN_CAPACITY = {
    "inputStat": "abilityPower",
    "outputStat": "shieldCapacity",
    "coefficient": 3,
    "calculation": "TotalShield",
    "label": "Modeled peak shield capacity",
}
# Recorded max health already includes Goliath's 35% multiplier.
GOLIATH_HEALTH = {
    "inputStat": "healthMax",
    "outputStat": "healthMax",
    "coefficient": 35 / 135,
    "calculation": "GoliathMaxHealth",
    "label": "Estimated peak max health granted",
}
# Kiwi ManaToHealthCalc uses AbilityResourceByCoefficientCalculationPart (0.5).
MANA_TO_HEALTH = {
    "inputStat": "powerMax",
    "outputStat": "healthMax",
    "coefficient": 0.5,
    "calculation": "ManaToHealthCalc",
    "label": "Peak Observed Max Health from Mana",
}
# Kiwi/Cherry Calc_Vamp returns a fraction. Store the result in percentage points.
JUICEBOX_BASE_OMNIVAMP = 10
JUICEBOX_OMNIVAMP = {
    "inputStat": "abilityPower",
    "outputStat": "omnivamp",
    "coefficient": 0.035,
    "unit": "percent",
    "calculation": "Calc_Vamp",
    "label": "Peak omnivamp from AP",
}
PANDORA_IDS = {317, 12317}


def observed_goliath_channels(acquisitions, combat, duration):
    channels = (
        ("AD", "attackDamageMultiplierBonus"),
        ("AP", "abilityPowerMultiplierBonus"),
    )
    grants = []
    for row in acquisitions:
        if row["augmentId"] != GOLIATH:
            continue
        owner, at = row["participantId"], row["firstObservedAt"]
        candidates = []
        for stat, multiplier in channels:
            readings = combat.get((owner, multiplier), ())
            index = bisect_left(readings, at - 0.035, key=lambda reading: reading[0])
            if not 0 < index < len(readings):
                continue
            before_at, before = readings[index - 1]
            time, after = readings[index]
            if not (
                before is not None
                and after is not None
                and at - 65 <= before_at
                and time <= min(duration, at + 0.15)
                and abs(after - before - 0.15) < 0.0001
            ):
                continue
            candidates.append((owner, at, stat, time))
        if len(candidates) == 1:
            grants.extend(candidates)
    return grants


def observed_goliath_adaptive(channels, combat):
    grants = []
    for owner, acquired, stat, time in channels:
        inputs = (
            ("baseAttackDamage", "bonusAttackDamage") if stat == "AD" else ("unscaledAbilityPower",)
        )
        values = [stable_attribute(combat, owner, field, time) for field in inputs]
        if None in values or not all(math.isfinite(value) for value in values):
            continue
        amount = sum(values) * 0.15
        if amount > 0:
            grants.append(
                {
                    "participantId": owner,
                    "time": max(acquired, time),
                    "stat": stat,
                    "amount": amount,
                }
            )
    return grants


def analyze_stat_bonuses(document, stats):
    """Calculate only reviewed formulas after a verified root buff was observed.

    The maximum is over recorded snapshots, not a claim of a continuous peak.
    No armor/MR bonus is inferred from total defenses.
    """
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    acquisitions = provenance.get("augmentAcquisitions", [])
    supported = document.get("source", {}).get("build") in CURRENT_BUILDS | set(METADATA["builds"])
    summary = document.get("summary", {})
    duration = summary.get("durationSeconds", 0)
    roster = {player["id"]: player["champion"] for player in summary.get("participants", [])}
    rows = []
    for acquisition in acquisitions if supported else []:
        identity = acquisition["participantId"]
        augment = acquisition["augmentId"]
        acquired = acquisition["firstObservedAt"]
        formula = METADATA["augments"].get(str(augment), {}).get("statConversion")
        cutoff = None
        if augment in (MIND_TO_MATTER, BIG_BRAIN, WARLOCK_JUICEBOX, GOLIATH):
            if summary.get("mapId") != 12:
                continue
            if augment == MIND_TO_MATTER:
                if CHAMPIONS.get(roster.get(identity), {}).get("partype") != "Mana":
                    continue
                formula = MANA_TO_HEALTH
            elif augment == BIG_BRAIN:
                formula = BIG_BRAIN_CAPACITY
            elif augment == GOLIATH:
                if roster.get(identity) in (None, "Pyke"):
                    continue
                formula = GOLIATH_HEALTH
            else:
                formula = JUICEBOX_OMNIVAMP
            cutoff = min(
                (
                    event["firstObservedAt"]
                    for event in acquisitions
                    if event["participantId"] == identity
                    and event["augmentId"] in PANDORA_IDS
                    and event["firstObservedAt"] > acquired
                ),
                default=None,
            )
        if not formula:
            continue
        readings = []
        native = formula.get("kind") == "bonus-defenses"
        if native:
            if document.get("summary", {}).get("mapId") not in formula["allowedMapIds"]:
                continue
            attributes = document.get("analysis", {}).get("nativeAttributes", {})
            if attributes.get("schema") != "league-native-attributes/v1":
                continue
            for observation in attributes.get("observations", []):
                time = observation.get("time")
                values = observation.get("values", {})
                armor, resistance = values.get("bonusArmor"), values.get("bonusMagicResistance")
                if (
                    observation.get("participantId") != identity
                    or type(time) not in (int, float)
                    or not math.isfinite(time)
                    or not acquired <= time <= duration
                    or type(armor) not in (int, float)
                    or not math.isfinite(armor)
                    or type(resistance) not in (int, float)
                    or not math.isfinite(resistance)
                ):
                    continue
                value = (
                    formula["constant"]
                    + formula["armorCoefficient"] * armor
                    + formula["magicResistCoefficient"] * resistance
                )
                readings.append((value, time))
            metric_formula = {
                key: formula[key]
                for key in (
                    "kind",
                    "constant",
                    "armorCoefficient",
                    "magicResistCoefficient",
                    "calculation",
                )
            }
        else:
            for frame in stats.get("snapshots", []):
                time = frame.get("time")
                if (
                    not isinstance(time, (int, float))
                    or not math.isfinite(time)
                    or not acquired <= time <= duration
                    or (cutoff is not None and time >= cutoff)
                ):
                    continue
                for player in frame.get("players", []):
                    value = player.get("values", {}).get(formula["inputStat"])
                    if (
                        player.get("id") == identity
                        and type(value) in (int, float)
                        and math.isfinite(value)
                        and value >= 0
                    ):
                        readings.append(
                            (formula.get("constant", 0) + value * formula["coefficient"], time)
                        )
            metric_formula = {
                "inputStat": formula["inputStat"],
                "coefficient": formula["coefficient"],
                "calculation": formula["calculation"],
                **({"constant": formula["constant"]} if "constant" in formula else {}),
            }
        if not readings:
            continue
        value, time = max(readings, key=lambda reading: (reading[0], reading[1]))
        rows.append(
            {
                "participantId": identity,
                "augmentId": augment,
                "metrics": [
                    {
                        "label": formula["label"],
                        "value": value,
                        "unit": "percent" if native else formula.get("unit", "number"),
                        "stat": formula["outputStat"],
                        "observedAt": time,
                        "acquiredAt": acquired,
                        **({"validBefore": cutoff} if cutoff is not None else {}),
                        "sampleCount": len(readings),
                        "source": "calculated-from-recorded-replay-attributes"
                        if native
                        else "calculated-from-recorded-snapshots",
                        "formula": metric_formula,
                    }
                ],
            }
        )
    return {
        "schema": "league-augment-stat-bonuses/v1",
        "revision": REVISION,
        "status": "partial" if rows else "unavailable",
        "players": rows,
        "meaning": "Peak among recorded post-acquisition snapshots; continuous peaks may be higher.",
    }
