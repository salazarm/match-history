"""Kill-share analysis over verified champion damage within each victim's life."""

import collections
import hashlib
import math
from pathlib import Path

REVISION = "lifetime-share/v5-" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
DEATH_TIMESTAMP_TOLERANCE = 0.002


def analyze_ks(document, threshold=0.10):
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("KS threshold must be between zero and one")
    damage = document["damage"]
    kills = document["eliminations"]["events"]
    players = {p["id"]: p for p in document["summary"]["participants"]}
    result = {
        "revision": REVISION,
        "scope": "victim-life",
        "threshold": threshold,
        "status": "unavailable",
        "reason": "Full-life source/victim damage events are required",
        "events": [],
        "players": [],
    }
    if (
        document["eliminations"].get("status") == "available"
        and document["eliminations"].get("validation", {}).get("status") == "passed"
        and not kills
        and all(p.get("kills") == 0 and p["deaths"] == 0 for p in players.values())
    ):
        result.update(
            status="available",
            reason=None,
            evidence="no-eliminations",
            players=[{"participantId": pid, "ks": 0, "assessedKills": 0} for pid in players],
        )
        return result
    if (
        damage["status"] != "available"
        or damage.get("representation") == "samples"
        or damage.get("validation", {}).get("status") != "passed"
    ):
        return result
    if document["eliminations"].get("status") != "available":
        result["reason"] = "Verified elimination events are required"
        return result
    deaths = collections.Counter(event["victim"] for event in kills)
    if any(deaths[pid] != person["deaths"] for pid, person in players.items()):
        result["reason"] = (
            "All victim deaths must reconcile before life boundaries can be established"
        )
        return result
    # Equal-time damage is accounted before a death; each death starts a fresh life ledger.
    timeline = [(e["time"], 0, i, e) for i, e in enumerate(damage["events"])] + [
        (e["time"] + DEATH_TIMESTAMP_TOLERANCE, 1, i, e) for i, e in enumerate(kills)
    ]
    ledger = collections.defaultdict(lambda: collections.defaultdict(float))
    started = collections.defaultdict(float)
    counts = collections.Counter()
    assessed = collections.Counter()
    unknown = 0
    for at, kind, ordinal, event in sorted(timeline, key=lambda x: x[:3]):
        if kind == 0:
            source = event["source"]
            victim = event["target"]
            amount = event["amount"]
            if (
                source not in players
                or victim not in players
                or not math.isfinite(amount)
                or amount < 0
            ):
                raise ValueError("Invalid champion damage event")
            if amount > 0 and players[source]["team"] != players[victim]["team"]:
                ledger[victim][source] += amount
            continue
        at = event["time"]
        victim = event["victim"]
        killer = event.get("killer")
        contributions = ledger.pop(victim, {})
        total = sum(contributions.values())
        killer_damage = contributions.get(killer, 0)
        applicable = (
            killer in players and players[killer]["team"] != players[victim]["team"] and total > 0
        )
        known = applicable
        share = killer_damage / total if known else None
        classified = (
            known
            and any(pid != killer and amount > 0 for pid, amount in contributions.items())
            and share <= threshold
        )
        if known or killer in players and not applicable:
            assessed[killer] += 1
        elif applicable:
            unknown += 1
        if classified:
            counts[killer] += 1
        result["events"].append(
            {
                "time": at,
                "killer": killer,
                "victim": victim,
                "lifeStart": started[victim],
                "killerDamage": killer_damage,
                "championDamage": total,
                "killerShare": share,
                "classification": "not-applicable"
                if not applicable
                else "ks"
                if classified
                else "not-ks"
                if known
                else "unknown",
                "contributions": [
                    {"participantId": pid, "damage": amount, "share": amount / total}
                    for pid, amount in sorted(
                        contributions.items(), key=lambda x: x[1], reverse=True
                    )
                ],
            }
        )
        started[victim] = at
    result.update(
        status="partial" if unknown else "available",
        reason=f"{unknown} eliminations lack attributable damage" if unknown else None,
        players=[
            {"participantId": pid, "ks": counts[pid], "assessedKills": assessed[pid]}
            for pid in players
        ],
    )
    return result
