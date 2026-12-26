"""Resolve local Mayhem card observations against the player's recorded choices."""

import json
import re

from match_history.replay.replay_augment_trackers import AUGMENT_CATALOG


def _key(name):
    return re.sub("[^a-z0-9]", "", name.lower())


def confirmed_choices(root, document, participant):
    match_id = document["matchId"]
    if not re.fullmatch(r"[A-Z0-9]+_[0-9]+", match_id):
        return []
    path = root / "cache/offers" / (match_id + ".json")
    try:
        if path.stat().st_size > 65536:
            return []
        rows = json.loads(path.read_bytes())
    except OSError, ValueError:
        return []
    if not isinstance(rows, list):
        return []
    players = (document["summary"].get("details") or {}).get("players", [])
    selected = next((p.get("augments", []) for p in players if p["id"] == participant), [])
    owned = {
        _key(AUGMENT_CATALOG[str(i)]["name"]): i for i in selected if str(i) in AUGMENT_CATALOG
    }
    catalog = {}
    for raw_id, entry in AUGMENT_CATALOG.items():
        name = _key(entry["name"])
        if name not in catalog or int(raw_id) >= 1000:
            catalog[name] = int(raw_id)
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cards, replaced = row.get("cards"), row.get("rerolled", [])
        if not isinstance(cards, list) or len(cards) != 3 or not isinstance(replaced, list):
            continue
        if not all(isinstance(n, str) and _key(n) in catalog for n in cards + replaced):
            continue
        keys = [_key(n) for n in cards]
        if len(set(keys)) != 3:
            continue
        picked = row.get("picked")
        candidates = [
            k
            for k in keys
            if k in owned and (picked is None or (isinstance(picked, str) and _key(picked) == k))
        ]
        if len(candidates) != 1:
            continue
        choice = candidates[0]
        result.append(
            {
                "picked": owned[choice],
                "passed": [catalog[k] for k in keys if k != choice],
                "rerolled": [catalog[_key(n)] for n in replaced],
            }
        )
    return [r for r in result if sum(x["picked"] == r["picked"] for x in result) == 1]
