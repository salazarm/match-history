"""Find observed champion-damage bursts in a normalized league-match/v1 document."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from hashlib import sha256
from math import isfinite
from pathlib import Path

REVISION = "opposing-champion-bursts/" + sha256(Path(__file__).read_bytes()).hexdigest()[:12]


def _progression_at(events, participant_id, at_time):
    observed = {
        "status": "unavailable",
        "level": None,
        "levelObservedAt": None,
        "items": None,
        "itemsObservedAt": None,
    }
    for event in events:
        if event["time"] > at_time:
            break
        if event["participantId"] != participant_id:
            continue
        if event.get("level") is not None:
            observed["level"] = event["level"]
            observed["levelObservedAt"] = event["time"]
        if event.get("items") is not None:
            observed["items"] = list(event["items"])
            observed["itemsObservedAt"] = event["time"]
    fields = sum(observed[field] is not None for field in ("level", "items"))
    observed["status"] = ("unavailable", "partial", "observed")[fields]
    return observed


def analyze_spikes(
    document,
    *,
    window_seconds=15,
    baseline_seconds=60,
    min_damage=500,
    min_share=0.02,
    min_ratio=2.0,
    min_events=2,
    max_per_player=5,
    max_findings=12,
):
    """Return strongest non-overlapping bursts, with observed context only.

    Damage windows include both endpoints. Baselines precede the window and
    exclude its start. At least min(window_seconds, baseline_seconds) seconds
    of match time must precede the damage window; early startup cannot supply
    a meaningful comparison. Share is relative to that player's observed
    full-match damage, including when the source is marked partial.
    """
    if document.get("schema") != "league-match/v1":
        raise ValueError("Expected a league-match/v1 document")
    if window_seconds <= 0 or baseline_seconds <= 0:
        raise ValueError("Damage and baseline windows must be positive")
    if min_damage < 0 or not 0 <= min_share <= 1 or min_ratio <= 1:
        raise ValueError("Invalid spike thresholds")
    if min_events < 1 or max_per_player < 1 or max_findings < 1:
        raise ValueError("Event and finding limits must be positive")

    damage_section = document.get("damage", {})
    if damage_section.get("status") not in ("available", "partial"):
        return []
    participants = {p["id"]: p["team"] for p in document["summary"]["participants"]}
    duration = document["summary"]["durationSeconds"]
    by_player = defaultdict(list)
    for event in damage_section.get("events", []):
        if event["source"] not in participants or event["target"] not in participants:
            continue
        if participants[event["source"]] == participants[event["target"]]:
            continue
        if not (
            isfinite(event["time"])
            and 0 <= event["time"] <= duration
            and isfinite(event["amount"])
            and event["amount"] > 0
        ):
            continue
        by_player[event["source"]].append(event)

    elimination_section = document.get("eliminations", {})
    elimination_status = elimination_section.get("status", "unavailable")
    eliminations_available = elimination_status in ("available", "partial")
    elimination_events = elimination_section.get("events", []) if eliminations_available else []
    progression_section = document.get("progression", {})
    progression_events = (
        sorted(progression_section.get("events", []), key=lambda event: event["time"])
        if progression_section.get("status") in ("available", "partial")
        else []
    )
    all_findings = []
    for participant_id, events in by_player.items():
        events.sort(key=lambda event: event["time"])
        times = [event["time"] for event in events]
        prefix = [0.0]
        for event in events:
            prefix.append(prefix[-1] + event["amount"])
        total_damage = prefix[-1]
        candidates = []
        for end in sorted(set(times)):
            start = end - window_seconds
            if start < min(window_seconds, baseline_seconds):
                continue
            first = bisect_left(times, start)
            last = bisect_right(times, end)
            if last - first < min_events:
                continue
            damage = prefix[last] - prefix[first]
            share = damage / total_damage
            if damage < min_damage or share < min_share:
                continue
            baseline_start = max(0, start - baseline_seconds)
            baseline_first = bisect_left(times, baseline_start)
            baseline_damage = prefix[first] - prefix[baseline_first]
            baseline_dps = baseline_damage / (start - baseline_start)
            dps = damage / window_seconds
            ratio = dps / baseline_dps if baseline_dps > 0 else None
            if ratio is not None and ratio < min_ratio:
                continue
            candidates.append(
                {
                    "participantId": participant_id,
                    "start": start,
                    "end": end,
                    "damage": damage,
                    "dps": dps,
                    "baselineDps": baseline_dps,
                    "ratio": ratio,
                    "shareOfPlayerDamage": share,
                    "eventCount": last - first,
                    "damageStatus": damage_section["status"],
                }
            )
        selected = []
        for candidate in sorted(candidates, key=_rank):
            nearby = any(
                candidate["start"] <= previous["end"] + window_seconds / 3
                and candidate["end"] >= previous["start"] - window_seconds / 3
                for previous in selected
            )
            if nearby:
                continue
            selected.append(candidate)
            if len(selected) == max_per_player:
                break
        all_findings.extend(selected)
    findings = sorted(all_findings, key=_rank)[:max_findings]
    for finding in findings:
        kills = [
            dict(event)
            for event in elimination_events
            if event["killer"] == finding["participantId"]
            and finding["start"] <= event["time"] <= finding["end"]
        ]
        finding.update(
            {
                "eliminations": len(kills) if eliminations_available else None,
                "eliminationEvents": kills,
                "eliminationStatus": elimination_status,
                "progression": _progression_at(
                    progression_events, finding["participantId"], finding["start"]
                ),
                "recentPurchases": [
                    dict(event)
                    for event in progression_section.get("purchases", [])
                    if event["participantId"] == finding["participantId"]
                    and finding["start"] - 90 <= event["time"] <= finding["start"]
                ],
            }
        )
    return findings


def _rank(finding):
    return (-finding["damage"], -finding["dps"], finding["start"], finding["participantId"])
