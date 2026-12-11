"""Exact-build observed bonus defenses from native hero replication."""

import hashlib
import json
import math
import struct
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from match_history.replay.packets import packet693_16_24, packet1268_16_24
from match_history.runtime_paths import APP_ROOT

ASSET = APP_ROOT / "assets/replay-attributes-16.23.json"
P = json.loads(ASSET.read_text(encoding="utf8"))
REVISION = hashlib.sha256(
    Path(__file__).read_bytes() + ASSET.read_bytes() + Path(packet693_16_24.__file__).read_bytes()
).hexdigest()[:20]


def _var(b, c, m):
    v = 0
    for shift in range(0, 35, 7):
        if c >= len(b):
            raise ValueError("truncated attribute scalar")
        p = m[b[c]]
        c += 1
        v |= (p & 127) << shift
        if p < 128:
            if v > 0xFFFFFFFF:
                raise ValueError("attribute overflow")
            return v, c
    raise ValueError("overlong attribute scalar")


def decode_attribute_packet(b):
    if len(b) < 2:
        raise ValueError("truncated attribute header")
    h, j = b[:2]
    c = 2
    if (h >> 1) & 7 >= 4:
        c += 4
    if c > len(b):
        raise ValueError("truncated attribute float")
    out = bytearray()
    if not h & 1:
        n, c = _var(b, c, P["blobBytes"])
        if n > len(b) - c:
            raise ValueError("invalid attribute vector")
        out = bytearray(n)
        a = 0
        z = n - 1
        while a <= z:
            out[a] = P["blobBytes"][b[c]]
            c += 1
            if a != z:
                out[z] = P["blobBytes"][b[c]]
                c += 1
            a += 1
            z -= 1
    selector = (h >> 7) + 2 * (j & 3)
    if selector in (1, 2, 4, 7):
        c += 1
    tail = (h >> 4) & 7
    helper = {0: "0x1011193e0", 4: "0x101119500", 5: "0x101119620", 6: "0x101119740"}.get(tail)
    if helper:
        _, c = _var(b, c, P["readers"][helper])
    if c != len(b):
        raise ValueError("attribute trailing or truncated bytes")
    return bytes(out)


def _replication_groups(b, entities):
    c = 0
    while c < len(b):
        if c + 5 > len(b):
            raise ValueError("truncated replication record")
        mask = b[c]
        entity = struct.unpack_from("<I", b, c + 1)[0]
        c += 5
        if mask & 128:
            raise ValueError("unsupported sparse wrapper")
        for group in (1, 2, 4, 8, 16, 32, 64):
            if not mask & group:
                continue
            if c + 5 > len(b):
                raise ValueError("truncated replication group")
            fields, n = struct.unpack_from("<IB", b, c)
            c += 5
            end = c + n
            if end > len(b):
                raise ValueError("invalid replication group length")
            if entity in entities:
                yield entities[entity], group, fields, b[c:end]
            c = end


def _replication_float(b, cursor):
    if cursor >= len(b):
        raise ValueError("truncated replicated scalar")
    if b[cursor] == 255:
        return 0.0, cursor + 1
    cursor += b[cursor] == 254
    if cursor + 4 > len(b):
        raise ValueError("truncated replicated float")
    value = struct.unpack_from("<f", b, cursor)[0]
    if not math.isfinite(value):
        raise ValueError("nonfinite replicated float")
    return value, cursor + 4


def _bonus_records(b, entities):
    out = []
    for participant, group, fields, payload in _replication_groups(b, entities):
        if group != 8:
            continue
        vals = {}
        cursor = 0
        for bit in range(5):
            if fields >> bit & 1:
                value, cursor = _replication_float(payload, cursor)
                if bit in (3, 4):
                    vals["bonusArmor" if bit == 3 else "bonusMagicResistance"] = value
        if vals:
            out.append({"participantId": participant, **vals})
    return out


COMBAT_GROUP_4 = {
    3: "armor",
    5: "attackSpeed",
    7: "baseAttackDamage",
    8: "criticalStrikeChance",
    12: "unscaledAbilityPower",
    13: "flatMagicPen",
    15: "bonusAttackDamage",
    19: "armorRemaining",
    21: "lifesteal",
    22: "abilityPowerMultiplierBonus",
    23: "magicResistanceRemaining",
    25: "attackDamageMultiplierBonus",
    29: "magicResistance",
}
COMBAT_GROUP_8 = {
    0: "abilityHaste",
    3: "bonusArmor",
    4: "bonusMagicResistance",
    22: "lethality",
}


def _combat_fields(group, fields, data, *, include_current_health=False):
    if group == 32 and fields & (11 if include_current_health else 10):
        cursor = 0
        for bit in range(4):
            if fields >> bit & 1:
                value, cursor = _replication_float(data, cursor)
                if bit == 0 and include_current_health:
                    yield "currentHealth", value if value >= 0 else None
                elif bit == 1:
                    yield "maxHealth", value if math.isfinite(value) and value > 0 else None
                elif bit == 3:
                    yield "shield", value if math.isfinite(value) and value >= 0 else None
    if group == 4 and (wanted := [bit for bit in COMBAT_GROUP_4 if fields >> bit & 1]):
        cursor = 0
        for bit in range(3):
            if fields >> bit & 1:
                for _ in range(5):
                    byte = data[cursor]
                    cursor += 1
                    if byte < 128:
                        break
                else:
                    raise ValueError("overlong combat attribute prefix")
        for bit in range(3, wanted[-1] + 1):
            if fields >> bit & 1:
                value, cursor = _replication_float(data, cursor)
                if bit in COMBAT_GROUP_4:
                    valid = (bit != 5 or value > 0) and (bit != 19 or 0 <= value <= 1)
                    yield COMBAT_GROUP_4[bit], value if valid else None
    if group == 8 and (wanted := [bit for bit in COMBAT_GROUP_8 if fields >> bit & 1]):
        cursor = 0
        for bit in range(wanted[-1] + 1):
            if fields >> bit & 1:
                value, cursor = _replication_float(data, cursor)
                if bit in COMBAT_GROUP_8:
                    yield COMBAT_GROUP_8[bit], value if bit != 22 or value >= 0 else None


