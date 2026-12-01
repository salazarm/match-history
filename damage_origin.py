"""Damage origin classification from exact-build spell-effect hashes.

Kinds describe the effect that produced a damage instance, not the number of
casts or attack commands. Unrecognized effects retain their unknown category.
"""

import hashlib
import json
from pathlib import Path

PROFILE_PATH = Path(__file__).parent / "assets/damage-origin-16.23.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf8"))
REVISION = hashlib.sha256(Path(__file__).read_bytes() + PROFILE_PATH.read_bytes()).hexdigest()[:16]


def classify(packet, champion, build):
    if build not in PROFILE["builds"]:
        return {"instanceKind": "unknown"}
    field = next((f for f in packet.get("fields", []) if f["offset"] == 44), None)
    if field is None:
        return {"instanceKind": "unknown"}
    effect = field.get("value")
    if effect is None and field.get("category") == "constant":
        effect = PROFILE["hashField"]["constants"].get(str(field["selector"]))
    match = PROFILE["champions"].get(champion, {}).get(str(effect))
    result = {"instanceKind": match["kind"] if match else "unknown"}
    if effect is not None:
        result["effectHash"] = effect
    if match:
        result["effectName"] = match["name"]
    return result
