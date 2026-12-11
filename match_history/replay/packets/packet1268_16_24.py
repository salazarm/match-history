"""Champion damage packets observed in the two supported 16.24 replay builds."""

import struct
from collections.abc import Iterable

BUILDS = frozenset({"16.24.845.1217", "16.24.846.9498"})
PACKET_ID = 1268
ROSTER_IDS = (83, 967)

DAMAGE_BYTES = bytes.fromhex(
    "d5d45554d1d05150c7c64746c3c24342c5c44544c1c04140cfce4f4ecbca4b4a"
    "cdcc4d4cc9c84948bfbe3f3ebbba3b3abdbc3d3cb9b83938d7d65756d3d25352"
    "34b5b43130b1b02726a7a62322a3a22524a5a42120a1a02f2eafae2b2aabaa2d"
    "2cadac2928a9a81f1e9f9e1b1a9b9a1d1c9d9c191899983736b7b63332b3b235"
    "f47574f1f07170e7e66766e3e26362e5e46564e1e06160efee6f6eebea6b6aed"
    "ec6d6ce9e86968dfde5f5edbda5b5adddc5d5cd9d85958f7f67776f3f27372f5"
    "14959411109190070687860302838205048584010081800f0e8f8e0b0a8b8a0d"
    "0c8d8c09088988fffe7f7efbfa7b7afdfc7d7cf9f87978171697961312939215"
)


def amount_selector(payload):
    return payload[2] >> 6 | (payload[3] & 1) << 2


def has_amount(payload):
    """Whether the amount is an explicit float in the packet tail."""
    return len(payload) >= 4 and amount_selector(payload) in (2, 4, 5, 6)


_SOURCE_BYTES = bytes.fromhex("20262725343a3b393c222321a8aeafad90969795a4aaaba9ac92")
SOURCES = {wire: 0x40000034 + index for index, wire in enumerate(_SOURCE_BYTES)}


def _effect_byte(wire):
    shifted = (wire + 16) & 255
    rotated = (shifted >> 2) | ((shifted & 3) << 6)
    return ((rotated ^ 167) - 120) & 255


_EFFECT_BYTES = bytes(map(_effect_byte, range(256)))


def effect_hash(suffix, selector):
    """Read a complete effect varint before the remaining damage fields."""
    value = 0
    for offset, byte in enumerate(suffix[:5].translate(_EFFECT_BYTES)):
        value |= (byte & 127) << (7 * offset)
        if byte < 128:
            remaining = len(suffix) - offset - 1
            expected = (1,) if selector in (1, 7) else (5, 6, 9, 10)
            if remaining in expected and value <= 0xFFFFFFFF and (offset == 0 or byte):
                return value
            break
    return None


def target_token(entity):
    value = entity ^ 0x40000000
    data = bytearray()
    while value >= 128:
        data.append((0xEB - ((value & 127) | 128)) & 255)
        value >>= 7
    data.append(0xEB - value)
    return bytes(data)


def read_amount(payload):
    (amount,) = struct.unpack(">f", payload[-4:].translate(DAMAGE_BYTES))
    return amount


def champion_damage(packets: Iterable, identities, teams):
    """Read champion damage so the caller can reconcile it with the scoreboard."""
    tokens = {entity: target_token(entity) for entity in identities}
    for time, entity, payload in packets:
        if entity not in tokens or len(payload) < 6:
            continue
        selector = amount_selector(payload)
        if selector not in (1, 2, 4, 5, 6, 7):
            continue
        token = tokens[entity]
        if selector in (1, 7):
            amount = 2.0 if selector == 1 else 1.0
            offsets = (5,)
        else:
            amount = read_amount(payload)
            # The marked form carries two or three bytes before the source.
            shifted = (payload[0] >> 3) & 7 == 3 and payload[-5] == 0x4C
            offsets = (7, 8) if shifted else (5,)
        candidates = []
        for offset in offsets:
            start = offset + len(token)
            if not payload.startswith(token, offset):
                continue
            if offsets == (7, 8) and len(payload) - start not in (10, 14):
                continue
            if selector not in (1, 7) and len(payload) - start < 4:
                continue
            source_entity = SOURCES.get(payload[offset - 1])
            if source_entity in identities:
                candidates.append((identities[source_entity], start))
        if len(candidates) != 1:
            continue
        source, effect_start = candidates[0]
        target = identities[entity]
        if teams[source] == teams[target]:
            continue
        if not 0 <= amount < 10000:
            raise ValueError("Invalid 16.24 champion damage")
        effect = effect_hash(payload[effect_start:], selector)
        yield {
            "time": time,
            "source": source,
            "target": target,
            "amount": amount,
            "relation": "enemy",
            **({"effectHash": effect} if effect is not None else {}),
        }
