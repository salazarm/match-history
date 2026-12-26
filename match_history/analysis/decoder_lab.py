"""Local review questions and leave-one-match-out evidence, isolated from published stats."""

from collections import defaultdict

from match_history.replay.replay_augment_trackers import (
    AUGMENT_CATALOG,
    PANDORA_IDS,
    TRANSMUTE_RULES,
)

GENERATORS = PANDORA_IDS | TRANSMUTE_RULES.keys()
BURNS = {6653: "Liandry's Torment", 2503: "Blackfire Torch"}


def artifact(doc, pairs):
    summary = doc["summary"]
    analysis = doc.get("analysis", {})
    provenance = (analysis.get("augmentTrackers") or {}).get("provenance", {})
    details = {p["id"]: p for p in summary.get("details", {}).get("players", [])}
    people = []
    for player in summary["participants"]:
        pid = player["id"]
        row = details.get(pid, {})
        picks = list(dict.fromkeys(v for v in row.get("augments", []) if v))
        people.append(
            {
                "id": pid,
                "champion": player["champion"],
                "picks": picks,
                "items": [v for v in row.get("items", []) if v],
                "signals": pairs.get(pid, {}),
                "grants": [
                    g
                    for key in ("transmuteGrants", "pandoraGrants", "soulGrants")
                    for g in provenance.get(key, [])
                    if g["participantId"] == pid
                ],
                "replacements": [
                    g
                    for g in provenance.get("augmentReplacements", [])
                    if g["participantId"] == pid
                ],
            }
        )
    casts = (analysis.get("verifiedCasts") or {}).get("events", [])
    damage = doc.get("damage", {})
    own = summary.get("selfParticipantId")
    effects = defaultdict(float)
    incomplete = own in damage.get("validation", {}).get("partialParticipants", [])
    for hit in () if incomplete else damage.get("events", []):
        if hit.get("source") == own and hit.get("relation") == "enemy":
            effects[str(hit.get("effectHash") or "unclassified")] += hit["amount"]
    counters = {
        str(item["itemId"]): [
            metric.get("value")
            for metric in item.get("metrics", [])
            if isinstance(metric.get("value"), (int, float))
        ]
        for p in (analysis.get("itemTrackers") or {}).get("players", [])
        if p["participantId"] == own
        for item in p.get("items", [])
    }
    return {
        "match": doc["matchId"],
        "build": doc["source"]["build"],
        "played": summary.get("playedAt") or "",
        "owner": own,
        "counters": counters,
        "effects": {k: round(v) for k, v in effects.items()},
        "people": people,
        "casts": [
            {
                key: e[key]
                for key in ("id", "ability", "time", "skillshot", "outcome", "hitEventIndices")
                if key in e
            }
            for e in casts
            if e["participantId"] == own and e.get("ability")
        ],
        "coverage": {
            "Damage totals": damage.get("validation", {}).get("status") == "passed",
            "Hits": bool(damage.get("events")),
            "Casts": bool(casts),
            "Projectiles": any(
                "projectileFlightSeconds" in e or "projectileCollision" in e for e in casts
            ),
            "Augment acquisitions": bool(provenance.get("augmentAcquisitions")),
            "Paired effects": bool(pairs),
            "Granted augments": any(p["grants"] for p in people),
            "Item counters": bool((analysis.get("itemTrackers") or {}).get("players")),
        },
    }


def questions(game):
    player = next((p for p in game["people"] if p["id"] == game["owner"]), None)
    if not player:
        return []
    result = []

    def add(key, prompt, kind, priority, **options):
        result.append(
            {
                "key": game["match"] + "/" + str(game["owner"]) + "/" + key,
                "match": game["match"],
                "champion": player["champion"],
                "build": game["build"],
                "played": game["played"],
                "prompt": prompt,
                "kind": kind,
                "priority": priority,
                **options,
            }
        )

    picks = player["picks"]
    for marker in picks:
        if marker in TRANSMUTE_RULES:
            rarity, count = TRANSMUTE_RULES[marker]
            known = [g for g in player["grants"] if g.get("grantingAugmentId") == marker]
            if len(known) >= count:
                continue
            name = AUGMENT_CATALOG[str(marker)]["name"]
            add(
                f"grant-{marker}",
                f"What did {name} give you?",
                "grant",
                100,
                rarity=rarity,
                count=count,
                marker=marker,
            )
        if marker in PANDORA_IDS and not player["replacements"] and len(picks) > 1:
            add(
                f"replace-{marker}",
                "Which augment did Pandora’s Box replace?",
                "replace",
                85,
                choices=[v for v in picks if v != marker],
            )
    for item in BURNS.keys() & set(player["items"]):
        add(
            f"burn-{item}",
            f"How much burn damage did {BURNS[item]} show at game end?",
            "number",
            50,
            item=item,
        )
    for cast in reversed(game["casts"]):
        t = int(cast["time"])
        label = f"{cast['ability']} at {t // 60}:{t % 60:02d}"
        if (
            cast.get("skillshot")
            and not cast.get("hitEventIndices")
            and cast.get("outcome") in (None, "unknown")
        ):
            add(
                "hit-" + str(cast["id"]),
                f"Did {label} hit a champion?",
                "yesno",
                65,
                ability=cast["ability"],
                time=cast["time"],
                castId=cast["id"],
            )
            break
    if 2062 in picks and game["casts"]:
        cast = game["casts"][-1]
        t = int(cast["time"])
        add(
            "echo-" + str(cast["id"]),
            f"Did Echo Cast repeat {cast['ability']} at {t // 60}:{t % 60:02d}?",
            "yesno",
            70,
            ability=cast["ability"],
            time=cast["time"],
            castId=cast["id"],
        )
    return result


