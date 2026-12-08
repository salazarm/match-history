"""Reconcile decoded source/victim events with independent match evidence."""

import math
from bisect import bisect_right
from collections import defaultdict
from itertools import groupby

from match_history.analysis.damage_counters import add_counter


def _matches_within_timestamp_order(points, recorded):
    totals = {0.0}
    for _, frame in groupby(sorted(points), key=lambda point: point[0]):
        amounts = tuple(amount for _, amount in frame)
        orders = (amounts, amounts[::-1])
        next_totals = set()
        for order in orders:
            for total in totals:
                for amount in order:
                    total = add_counter(total, amount)
                next_totals.add(total)
        if len(next_totals) > 64:
            return False
        totals = next_totals
    return any(int(total) == recorded for total in totals)


def validate_damage_events(document, events, *, timestamp_tolerance=0.05, rounding_tolerance=1):
    people = {p["id"]: p for p in document["summary"]["participants"]}
    by_player = defaultdict(list)
    for event in events:
        source = event["source"]
        target = event["target"]
        amount = event["amount"]
        at = event["time"]
        if source not in people or target not in people:
            raise ValueError("Damage references unknown participant")
        if not math.isfinite(amount) or amount < 0 or not math.isfinite(at):
            raise ValueError("Nonfinite or negative damage event")
        if at < 0 or at > document["summary"]["durationSeconds"] + 0.1:
            raise ValueError("Damage timestamp outside match")
        by_player[source].append((at, amount))
    series = {}
    for identity in people:
        points = sorted(by_player[identity], key=lambda point: point[0])
        times = []
        prefix = [0.0]
        for at, amount in points:
            times.append(at)
            prefix.append(add_counter(prefix[-1], amount))
        series[identity] = (times, prefix)
    participants = []
    for identity, person in people.items():
        total = series[identity][1][-1]
        participants.append(
            {
                "participantId": identity,
                "recorded": person["championDamage"],
                "decoded": total,
                "matches": int(total) == person["championDamage"],
            }
        )
    snapshots = []
    for sample in document["damage"].get("samples", []):
        times, prefix = series[sample["participantId"]]
        at = sample["time"]
        amount = sample["cumulativeDamage"]
        lower = int(prefix[bisect_right(times, at - timestamp_tolerance)]) - rounding_tolerance
        upper = int(prefix[bisect_right(times, at + timestamp_tolerance)]) + rounding_tolerance
        snapshots.append(
            {
                "participantId": sample["participantId"],
                "time": at,
                "recorded": amount,
                "minimum": lower,
                "maximum": upper,
                "matches": lower <= amount <= upper,
            }
        )
    snapshots_match = all(s["matches"] for s in snapshots)
    failures = [p for p in participants if not p["matches"]]
    if snapshots_match and len(failures) == 1:
        failure = failures[0]
        identity = failure["participantId"]
        if (
            abs(int(failure["decoded"]) - failure["recorded"]) == 1
            and any(s["participantId"] == identity and s["recorded"] > 0 for s in snapshots)
            and _matches_within_timestamp_order(by_player[identity], failure["recorded"])
        ):
            failure["matches"] = True
            failure["withinTimestampOrder"] = True
    passed = all(p["matches"] for p in participants) and snapshots_match
    return {
        "counterPrecision": "float32",
        "status": "passed" if passed else "failed",
        "participants": participants,
        "snapshotChecks": len(snapshots),
        "snapshotMismatches": [s for s in snapshots if not s["matches"]],
        "snapshotTimestampToleranceSeconds": timestamp_tolerance,
        "snapshotRoundingTolerance": rounding_tolerance,
    }