def combat_observations(packets, entities, *, include_current_health=False):
    observations = defaultdict(list)
    health_fields = ((1, "maxHealth"), (3, "shield"))
    if include_current_health:
        health_fields = ((0, "currentHealth"), *health_fields)
    for time, payload in packets:
        try:
            groups = list(_replication_groups(decode_attribute_packet(payload), entities))
        except ValueError, struct.error:
            for participant in entities.values():
                for field in (
                    *(field for _, field in health_fields),
                    *COMBAT_GROUP_8.values(),
                    *COMBAT_GROUP_4.values(),
                ):
                    observations[participant, field].append((time, None))
            continue
        for participant, group, fields, data in groups:
            if group == 32 and fields & (1 << 16):
                cursor = 0
                try:
                    for bit in range(17):
                        if fields >> bit & 1:
                            mana, cursor = _replication_float(data, cursor)
                except ValueError:
                    mana = 0
                observations[participant, "maxMana"].append((time, mana if mana > 0 else None))
            try:
                for field, value in _combat_fields(
                    group, fields, data, include_current_health=include_current_health
                ):
                    observations[participant, field].append((time, value))
            except ValueError, IndexError, struct.error:
                for bit, field in {
                    4: COMBAT_GROUP_4.items(),
                    8: COMBAT_GROUP_8.items(),
                    32: health_fields,
                }.get(group, ()):
                    if fields >> bit & 1:
                        observations[participant, field].append((time, None))
    result = {}
    for key, readings in observations.items():
        stable = []
        for time, group in groupby(
            sorted(readings, key=lambda row: row[0]), key=lambda row: row[0]
        ):
            values = {value for _, value in group}
            stable.append((time, values.pop() if len(values) == 1 else None))
        result[key] = stable
    return result


def stable_attribute(combat, owner, field, time):
    rows = combat.get((owner, field), ())
    left = bisect_left(rows, time, key=lambda row: row[0]) - 1
    right = bisect_right(rows, time, key=lambda row: row[0])
    if left < 0 or right >= len(rows) or rows[right][0] - rows[left][0] > 65:
        return None
    value = rows[left][1]
    return value if all(other == value for _, other in rows[left + 1 : right + 1]) else None


def analyze_attributes(path, build, *, entities, blocks=None):
    from match_history.replay.adapters import iter_blocks

    modern = build in packet1268_16_24.BUILDS
    supported = modern or build in P["builds"]
    opcode = packet693_16_24.PACKET_ID if modern else P["packetId"]
    observations = []
    packets = []
    counts = {"packets": 0, "decoded": 0, "failed": 0}
    if supported:
        source = iter_blocks(path, True) if blocks is None else blocks
        for _kind, _chunk, time, packet_id, _sender, payload in source:
            if packet_id != opcode or (modern and _kind != 1):
                continue
            counts["packets"] += 1
            try:
                if modern:
                    frames = []
                    for candidate in packet693_16_24.frame_candidates(payload):
                        try:
                            list(_replication_groups(candidate, entities))
                            frames.append(candidate)
                        except ValueError, struct.error:
                            continue
                    if len(frames) != 1:
                        raise ValueError("Missing or ambiguous 16.24 replication frame")
                    body = frames[0]
                else:
                    body = decode_attribute_packet(payload)
                records = _bonus_records(body, entities)
            except ValueError, struct.error:
                counts["failed"] += 1
                if math.isfinite(time) and time >= 0:
                    packets.append((time, counts["packets"], None))
                continue
            counts["decoded"] += 1
            updates = {}
            for record in records:
                participant = record.pop("participantId")
                updates.setdefault(participant, {}).update(record)
            if updates and math.isfinite(time) and time >= 0:
                packets.append((time, counts["packets"], updates))
    state = {}
    for time, _index, updates in sorted(packets, key=lambda row: (row[0], row[1])):
        if updates is None:
            state.clear()
            continue
        for participant, values in updates.items():
            current = state.setdefault(participant, {})
            current.update(values)
            if "bonusArmor" in current and "bonusMagicResistance" in current:
                observations.append(
                    {"time": time, "participantId": participant, "values": dict(current)}
                )
    return {
        "schema": "league-native-attributes/v1",
        "revision": REVISION,
        "status": "partial" if observations else "unavailable",
        "observations": observations,
        "provenance": {
            "source": "recorded-hero-replication",
            "build": build,
            "supported": supported,
            "packetCounts": counts,
            "participantBinding": "caller-verified-entity-roster",
            "observationPolicy": "Chronological absolute pairs after each complete packet; missing initial fields are not zero.",
        },
    }