def valid_answer(q, value):
    if value is None or value == "skip":
        return True
    if q["kind"] == "number":
        return type(value) is int and 0 <= value <= 10000000
    if q["kind"] == "yesno":
        return type(value) is bool
    if (
        not isinstance(value, list)
        or not value
        or not all(type(v) is int for v in value)
        or len(set(value)) != len(value)
    ):
        return False
    if q["kind"] == "replace":
        return set(value) <= set(q["choices"])
    return len(value) == q["count"] and all(
        str(v) in AUGMENT_CATALOG
        and AUGMENT_CATALOG[str(v)].get("rarity")
        in ({q["rarity"]} if q.get("rarity") else {"gold", "silver", "prismatic"})
        for v in value
    )


def fingerprints(games, answers):
    # Each observation is keyed by match, so repeated triggers never inflate support.
    observations = defaultdict(list)
    for game in games:
        for player in game["people"]:
            labels = set(player["picks"])
            if not labels:
                continue
            unresolved = labels & GENERATORS
            for marker in list(unresolved):
                key = f"{game['match']}/{player['id']}/grant-{marker}"
                answer = answers.get(key)
                if isinstance(answer, list):
                    labels.update(answer)
                    unresolved.remove(marker)
            for signature in player["signals"]:
                observations[game["build"], signature].append(
                    (game["match"], player["champion"], labels, bool(unresolved))
                )
    found = []
    for (build, signature), rows in observations.items():
        candidates = set.union(*(r[2] for r in rows)) - GENERATORS
        for augment in candidates:
            positive = {m: c for m, c, labels, _ in rows if augment in labels}
            if len(positive) < 2 or len(set(positive.values())) < 2:
                continue
            conflicts = {
                m for m, _, labels, unknown in rows if not unknown and augment not in labels
            }
            found.append(
                {
                    "build": build,
                    "signal": signature,
                    "augment": augment,
                    "support": len(positive),
                    "conflicts": len(conflicts),
                    "matches": positive,
                    "against": sorted(conflicts),
                }
            )
    return sorted(found, key=lambda f: (f["conflicts"], -f["support"], f["augment"], f["signal"]))


def suggestions(game, q, models):
    if q["kind"] != "grant":
        return []
    actor = next(p for p in game["people"] if p["id"] == game["owner"])
    if len(set(actor["picks"]) & GENERATORS) != 1:
        return []
    candidates = defaultdict(set)
    for model in models:
        if model["build"] != game["build"] or model["signal"] not in actor["signals"]:
            continue
        other = {m: c for m, c in model["matches"].items() if m != game["match"]}
        if len(set(other.values())) < 2 or set(model["against"]) - {game["match"]}:
            continue
        value = model["augment"]
        if value not in actor["picks"] and valid_answer({**q, "count": 1}, [value]):
            candidates[model["signal"]].add(value)
    result = sorted({next(iter(values)) for values in candidates.values() if len(values) == 1})
    return result if len(result) == q["count"] else []


def regression(game, q):
    """Compare saved labels to independent observations, never to their own projection."""
    answer = q["answer"]
    if answer is None or answer == "skip":
        return
    player = next((p for p in game["people"] if p["id"] == game["owner"]), None)
    if not player:
        return
    if q["kind"] == "grant":
        observed = [
            g["augmentId"] for g in player["grants"] if g.get("grantingAugmentId") == q["marker"]
        ]
        if not observed and q.get("suggested"):
            return (
                "Other games agree"
                if set(answer) == set(q["suggested"])
                else "Other games suggest a different reward"
            )
    elif q["kind"] == "replace":
        observed = [r["augmentId"] for r in player["replacements"]]
    elif q["kind"] == "number":
        values = game.get("counters", {}).get(str(q["item"]), [])
        if answer in values:
            return "Matches a recorded item counter"
        if answer > 0:
            candidates = [k for k, value in game.get("effects", {}).items() if value == answer]
            if "unclassified" in candidates:
                return "Matches the unclassified damage total. Item source unverified."
            if candidates:
                return f"Same total as {len(candidates)} damage effect(s). Attribution unverified."
        return "Waiting for a matching damage counter"
    else:
        cast = next(
            (
                c
                for c in game["casts"]
                if c["id"] == q.get("castId")
                and c["ability"] == q["ability"]
                and abs(c["time"] - q["time"]) < 0.01
            ),
            None,
        )
        if cast and "/hit-" in q["key"]:
            if cast.get("hitEventIndices"):
                return "Replay agrees" if answer else "Replay disagrees"
            if cast.get("outcome") in ("missed", "non-champion"):
                return "Replay disagrees" if answer else "Replay agrees"
        return "Awaiting independent cast evidence"
    if observed:
        return "Replay agrees" if set(answer) == set(observed) else "Replay disagrees"
    return "Awaiting independent replay evidence"


