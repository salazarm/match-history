"""Damage origin classification from exact-build spell-effect hashes.

Kinds describe the effect that produced a damage instance, not the number of
casts or attack commands. Unrecognized effects retain their unknown category.
"""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from match_history.analysis.augment_stat_bonuses import PANDORA_IDS
from match_history.runtime_paths import APP_ROOT

PROFILE_PATH = APP_ROOT / "assets/damage-origin-16.23.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf8"))
REVISION = hashlib.sha256(Path(__file__).read_bytes() + PROFILE_PATH.read_bytes()).hexdigest()[:16]

# Replay effects whose script names also occur in the installed champion assets.
# The attack variants include the base attack, so keep them out of spell totals.
REVIEWED_EFFECTS = {
    ("Akshan", 0x03A24FBB): ("spell", "AkshanEAttack"),
    ("Akshan", 0x05282F6B): ("attack", "AkshanPassiveAttack"),
    ("Ashe", 0x07E3395B): ("attack", "AsheQAttack"),
    ("Ashe", 0x085D955B): ("spell", "VolleyAttack"),
    ("Ashe", 0x0B77D974): ("attack", "AsheQAttackNoOnHit"),
    ("Blitzcrank", 0x0743605B): ("attack", "PowerFistAttack"),
    ("Chogath", 0x04D62BEB): ("attack", "ChogathEAttack"),
    ("Darius", 0x0BC47A0B): ("attack", "DariusNoxianTacticsONHAttack"),
    ("Draven", 0x0AD2AB24): ("attack", "DravenSpinningAttackCrit"),
    ("Ekko", 0x0BE785CB): ("attack", "EkkoEAttack"),
    ("Fiddlesticks", 0x000C9222): ("spell", "FiddleSticksQMissileFear"),
    ("Fiddlesticks", 0x06553001): ("spell", "FiddleSticksQ"),
    ("Fiddlesticks", 0x06553002): ("spell", "FiddleSticksR"),
    ("Fiddlesticks", 0x06553007): ("spell", "FiddleSticksW"),
    ("Fiddlesticks", 0x06553035): ("spell", "FiddleSticksE"),
    ("Fiddlesticks", 0x0D2C6B82): ("spell", "FiddleSticksQMissileNoFear"),
    ("Garen", 0x01532BCB): ("attack", "GarenQAttack"),
    ("Graves", 0x07DA2DC4): ("attack", "GravesBasicAttackSpread"),
    ("JarvanIV", 0x06EFF08B): ("attack", "JarvanIVMartialCadenceAttack"),
    ("Jhin", 0x0D71D70B): ("attack", "JhinPassiveAttack"),
    ("Kayle", 0x0C92A52B): ("attack", "KayleEAttack"),
    ("KogMaw", 0x0801CF4B): ("attack", "KogMawBioArcaneBarrageAttack"),
    ("Leona", 0x07119C6B): ("attack", "LeonaShieldOfDaybreakAttack"),
    ("Lucian", 0x0EB8DF7B): ("attack", "LucianPassiveAttack"),
    ("Malphite", 0x0737276B): ("attack", "ObduracyAttack"),
    ("MonkeyKing", 0x0B1E066B): ("attack", "MonkeyKingQAttack"),
    ("Nautilus", 0x0563EADB): ("attack", "NautilusRavageStrikeAttack"),
    ("Pantheon", 0x06ABED8B): ("attack", "PantheonWEmpoweredAttack"),
    ("Seraphine", 0x05685F1B): ("attack", "SeraphinePassiveAttack"),
    ("Shen", 0x07F24BCB): ("attack", "ShenQAttack"),
    ("Sivir", 0x0A2B770B): ("attack", "SivirWAttack"),
    ("Sivir", 0x0BBDD385): ("attack", "SivirWAttackBounce"),
    ("Smolder", 0x0FE90CBB): ("spell", "SmolderEAttack"),
    ("Skarner", 0x06BD8C5B): ("attack", "SkarnerQClawAttack"),
    ("Sona", 0x0AA7409B): ("attack", "SonaEPassiveAttack"),
    ("Sona", 0x0AA74FBB): ("attack", "SonaWPassiveAttack"),
    ("Sona", 0x0AA74FDB): ("attack", "SonaQPassiveAttack"),
    ("TwistedFate", 0x02313F6B): ("attack", "RedCardAttack"),
    ("TwistedFate", 0x0930398B): ("attack", "BlueCardAttack"),
    ("TwistedFate", 0x0CA139FB): ("attack", "GoldCardAttack"),
    ("Twitch", 0x0FD95D6B): ("attack", "TwitchSprayAndPrayAttack"),
    ("Varus", 0x032FA7AB): ("attack", "VarusWBasicAttack"),
    ("Vayne", 0x001DAF2B): ("attack", "VayneTumbleUltAttack"),
    ("Vayne", 0x07430EFB): ("attack", "VayneTumbleAttack"),
    ("Viego", 0x0BF2A0DB): ("attack", "ViegoQDoubleAttack"),
}
MARK_GRANT_AUGMENTS = {1329, 1334, 1342, 1392, 2088}
MARK_SLOT = 32
MARK_DAMAGE_HASH = 0x010EE3CC
SUMMONER_EFFECTS = {
    MARK_DAMAGE_HASH: (MARK_SLOT, "SummonerSnowball"),
    0x06364F24: (14, "SummonerDot"),
}


