"""Audit Riot augment declarations against bundled counters without changing a library.

Definitions are exported Riot BIN JSON; strings are an installed English RST table.
An optional library samples retained replay archives only. No network requests or
cache writes are performed by this tool.
"""

import argparse
import hashlib
import html
import importlib.util
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from desktop.tools.prepare_augment_tracker_metadata import spell_hash  # noqa: E402 â€” standalone source tool bootstraps repository imports.


def _plain(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text))).strip()


def _expand(text, lookup):
    for _ in range(8):
        updated = re.sub(
            r"\{\{([^{}]+)\}\}", lambda match: lookup(match[1].strip()) or match[0], text
        )
        if updated == text:
            return text
        text = updated
    return text


def _indices(text):
    return {int(match[1]) - 1 for match in re.finditer(r"@f([1-9][0-9]*)(?:\.[0-9]+)?@", text)}


def inventory(definitions, lookup, metadata):
    augments = defaultdict(list)
    for name, definition in definitions.items():
        if isinstance(definition, dict) and definition.get("__type") == "AugmentData":
            augments[str(definition["AugmentPlatformId"])].append((name, definition))
    missing = []
    unresolved = []
    children = []
    aliases = []
    seen_children = set()
    for identity, variants in sorted(augments.items(), key=lambda pair: int(pair[0])):
        row = metadata["augments"].get(identity, {})
        if len(variants) > 1:
            aliases.append(
                {"augmentId": int(identity), "definitions": [name for name, _ in variants]}
            )
        for name, definition in variants:
            key = definition.get("AugmentTooltipTra")
            text = lookup(key) if key else None
            if text is None:
                unresolved.append(
                    {
                        "augmentId": int(identity),
                        "tooltipKey": key,
                        "reason": "missing-localization",
                    }
                )
                continue
            expanded = _expand(text, lookup)
            dynamic = re.findall(r"\{\{[^{}]+\}\}", expanded)
            if dynamic:
                unresolved.append(
                    {
                        "augmentId": int(identity),
                        "tooltipKey": key,
                        "reason": "reviewed-invariant-counter-with-stage-dependent-fields"
                        if row.get("dynamicTooltipVariants")
                        else "dynamic-tooltip-selector",
                        "templates": dynamic,
                    }
                )
            visible = re.sub(r"\{\{[^{}]+\}\}", "", expanded)
            declared = _indices(visible)
            bundled = {counter["index"] for counter in row.get("counters", [])}
            absent = declared - bundled
            if absent:
                missing.append(
                    {
                        "augmentId": int(identity),
                        "definition": name,
                        "tooltipKey": key,
                        "indices": sorted(absent),
                        "tooltip": _plain(expanded),
                    }
                )
            for reference in definition.get("AdditionalSpells", []):
                child = definitions.get(reference, {})
                script = child.get("mScriptName")
                tooltips = [
                    child.get("mBuff", {}).get("mTooltipData", {}),
                    child.get("mSpell", {}).get("mClientData", {}).get("mTooltipData", {}),
                ]
                for tooltip_data in tooltips:
                    child_key = tooltip_data.get("mLocKeys", {}).get("keyTooltip")
                    child_text = lookup(child_key) if child_key else None
                    if not script or not child_text:
                        continue
                    child_expanded = _expand(child_text, lookup)
                    variables = _indices(child_expanded)
                    if not variables:
                        continue
                    signature = (int(identity), script, child_key)
                    if signature in seen_children:
                        continue
                    seen_children.add(signature)
                    child_hash = spell_hash(script)
                    root_alias = child_hash == row.get("rootSpellHash")
                    bindings = [
                        {
                            "spellHash": row.get("rootSpellHash"),
                            "counters": row.get("counters", []),
                        },
                        *row.get("additionalTrackers", []),
                    ]
                    covered = set().union(
                        *(
                            set(counter["index"] for counter in binding.get("counters", []))
                            for binding in bindings
                            if binding.get("spellHash") == child_hash
                        )
                    )
                    children.append(
                        {
                            "augmentId": int(identity),
                            "scriptName": script,
                            "spellHash": child_hash,
                            "tooltipKey": child_key,
                            "rootAlias": root_alias,
                            "dedicatedScript": script.lower().startswith("augment_"),
                            "indices": sorted(variables),
                            "missingIndices": sorted(variables - covered),
                            "tooltip": _plain(child_expanded),
                        }
                    )
    references = {
        reference
        for variants in augments.values()
        for _, definition in variants
        for reference in [definition.get("RootSpell"), *definition.get("AdditionalSpells", [])]
    }
    orphaned = []
    for reference, spell in definitions.items():
        if (
            not isinstance(spell, dict)
            or not spell.get("mScriptName", "").lower().startswith("augment_")
            or reference in references
        ):
            continue
        tooltip_key = (
            spell.get("mBuff", {}).get("mTooltipData", {}).get("mLocKeys", {}).get("keyTooltip")
        )
        tooltip = lookup(tooltip_key) if tooltip_key else None
        if tooltip and _indices(tooltip):
            orphaned.append(
                {
                    "scriptName": spell["mScriptName"],
                    "tooltipKey": tooltip_key,
                    "indices": sorted(_indices(tooltip)),
                    "reason": "No explicit augment ownership reference; not promoted",
                }
            )
    quest_declarations = []
    for identity, variants in sorted(augments.items(), key=lambda pair: int(pair[0])):
        for _, definition in variants:
            reference = definition.get("QuestData", {}).get("Quest")
            if not reference:
                continue
            quest = definitions.get(reference, {})
            declared = []
            for stage in quest.get("Milestones", []):
                key = stage.get("MilestoneDescriptionTra")
                text = lookup(key) if key else None
                if text and "@QuestProgress@" in text:
                    declared.append({"tooltipKey": key, "tooltip": _plain(text)})
            binding = metadata["augments"].get(identity, {}).get("questTracker", {})
            quest_id = quest.get("QuestId")
            resolved_id = (
                int(quest_id[1:-1], 16)
                if isinstance(quest_id, str) and re.fullmatch(r"\{[0-9a-fA-F]{8}\}", quest_id)
                else None
            )
            quest_declarations.append(
                {
                    "augmentId": int(identity),
                    "questReference": reference,
                    "questId": quest.get("QuestId"),
                    "declarations": declared,
                    "covered": bool(
                        declared
                        and resolved_id is not None
                        and binding.get("questId") == resolved_id
                    ),
                    "reason": None
                    if declared
                    else "Quest definition or progress localization unresolved",
                }
            )
    unique_rows = metadata["augments"].values()
    return {
        "schema": "augment-counter-audit/v1",
        "meaning": "Declared numeric tooltip variables; coverage is not a claim that every replay observes each value.",
        "summary": {
            "definitions": sum(len(variants) for variants in augments.values()),
            "uniqueAugments": len(augments),
            "duplicateAugmentIds": len(aliases),
            "rootCounterFields": sum(len(row.get("counters", [])) for row in unique_rows),
            "additionalCounterFields": sum(
                len(binding.get("counters", []))
                for row in unique_rows
                for binding in row.get("additionalTrackers", [])
            ),
            "augmentsWithCounters": sum(
                bool(
                    row.get("counters") or row.get("additionalTrackers") or row.get("questTracker")
                )
                for row in unique_rows
            ),
            "missingRootDeclarations": len(missing),
            "childCounterTooltips": len(children),
            "childRootAliases": sum(child["rootAlias"] for child in children),
            "missingChildDeclarations": sum(bool(child["missingIndices"]) for child in children),
            "unresolvedTooltipVariants": len(unresolved),
            "unresolvedAugments": len({row["augmentId"] for row in unresolved}),
            "orphanedCounterBuffs": len(orphaned),
            "questProgressDeclarations": len(quest_declarations),
            "missingQuestDeclarations": sum(not row["covered"] for row in quest_declarations),
            "genericTrackerTemplateAvailable": bool(lookup("BuffApplyingAugmentTooltipTracker")),
        },
        "questProgressDeclarations": quest_declarations,
        "missingRootDeclarations": missing,
        "childCounterTooltips": children,
        "unresolvedTooltips": unresolved,
        "duplicateAugmentIds": aliases,
        "orphanedCounterBuffs": orphaned,
    }


