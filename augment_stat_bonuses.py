"""Sampled stat-conversion bonuses, separate from recorded augment counters."""

import hashlib
import json
import math
from pathlib import Path

METADATA_PATH = Path(__file__).parent / "assets/augment-tracker-metadata-16.23.json"
METADATA = json.loads(METADATA_PATH.read_text(encoding="utf8"))
REVISION = hashlib.sha256(Path(__file__).read_bytes() + METADATA_PATH.read_bytes()).hexdigest()[:20]


def analyze_stat_bonuses(document, stats):
    """Calculate only reviewed formulas after a verified root buff was observed.

    The maximum is over recorded snapshots, not a claim of a continuous peak.
    No armor/MR bonus is inferred from total defenses.
    """
    acquisitions = (
        document.get("analysis", {})
        .get("augmentTrackers", {})
        .get("provenance", {})
        .get("augmentAcquisitions", [])
    )
    supported = document.get("source", {}).get("build") in METADATA["builds"]
    duration = document.get("summary", {}).get("durationSeconds", 0)
    rows = []
    for acquisition in acquisitions if supported else []:
        identity = acquisition["participantId"]
        augment = acquisition["augmentId"]
        acquired = acquisition["firstObservedAt"]
        formula = METADATA["augments"].get(str(augment), {}).get("statConversion")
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
                        readings.append((value * formula["coefficient"], time))
            metric_formula = {
                "inputStat": formula["inputStat"],
                "coefficient": formula["coefficient"],
                "calculation": formula["calculation"],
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
                        "unit": "percent" if native else "number",
                        "stat": formula["outputStat"],
                        "observedAt": time,
                        "acquiredAt": acquired,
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
