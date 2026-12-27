"""Check replay stats in memory against archived Mayhem matches, one build at a time."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from match_history.analysis.augment_stat_bonuses import (
    BIG_BRAIN,
    GOLIATH,
    MIND_TO_MATTER,
    WARLOCK_JUICEBOX,
    analyze_stat_bonuses,
)
from match_history.analysis.augment_trackers import attach_recorded_trackers
from match_history.analysis.match_data import match_data
from match_history.maintenance.backfill_augment_trackers import archived_replay
from match_history.replay.replay_augment_trackers import METADATA as AUGMENTS
from match_history.replay.replay_item_trackers import METADATA as ITEMS

# Independent of decoder support lists: new builds must prove these outcomes.
DOMAINS = (
    "damageEvents",
    "eliminations",
    "casts",
    "acquisitions",
    "augmentCounters",
    "itemCounters",
    "augmentDamage",
    "itemDamage",
    "attributes",
)
RATES = {"timedPicks": "picks", "trackedPicks": "eligiblePicks", "trackedItems": "eligibleItems"}


def observed(row):
    return sum(
        type(metric.get("value")) in (float, int)
        and math.isfinite(metric["value"])
        and metric.get("lastObservedAt") is not None
        for metric in row.get("metrics", ())
    )


def coverage(data):
    result = Counter(matches=1)
    augments = data.get("augmentTrackers") or {}
    items = data.get("itemTrackers") or {}
    acquired = {
        (r["participantId"], r["augmentId"])
        for r in augments.get("provenance", {}).get("augmentAcquisitions", ())
        if r.get("firstObservedAt") is not None
    }
    recorded = {
        (p["participantId"], a["augmentId"]): observed(a)
        for p in augments.get("players", ())
        for a in p["augments"]
    }
    equipment = {
        (p["participantId"], a.get("inventorySlot"), a["itemId"]): observed(a)
        for p in items.get("players", ())
        for a in p["items"]
    }
    for p in (data.get("matchDetails") or {}).get("players", ()):
        for pick in set(p.get("augments", ())) - {0, None}:
            meta = AUGMENTS["augments"].get(str(pick), {})
            result["picks"] += 1
            result["timedPicks"] += (p["id"], pick) in acquired
            if meta.get("counters") or any(
                a.get("counters") for a in meta.get("additionalTrackers", ())
            ):
                result["eligiblePicks"] += 1
                result["trackedPicks"] += bool(recorded.get((p["id"], pick)))
        for slot, item in enumerate(p.get("items", ())):
            if item and (item == 3084 or ITEMS["items"].get(str(item), {}).get("counters")):
                result["eligibleItems"] += 1
                result["trackedItems"] += bool(equipment.get((p["id"], slot, item)))
    result["questCounters"] = sum(
        metric.get("source") == "recorded-quest-progress" and metric.get("value") is not None
        for player in augments.get("players", ())
        for augment in player["augments"]
        for metric in augment.get("metrics", ())
    )
    result["eligibleQuests"] = sum(a in {1154, 1156, 1361, 2103, 2116, 2141} for _, a in acquired)
    result.update(
        acquisitions=len(acquired),
        augmentCounters=sum(recorded.values()),
        itemCounters=sum(equipment.values()),
        augmentDamage=len((data.get("augmentDamage") or {}).get("eventAttributions", ())),
        itemDamage=len(data.get("itemDamage", ())),
        damageEvents=len(data.get("events", ())),
        eliminations=len(data.get("eliminations", ())),
        casts=len((data.get("casts") or {}).get("events", ())),
        attributes=len((data.get("nativeAttributes") or {}).get("observations", ())),
        snapshots=len((data.get("advancedStats") or {}).get("snapshots", ())),
        derivedStats=len((data.get("augmentStatBonuses") or {}).get("players", ())),
    )
    for _, augment in acquired:
        formula = AUGMENTS["augments"].get(str(augment), {}).get("statConversion", {})
        if formula.get("kind") == "bonus-defenses":
            result["eligibleConversions"] += bool(result["attributes"])
        elif formula or augment in (BIG_BRAIN, GOLIATH, MIND_TO_MATTER, WARLOCK_JUICEBOX):
            result["eligibleConversions"] += bool(result["snapshots"])
    result["matchesWithCounters"] = int(result["augmentCounters"] > 0)
    return result


def failures(report, baseline=None):
    issues = []
    if report.get("matches", 0) < 3:
        issues.append("Need at least three archived Mayhem matches on this exact build")
    if report.get("errors"):
        issues.append("Replay integrity or analysis failed")
    for key in DOMAINS:
        if not report.get(key):
            issues.append("No evidence for " + key)
    if report.get("eligibleQuests") and not report.get("questCounters"):
        issues.append("Quest augments acquired without progress counters")
    if report.get("conversionProbeFailed"):
        issues.append("Derived stat calculation unavailable for this build")
    if report.get("eligibleConversions") and not report.get("derivedStats"):
        issues.append("Need a match with a verified derived stat")
    # A single working tooltip cannot stand in for a patch. Compare eligible
    # selections, so a short game or a non-counter pick is not counted as zero.
    for field, total in RATES.items():
        rate = report.get(field, 0) / max(1, report.get(total, 0))
        prior = (baseline or {}).get(field, 0) / max(1, (baseline or {}).get(total, 0))
        if rate < max(0.65, prior - 0.15):
            issues.append(f"{field} coverage fell to {rate:.1%} (baseline {prior:.1%})")
    return issues


def conversion_probe(build):
    """Exercise the build guard even if no player chose a conversion in a game with snapshots."""
    doc = {
        "source": {"build": build},
        "summary": {
            "mapId": 12,
            "durationSeconds": 100,
            "participants": [{"id": 1, "champion": "Swain"}],
        },
        "analysis": {
            "augmentTrackers": {
                "provenance": {
                    "augmentAcquisitions": [
                        {"participantId": 1, "augmentId": GOLIATH, "firstObservedAt": 30}
                    ]
                }
            }
        },
    }
    stats = {
        "snapshots": [
            {"time": t, "players": [{"id": 1, "values": {"healthMax": health}}]}
            for t, health in ((10, 2700), (40, 1350))
        ]
    }
    rows = analyze_stat_bonuses(doc, stats)["players"]
    return len(rows) == 1 and rows[0]["metrics"][0]["value"] == 350


def collect(root, build, limit):
    report = Counter(conversionProbeFailed=int(not conversion_probe(build)))
    for path in sorted((root / "cache/matches").glob("*.json"), reverse=True):
        doc = json.loads(path.read_bytes())
        if (
            doc.get("source", {}).get("build") != build
            or doc.get("summary", {}).get("queueId") != 2400
        ):
            continue
        replay = archived_replay(root, doc)
        if not replay or not doc.get("damage", {}).get("events"):
            continue
        analysis = doc.setdefault("analysis", {})
        for key in ("augmentTrackers", "itemTrackers", "augmentDamage"):
            analysis.pop(key, None)
        trackers = attach_recorded_trackers(doc, replay, force=True)
        if trackers["status"] not in ("partial", "available"):
            report["errors"] += 1
            break
        report.update(coverage(match_data(doc, root)))
        if report["matches"] >= limit:
            break
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--build", required=True, action="append")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    root = args.library.resolve()
    baseline = collect(root, args.baseline, args.limit)
    results = {args.baseline: {"counts": baseline, "issues": failures(baseline)}}
    for build in args.build:
        if build == args.baseline:
            parser.error("Use a distinct previously verified build as the baseline")
        counts = collect(root, build, args.limit)
        results[build] = {"counts": counts, "issues": failures(counts, baseline)}
    print(json.dumps(results, indent=2))
    return int(any(row["issues"] for row in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