def replay_witnesses(library, metadata, maximum):
    sys.path.insert(0, str(ROOT))
    import match_history.replay.replay_augment_trackers as trackers

    library = Path(library).resolve()
    expected = {
        binding["spellHash"]: int(identity)
        for identity, row in metadata["augments"].items()
        for binding in row.get("additionalTrackers", [])
    }
    candidates = []
    for file in (library / "cache/matches").glob("*.json"):
        document = json.loads(file.read_text(encoding="utf8"))
        source = document.get("source", {})
        archive = source.get("archivePath")
        if source.get("build") not in trackers.PROTOCOL["builds"] or not archive:
            continue
        raw = (library / archive).resolve()
        if not raw.is_relative_to(library / "replays") or not raw.is_file():
            continue
        selected = {
            player["id"]: player.get("augments", [])
            for player in document.get("summary", {}).get("details", {}).get("players", [])
        }
        relevant = {
            identity
            for ids in selected.values()
            for identity in ids
            if identity in expected.values()
        }
        if relevant:
            candidates.append((document, raw, selected, relevant))
    witnessed = defaultdict(Counter)
    examples = defaultdict(dict)
    scanned = 0
    while candidates and scanned < maximum:
        remaining = set(expected.values()) - {expected[spell_hash] for spell_hash in witnessed}
        candidates.sort(
            key=lambda row: (len(row[3] & remaining), row[0]["summary"].get("playedAt") or ""),
            reverse=True,
        )
        document, raw, selected, relevant = candidates.pop(0)
        if not (relevant & remaining):
            break
        result = trackers.extract_replay_augment_trackers(
            raw,
            document["source"]["build"],
            document["summary"]["participants"],
            selected_augments=selected,
        )
        scanned += 1
        for binding in result.get("provenance", {}).get("bindingCoverage", []):
            spell_hash = binding["spellHash"]
            if spell_hash in expected and expected[spell_hash] == binding["augmentId"]:
                witnessed[spell_hash]["nativeBoundObservations"] += len(binding["observedIndices"])
        for player in result["players"]:
            for augment in player["augments"]:
                for metric in augment["metrics"]:
                    spell_hash = metric.get("sourceSpellHash")
                    if spell_hash not in expected or expected[spell_hash] != augment["augmentId"]:
                        continue
                    value = metric["value"]
                    if type(value) in (int, float) and math.isfinite(value):
                        witnessed[spell_hash]["observedMetrics"] += 1
                        witnessed[spell_hash]["recordedZeroes"] += value == 0
                        examples[spell_hash][metric["label"]] = value
    return {
        "archivesScanned": scanned,
        "maximumArchives": maximum,
        "bindings": [
            {
                "augmentId": identity,
                "spellHash": spell_hash,
                "observed": spell_hash in witnessed,
                **witnessed[spell_hash],
                "exampleValues": examples[spell_hash],
            }
            for spell_hash, identity in sorted(expected.items())
        ],
        "libraryWritten": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--definitions", action="append", required=True)
    parser.add_argument("--strings", required=True)
    parser.add_argument(
        "--metadata", type=Path, default=ROOT / "assets/augment-tracker-metadata-16.23.json"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--max-replays", type=int, default=12)
    args = parser.parse_args()
    if not 0 <= args.max_replays <= 32:
        parser.error("--max-replays must be between 0 and 32")
    spec = importlib.util.spec_from_file_location(
        "augment_descriptions", Path(__file__).with_name("prepare_augment_descriptions.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    lookup = module.strings(args.strings)
    definitions = {}
    sources = []
    overlaps = []
    source_augments = 0
    for source in args.definitions:
        raw = Path(source).read_bytes()
        loaded = json.loads(raw)
        for reference, definition in loaded.items():
            if isinstance(definition, dict) and definition.get("__type") == "AugmentData":
                source_augments += 1
                if reference in definitions:
                    overlaps.append(
                        {
                            "augmentId": definition["AugmentPlatformId"],
                            "identical": definition == definitions[reference],
                        }
                    )
        definitions.update(loaded)
        sources.append({"kind": "riot-bin-export", "sha256": hashlib.sha256(raw).hexdigest()})
    metadata = json.loads(args.metadata.read_text(encoding="utf8"))
    report = inventory(definitions, lookup, metadata)
    report["sources"] = sources
    report["sourceOverlaps"] = overlaps
    report["summary"].update(
        inputAugmentDefinitions=source_augments,
        overlappingDefinitions=len(overlaps),
        conflictingOverlaps=sum(not row["identical"] for row in overlaps),
    )
    report["stringTableSha256"] = hashlib.sha256(Path(args.strings).read_bytes()).hexdigest()
    if args.library:
        report["replayEvidence"] = replay_witnesses(args.library, metadata, args.max_replays)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
