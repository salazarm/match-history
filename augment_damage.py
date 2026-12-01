"""Conservative damage-through-augment observations from verified replay effects.

An effect association is not a measurement of extra damage caused by the augment.
"""

import hashlib
import json
import math
from pathlib import Path

PROFILE_PATH = Path(__file__).parent / "assets/augment-damage-effects-16.23.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
REVISION = hashlib.sha256(Path(__file__).read_bytes() + PROFILE_PATH.read_bytes()).hexdigest()[:16]


def analyze_augment_damage(document):
    build = document["source"].get("build")
    supported = build in PROFILE["builds"]
    damage = document.get("damage", {})
    verified = (
        damage.get("status") == "available"
        and damage.get("validation", {}).get("status") == "passed"
    )
    people = {player["id"]: player for player in document["summary"]["participants"]}
    details = {
        player["id"]: player for player in document["summary"].get("details", {}).get("players", [])
    }
    selected = {
        identity: set(
            value
            for value in details.get(identity, {}).get("augments", [])
            if type(value) is int and value > 0
        )
        for identity in people
    }
    mapped = {row["augmentId"] for rows in PROFILE["effects"].values() for row in rows}
    observations = {
        identity: {augment: [] for augment in augments} for identity, augments in selected.items()
    }
    if supported and verified:
        for event in damage.get("events", []):
            source = event["source"]
            target = event["target"]
            amount = event["amount"]
            if (
                source not in people
                or target not in people
                or people[source]["team"] == people[target]["team"]
            ):
                continue
            if not math.isfinite(amount) or amount <= 0:
                continue
            effect = event.get("effectHash")
            if type(effect) is not int:
                continue
            effect_key = str(effect)
            if people[source]["champion"] in PROFILE.get("blockedChampionHashes", {}).get(
                effect_key, []
            ):
                continue
            candidates = {
                row["augmentId"]
                for row in PROFILE["effects"].get(effect_key, [])
                if row["augmentId"] in selected[source]
            }
            if len(candidates) != 1:
                continue
            augment = next(iter(candidates))
            observations[source][augment].append((amount, effect))
    players = []
    for identity, augments in selected.items():
        rows = []
        for augment in sorted(augments):
            hits = observations[identity][augment]
            if not supported:
                status = "unsupported-build"
                reason = "Augment effect identities have not been verified for this replay build."
            elif not verified:
                status = "events-unavailable"
                reason = "Verified individual damage events are unavailable for this replay."
            elif augment not in mapped:
                status = "unmapped"
                reason = "No unambiguous dedicated effect mapping is available. Shared item effects and stat amplification are excluded."
            elif hits:
                status = "observed"
                reason = "Damage through augment-associated effects, including modifiers on those hits. This is not extra damage caused by the augment."
            else:
                status = "not-observed"
                reason = "No matching positive damage event was observed. This does not establish zero damage; indirect bonuses are not reconstructed."
            rows.append(
                {
                    "augmentId": augment,
                    "damage": math.fsum(amount for amount, _ in hits) if hits else None,
                    "instances": len(hits),
                    "method": "reconstructed",
                    "metric": "associated",
                    "status": status,
                    "effectHashes": sorted({effect for _, effect in hits}),
                    "reason": reason,
                }
            )
        players.append({"participantId": identity, "augments": rows})
    return {
        "schema": "league-augment-damage/v1",
        "revision": REVISION,
        "status": "partial" if supported and verified else "unavailable",
        "scope": "enemy-champions",
        "players": players,
        "provenance": {
            "source": "rofl-effect-events",
            "profileSchema": PROFILE["schema"],
            "build": build,
            "effectField": "effectHash",
            "mappingMethod": PROFILE["mappingMethod"],
            "coverage": "Positive damage events with a unique selected-augment association. No builtin counters, stat/haste benefits, amplification estimates, minion damage or monster damage.",
            "metricMeaning": PROFILE["metricMeaning"],
        },
    }
