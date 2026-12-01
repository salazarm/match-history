"""Promote Riot's reviewed tracker declarations into portable runtime metadata.

Input declarations are produced from installed BIN/RST by the semantic inventory.
No player observations or replay-specific identifiers enter this artifact.
"""

import argparse
import html
import json
import re
from pathlib import Path

VERIFIED_BUILDS = [
    "16.23.839.9929",
    "16.23.840.5218",
    "16.23.840.6595",
    "16.23.841.3489",
    "16.23.841.8428",
]


def spell_hash(name):
    value = 0
    for byte in name.lower().encode("ascii"):
        value = (value << 4) + byte
        high = value & 0xF0000000
        if high:
            value ^= high >> 24
        value &= ~high
    return value


def prepare(declarations, definitions, lookup=None):
    augments = {}
    for row in declarations["augments"]:
        counters = []
        for variable in row["variables"]:
            line = re.sub(r"%i:[^%]+%", "", variable["line"])
            prefix = line.split(variable["variable"], 1)[0]
            label = html.unescape(prefix.rsplit(":", 1)[0]).strip() if ":" in prefix else None
            if not label or "@" in label or len(label) > 70:
                continue
            index = variable["variableNumber"] - 1
            if not 0 <= index < 16:
                raise ValueError("Tracker outside sixteen protocol variables")
            modifier = bool(re.search(re.escape(variable["variable"]) + r"\s*%", line))
            prevented = bool(re.search(r"\b(reduced|prevented|blocked|mitigated)\b", label, re.I))
            damage = bool(re.search(r"\bdamage\b", label, re.I))
            healing = bool(re.search(r"\bhealing\b|\bhealth restored\b", label, re.I))
            shielding = bool(re.search(r"\bshield(?:ing|s)?\b", label, re.I))
            seconds = bool(re.search(r"\bseconds\b|\bcooldown time\b", label, re.I))
            count = bool(
                re.search(
                    r"\bstacks?\b|\bnumber of\b|\btimes\b|\btakedowns\b|\bresets\b|\bbursts\b",
                    label,
                    re.I,
                )
            )
            unit = (
                "percent"
                if modifier
                else "damage"
                if damage
                else "healing"
                if healing
                else "shielding"
                if shielding
                else "seconds"
                if seconds
                else "count"
                if count
                else "number"
            )
            kind = (
                (
                    "damage-modifier"
                    if modifier
                    else "damage-prevented"
                    if prevented
                    else "damage-dealt"
                )
                if damage
                else "healing"
                if healing
                else "shielding"
                if shielding
                else "stat"
            )
            counters.append(
                {
                    "index": index,
                    "variable": f"f{index + 1}",
                    "label": label,
                    "decimals": variable["displayDecimals"],
                    "unit": unit,
                    "kind": kind,
                    "scope": "champions"
                    if re.search(r"\bchampions?\b", label, re.I)
                    else "reported-unspecified",
                }
            )
        definition = definitions.get(row["augmentDefinition"], {})
        alternatives = []
        for reference in definition.get("AdditionalSpells", []):
            script = definitions.get(reference, {}).get("mScriptName")
            if script:
                alternatives.append(
                    {
                        "scriptName": script,
                        "spellHash": spell_hash(script),
                        "binding": "unverified-child",
                    }
                )
        augments[str(row["augmentId"])] = {
            "rootScriptName": row["rootScriptName"],
            "rootSpellHash": row["rootSpellHash"],
            "tooltipKey": row["tooltipKey"],
            "metadataStatus": "verified"
            if "{{" not in row.get("expandedTooltip", "") and len(counters) == len(row["variables"])
            else "unverified",
            "counters": counters,
            "alternateSpells": sorted(alternatives, key=lambda a: a["spellHash"]),
        }
    for value in definitions.values():
        if not isinstance(value, dict) or value.get("__type") != "AugmentData":
            continue
        identity = str(value.get("AugmentPlatformId"))
        if identity in augments:
            continue
        key = value.get("AugmentTooltipTra")
        tooltip = lookup(key) if lookup and key else None
        unresolved = False
        if tooltip:
            for _ in range(8):

                def expand(match):
                    nonlocal unresolved
                    text = lookup(match[1].strip())
                    if not text:
                        unresolved = True
                    return text or match[0]

                updated = re.sub(r"\{\{([^{}]+)\}\}", expand, tooltip)
                if updated == tooltip:
                    break
                tooltip = updated
        root = definitions.get(value.get("RootSpell"), {})
        script = root.get("mScriptName")
        # fN declarations must pass the reviewed semantic inventory, rather
        # than inferring an absent counter from an unknown localization.
        has_variables = bool(tooltip and re.search(r"@f[1-9][0-9]*(?:\.[0-9]+)?@", tooltip))
        verified = bool(tooltip) and not unresolved and not has_variables
        augments[identity] = {
            "rootScriptName": script,
            "rootSpellHash": spell_hash(script) if script else None,
            "tooltipKey": key,
            "metadataStatus": "verified" if verified else "unverified",
            "verificationReason": "Full Riot tooltip has no fN tracker declarations"
            if verified
            else "Full tooltip missing, unresolved, or requires semantic review",
            "counters": [],
            "alternateSpells": [],
        }
    review = json.loads(
        Path(__file__).with_name("augment_counter_bindings.json").read_text(encoding="utf8")
    )
    reviewed_sources = []
    for definition in definitions.values():
        if not isinstance(definition, dict) or definition.get("__type") != "AugmentData":
            continue
        identity = str(definition.get("AugmentPlatformId"))
        entry = augments[identity]
        root = definitions.get(definition.get("RootSpell"), {})
        if not root.get("mScriptName") or spell_hash(root["mScriptName"]) != entry["rootSpellHash"]:
            continue
        tooltip = lookup(definition.get("AugmentTooltipTra") or "") if lookup else None
        expanded = tooltip or ""
        for _ in range(8):
            replacement = (
                re.sub(
                    r"\{\{([^{}]+)\}\}",
                    lambda match: lookup(match[1].strip()) or match[0],
                    expanded,
                )
                if lookup
                else expanded
            )
            if replacement == expanded:
                break
            expanded = replacement
        plain = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", expanded))).strip()
        counters = {counter["index"]: counter for counter in entry["counters"]}
        for reviewed in review["rootInlineCounters"]:
            if str(reviewed["augmentId"]) == identity and reviewed["expectedFragment"] in plain:
                counter = reviewed["counter"]
                counters.setdefault(counter["index"], counter)
        entry["counters"] = sorted(counters.values(), key=lambda counter: counter["index"])
        variables = {
            int(match[1]) - 1 for match in re.finditer(r"@f([1-9][0-9]*)(?:\.[0-9]+)?@", expanded)
        }
        if tooltip and "{{" not in expanded and variables.issubset(counters):
            entry["metadataStatus"] = "verified"
        for reviewed in review.get("dynamicTooltipCounters", []):
            if str(reviewed["augmentId"]) != identity or tooltip != reviewed["template"]:
                continue
            variants = []
            for variant in reviewed["variants"]:
                text = lookup(variant["key"]) if lookup else None
                plain = re.sub(
                    r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text or ""))
                ).strip()
                if plain != variant["expectedTooltip"]:
                    raise ValueError("Reviewed dynamic tooltip changed: " + variant["key"])
                indices = {
                    int(match[1]) - 1
                    for match in re.finditer(r"@f([1-9][0-9]*)(?:\.[0-9]+)?@", text)
                }
                if not all(counter["index"] in indices for counter in reviewed["counters"]):
                    raise ValueError("Counter is not invariant across reviewed tooltip variants")
                variants.append(variant["key"])
            entry["counters"] = reviewed["counters"]
            entry["metadataStatus"] = "verified"
            entry["dynamicTooltipVariants"] = variants
            entry["verificationReason"] = (
                "Same declared counter in every reviewed Riot stage tooltip"
            )
        if identity == "1030":
            spell = root.get("mSpell", {})
            calculation = spell.get("mSpellCalculations", {}).get("APToHasteConversionCalc")
            expected = {
                "mFormulaParts": [
                    {
                        "mDataValue": "APToHasteConversion",
                        "__type": "StatByNamedDataValueCalculationPart",
                    }
                ],
                "__type": "GameCalculation",
            }
            summary = lookup(definition.get("DescriptionTra", "")) if lookup else None
            rates = next(
                (
                    value.get("values", [])
                    for value in spell.get("DataValues", [])
                    if value.get("name") == "APToHasteConversion"
                ),
                [],
            )
            if (
                calculation == expected
                and rates
                and len(set(rates)) == 1
                and summary
                == "Gain <scaleAbilityHaste>Ability Haste</scaleAbilityHaste> equal to <scaleAP>@APToHasteConversion*100@% Ability Power</scaleAP>."
            ):
                entry["statConversion"] = {
                    "inputStat": "abilityPower",
                    "outputStat": "abilityHaste",
                    "coefficient": rates[0],
                    "calculation": "APToHasteConversionCalc",
                    "label": "Peak Observed Ability Haste from Ability Power",
                    "source": "Riot spell calculation and explicit AP conversion description",
                }
        if identity == "1324" and root.get("mScriptName") == "Augment_ARAM_ProteinShake":
            spell = root.get("mSpell", {})
            expected = {
                "mFormulaParts": [
                    {"mDataValue": "InitialHS", "__type": "NamedDataValueCalculationPart"},
                    {
                        "mStat": 1,
                        "mStatFormula": 2,
                        "mDataValue": "ConversionRate",
                        "__type": "StatByNamedDataValueCalculationPart",
                    },
                    {
                        "mStat": 6,
                        "mStatFormula": 2,
                        "mDataValue": "ConversionRate",
                        "__type": "StatByNamedDataValueCalculationPart",
                    },
                ],
                "__type": "GameCalculation",
            }
            values = {
                value["name"]: value.get("values", []) for value in spell.get("DataValues", [])
            }
            rate, initial = values.get("ConversionRate", []), values.get("InitialHS", [])
            if (
                spell.get("mSpellCalculations", {}).get("BonusHSPower") == expected
                and rate
                and initial
                and len(set(rate)) == len(set(initial)) == 1
            ):
                entry["statConversion"] = {
                    "kind": "bonus-defenses",
                    "constant": initial[0],
                    "armorCoefficient": rate[0],
                    "magicResistCoefficient": rate[0],
                    "calculation": "BonusHSPower",
                    "allowedMapIds": [12],
                    "outputStat": "healShieldPower",
                    "label": "Peak Observed Heal and Shield Power from Bonus Defenses",
                    "source": "Riot named calculation using verified bonus armor and bonus magic resistance; Kiwi map12 default values, not Cherry override",
                }
        for reviewed in review.get("questCounters", []):
            if reviewed["augmentId"] != int(identity):
                continue
            reference = definition.get("QuestData", {}).get("Quest")
            if reference != reviewed["questReference"]:
                continue
            quest = definitions.get(reference, {})
            if quest.get("QuestId") != "{" + format(reviewed["questId"], "08x") + "}":
                raise ValueError("Reviewed quest identity changed")
            milestones = quest.get("Milestones", [])
            if len(milestones) != len(reviewed["milestones"]):
                raise ValueError("Reviewed quest milestones changed")
            for stage, expected in zip(milestones, reviewed["milestones"]):
                key = stage.get("MilestoneDescriptionTra")
                text = lookup(key) if lookup and key else None
                lines = [
                    html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
                    for line in re.split(r"<br\s*/?>", text or "")
                ]
                if key != expected["tooltipKey"] or expected["expectedCounterLine"] not in lines:
                    raise ValueError("Reviewed quest counter label changed")
            entry["questTracker"] = {
                "questId": reviewed["questId"],
                "metric": reviewed["metric"],
                "milestoneTooltipKeys": [stage["tooltipKey"] for stage in reviewed["milestones"]],
                "streamMode": reviewed["streamMode"],
                "binding": "AugmentData.QuestData -> ModesQuestData.QuestId and localized QuestProgress",
            }
        additional = []
        for reference in definition.get("AdditionalSpells", []):
            child = definitions.get(reference, {})
            tooltip_key = (
                child.get("mBuff", {}).get("mTooltipData", {}).get("mLocKeys", {}).get("keyTooltip")
            )
            child_tooltip = lookup(tooltip_key) if lookup and tooltip_key else None
            child_plain = re.sub(
                r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", child_tooltip or ""))
            ).strip()
            for reviewed in review["additionalTrackers"]:
                if (
                    str(reviewed["augmentId"]) != identity
                    or child.get("mScriptName") != reviewed["scriptName"]
                    or tooltip_key != reviewed["tooltipKey"]
                    or child_plain != reviewed["expectedTooltip"]
                ):
                    continue
                binding = {
                    "scriptName": reviewed["scriptName"],
                    "spellHash": spell_hash(reviewed["scriptName"]),
                    "tooltipKey": tooltip_key,
                    "binding": "verified-additional-spell",
                    "counters": reviewed["counters"],
                }
                additional.append(binding)
                reviewed_sources.append(
                    {
                        "augmentId": int(identity),
                        "script": binding["scriptName"],
                        "tooltipKey": tooltip_key,
                        "source": "AugmentData.AdditionalSpells -> SpellObject.mBuff.mTooltipData",
                    }
                )
        if additional:
            entry["additionalTrackers"] = sorted(
                additional, key=lambda binding: binding["spellHash"]
            )
    return {
        "schema": "augment-tracker-metadata/v1",
        "builds": VERIFIED_BUILDS,
        "provenance": {
            "kind": "riot-bin-rst",
            "definitionSha256": sorted(s["sha256"] for s in declarations["sources"]),
            "stringTableSha256": declarations["stringTableSha256"],
            "reviewedAdditionalTrackers": sorted(
                reviewed_sources, key=lambda binding: (binding["augmentId"], binding["script"])
            ),
        },
        "binding": "target-owner and buff lifetime; root script ELF hash or explicitly verified additional counter spell",
        "scopePolicy": "Preserve Riot counter scope; unspecified does not mean champion-only",
        "augments": dict(sorted(augments.items(), key=lambda item: int(item[0]))),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--declarations", required=True)
    parser.add_argument("--definitions", action="append", default=[])
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--strings",
        help="Installed English Riot RST table, used to verify definitions without trackers",
    )
    args = parser.parse_args()
    declarations = json.loads(Path(args.declarations).read_text(encoding="utf-8"))
    definitions = {}
    for source in args.definitions:
        definitions.update(json.loads(Path(source).read_text(encoding="utf-8")))
    lookup = None
    if args.strings:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "augment_descriptions", Path(__file__).with_name("prepare_augment_descriptions.py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        lookup = module.strings(args.strings)
    output = prepare(declarations, definitions, lookup)
    Path(args.output).write_text(
        json.dumps(output, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        json.dumps(
            {
                "augments": len(output["augments"]),
                "withCounters": sum(bool(a["counters"]) for a in output["augments"].values()),
            }
        )
    )


if __name__ == "__main__":
    main()