def reviewed_origin(champion, effect):
    match = REVIEWED_EFFECTS.get((champion, effect))
    if match:
        kind, name = match
        return {"instanceKind": kind, "effectName": name}
    return {}


def mark_windows(document):
    players = (document["summary"].get("details") or {}).get("players", ())
    loadout = {player["id"] for player in players if MARK_SLOT in (player.get("spells") or ())}
    windows = {owner: [(0, float("inf"))] for owner in loadout}
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    changes = defaultdict(set)
    for row in provenance.get("augmentAcquisitions", ()):
        owner, time, augment = row["participantId"], row["firstObservedAt"], row["augmentId"]
        if owner not in loadout and (augment in MARK_GRANT_AUGMENTS or augment in PANDORA_IDS):
            changes[owner].add((time, augment in PANDORA_IDS))
    for owner, entries in changes.items():
        start = None
        for time, reset in sorted(entries):
            if reset and start is not None:
                if start < time:
                    windows.setdefault(owner, []).append((start, time))
                start = None
            elif not reset and start is None:
                start = time
        if start is not None:
            windows.setdefault(owner, []).append((start, float("inf")))
    return windows


def refresh_cached_origins(document):
    damage = document["damage"]
    if (
        document["source"].get("build") not in PROFILE["builds"]
        or damage.get("validation", {}).get("status") != "passed"
    ):
        return document
    roster = {p["id"]: p["champion"] for p in document["summary"]["participants"]}
    spell_slots = {
        p["id"]: set(p.get("spells") or ())
        for p in (document["summary"].get("details") or {}).get("players", ())
    }
    mark_grants = mark_windows(document)
    events = []
    for event in damage["events"]:
        if event.get("instanceKind", "unknown") == "unknown":
            source, effect = event["source"], event.get("effectHash")
            current = reviewed_origin(roster.get(source), effect)
            summoner = SUMMONER_EFFECTS.get(effect)
            if summoner and (
                summoner[0] in spell_slots.get(source, ())
                or (
                    effect == MARK_DAMAGE_HASH
                    and any(
                        start <= event["time"] < end for start, end in mark_grants.get(source, ())
                    )
                )
            ):
                current = {"instanceKind": "spell", "effectName": summoner[1]}
            if current:
                event = {**event, **current}
        events.append(event)
    return {**document, "damage": {**damage, "events": events}}


def classify(packet, champion, build):
    if build not in PROFILE["builds"]:
        return {"instanceKind": "unknown"}
    field = next((f for f in packet.get("fields", []) if f["offset"] == 44), None)
    if field is None:
        return {"instanceKind": "unknown"}
    effect = field.get("value")
    if effect is None and field.get("category") == "constant":
        effect = PROFILE["hashField"]["constants"].get(str(field["selector"]))
    return classify_effect(champion, effect)


def classify_effect(champion, effect):
    match = PROFILE["champions"].get(champion, {}).get(str(effect))
    result = {"instanceKind": match["kind"] if match else "unknown"}
    if effect is not None:
        result["effectHash"] = effect
    if match:
        result["effectName"] = match["name"]
    else:
        result.update(reviewed_origin(champion, effect))
    return result