def item_matches(games, answers):
    """Fit burn candidates only to independent, positive end-of-game tooltip labels."""
    groups = defaultdict(list)
    for game in games:
        if not game.get("effects"):
            continue
        for item in BURNS:
            answer = answers.get(f"{game['match']}/{game['owner']}/burn-{item}")
            if type(answer) is int and answer > 0:
                groups[game["build"], item].append((game, answer))
    models = []
    for (build, item), rows in groups.items():
        signals = {
            key
            for game, answer in rows
            for key, total in game["effects"].items()
            if key != "unclassified" and total == answer
        }
        for signal in signals:
            matches = {
                game["match"]: next(
                    p["champion"] for p in game["people"] if p["id"] == game["owner"]
                )
                for game, answer in rows
                if game["effects"].get(signal) == answer
            }
            if len(set(matches.values())) < 2:
                continue
            against = [
                game["match"] for game, answer in rows if game["effects"].get(signal) != answer
            ]
            models.append(
                {
                    "build": build,
                    "signal": "damage:" + signal,
                    "item": item,
                    "name": BURNS[item],
                    "support": len(matches),
                    "conflicts": len(against),
                    "matches": matches,
                    "against": against,
                }
            )
    return models


def report(games, state):
    answers = state.get("answers", {})
    models = fingerprints(games, answers)
    items = item_matches(games, answers)
    coverage = defaultdict(lambda: defaultdict(int))
    inbox = []
    predictions = defaultdict(list)
    for game in games:
        group = coverage[game["build"]]
        group["Games"] += 1
        for key, seen in game["coverage"].items():
            group[key] += int(seen)
        for q in questions(game):
            suggested = suggestions(game, q, models)
            answer = answers.get(q["key"])
            confirmed = isinstance(answer, list) and q["kind"] == "grant"
            reliable = bool(suggested) and all(
                any(
                    model["build"] == game["build"]
                    and model["augment"] == value
                    and not model["conflicts"]
                    and len(set(model["matches"]) - {game["match"]}) >= 3
                    and model["signal"]
                    in next(p for p in game["people"] if p["id"] == game["owner"])["signals"]
                    for model in models
                )
                for value in suggested
            )
            resolved_counter = False
            if q["kind"] == "number":
                supported = [
                    m
                    for m in items
                    if m["build"] == game["build"]
                    and m["item"] == q["item"]
                    and not m["conflicts"]
                    and len(set(m["matches"]) - {game["match"]}) >= 3
                    and m["signal"].removeprefix("damage:") in game.get("effects", {})
                ]
                resolved_counter = len(supported) == 1
            if confirmed or reliable:
                predictions[game["match"]].append(
                    {
                        "participantId": game["owner"],
                        "marker": q["marker"],
                        "ids": answer if confirmed else suggested,
                        "source": "confirmed" if confirmed else "inferred",
                    }
                )
            inbox.append(
                {
                    **q,
                    "answer": answer,
                    "suggested": suggested,
                    "dismissed": reliable
                    or resolved_counter
                    or game["match"] in state.get("dismissed", []),
                    "priority": q["priority"] - int(bool(suggested)) * 20,
                }
            )
    # Keep earlier labels available when an improved decoder resolves a past question.
    current = {q["key"] for q in inbox}
    for key, q in state.get("saved", {}).items():
        if key not in current and key in answers:
            inbox.append({**q, "answer": answers[key], "suggested": [], "dismissed": True})
    by_match = {g["match"]: g for g in games}
    for q in inbox:
        game = by_match.get(q["match"])
        if game and (check := regression(game, q)):
            q["check"] = check
    inbox.sort(key=lambda q: (q["played"], q["priority"]), reverse=True)
    return {
        "enabled": state.get("enabled", True),
        "questions": inbox,
        "coverage": dict(coverage),
        "models": models,
        "items": items,
        "predictions": dict(predictions),
        "reviewed": len(answers),
    }
