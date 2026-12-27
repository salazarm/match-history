"""Recorded 16.24 tooltip variables and live buff identities.

The three owner fields use different encodings. Slot aliases were paired by
simultaneous self-buff and tooltip births, and floats checked against the
independent champion damage stream. Unknown slots have no counter binding.
"""

import math
import struct

from match_history.replay.packets.packet1268_16_24 import ROSTER_IDS

# A damage-only decoder update must not opt a new build into these layouts.
BUILDS = frozenset({"16.24.845.1217", "16.24.846.9498"})
BASE = 0x40000034
SOURCES = bytes.fromhex("6fe424a464e626a666e525a565e727a767c8088848ca0a8a4ac9")
OWNERS = bytes.fromhex("60d22836b941e4a6af8063dbd0346159a5ceba98f7304cca23e0")
SPELL_BYTES = bytes.fromhex(
    "80ff7f02820181fc7cfb7bfe7efd7d088807870a8a09890484038306860585d0"
    "50cf4fd252d151cc4ccb4bce4ecd4dd858d757da5ad959d454d353d656d555e0"
    "60df5fe262e161dc5cdb5bde5edd5de868e767ea6ae969e464e363e666e565b0"
    "30af2fb232b131ac2cab2bae2ead2db838b737ba3ab939b434b333b636b535c0"
    "40bf3fc242c141bc3cbb3bbe3ebd3dc848c747ca4ac949c444c343c646c54510"
    "900f8f129211910c8c0b8b0e8e0d8d189817971a9a1999149413931696159520"
    "a01f9f22a221a11c9c1b9b1e9e1d9d28a827a72aaa29a924a423a326a625a5f0"
    "70ef6ff272f171ec6ceb6bee6eed6df878f777fa7af979f474f373f676f57500"
)
FLOAT_BYTES = bytes.fromhex(
    "bad007879aa7cbcf4c9733b9a3f0112d4e74d7fe844842154ac2a0e4723f82bc"
    "aace21096e61db629fe1856b0a86be689949fc0c70ccdfbf14449e23c56f522e"
    "ed5e98ff2a3b6af40b436692b2b53738f6c8d98ea2936cb7ab41e8aeebbd64e9"
    "3e55fa7a1f79085631807f296d5fe3a68bc0691b03c9534dd35cfbafd1837134"
    "542b1d139c06ace551c4672cadf89d8ff2320e8d274617f97bf35d165810ee94"
    "598836ca96ea0ff5e7f173307d01253db6d23590a4f72f12d55bb18a0d7e76dd"
    "c377bb1cb44724263a91b8d489efde57504f95c160e2025a044b1ecd6505b03c"
    "1aec7828dc9b4500a5a9d67c397540e68c63a8e0a1fdd820228119c6dac7b318"
)
# Raw buff slot -> mode 1 tooltip slot. The mapping is one-to-one.
SLOTS = {
    5: 21,
    11: 133,
    27: 150,
    28: 222,
    34: 108,
    37: 66,
    39: 168,
    42: 37,
    52: 115,
    55: 166,
    62: 163,
    69: 28,
    78: 109,
    80: 73,
    83: 173,
    84: 252,
    87: 36,
    94: 48,
    107: 103,
    111: 191,
    124: 30,
    130: 41,
    144: 215,
    147: 239,
    154: 29,
    164: 57,
    168: 221,
    175: 157,
    178: 212,
    179: 195,
    185: 99,
    188: 63,
    190: 223,
    199: 229,
    202: 78,
    224: 185,
    225: 181,
    229: 0,
    231: 177,
    234: 110,
    236: 132,
    238: 85,
    239: 249,
    245: 17,
    247: 137,
    248: 16,
}
COUNTS = {
    108: 1,
    86: 2,
    185: 3,
    140: 4,
    12: 5,
    201: 6,
    188: 7,
    130: 8,
    82: 9,
    131: 10,
    139: 11,
    5: 12,
    168: 13,
    228: 14,
    69: 15,
    110: 16,
    78: 17,
    72: 18,
    216: 19,
    202: 20,
    31: 21,
    81: 22,
    251: 23,
    226: 26,
    68: 32,
    101: 34,
    197: 35,
    150: 36,
    242: 37,
    117: 38,
    53: 39,
    90: 40,
    181: 41,
    135: 42,
    208: 43,
    207: 44,
    17: 45,
    161: 46,
    1: 47,
    35: 48,
    113: 49,
    142: 50,
    245: 51,
    153: 52,
    23: 53,
    89: 54,
    206: 55,
    103: 56,
    195: 57,
    187: 58,
    87: 59,
    116: 60,
    65: 61,
    232: 62,
    21: 63,
    199: 64,
    62: 65,
    91: 66,
    137: 67,
    253: 68,
    3: 69,
    235: 70,
    61: 71,
    204: 72,
    10: 73,
    248: 74,
    51: 75,
    124: 76,
    93: 77,
    212: 78,
    203: 79,
    162: 80,
    255: 81,
    121: 82,
    182: 83,
    179: 84,
    66: 85,
    80: 86,
    224: 87,
    18: 88,
    190: 89,
    138: 90,
    198: 91,
    79: 92,
    166: 93,
    83: 94,
    169: 95,
    56: 96,
    146: 97,
    165: 98,
    174: 99,
    46: 100,
    217: 101,
    141: 102,
    120: 103,
    70: 104,
    234: 105,
    173: 107,
    219: 108,
    49: 109,
    183: 110,
    30: 113,
    128: 114,
    94: 116,
    20: 118,
    194: 119,
    75: 120,
    209: 125,
    109: 127,
}

INDICES = bytes.fromhex("cb4e4fcecf4849c8c94c4dcccd")
LENGTHS = {77: 1, 109: 2, 13: 3, 45: 4, 205: 5, 237: 6, 141: 7, 173: 8, 172: 16}
BUFF_SLOTS = {value: key for key, value in SLOTS.items()}
TOOLTIP_OWNERS = {wire: BASE + i for i, wire in enumerate(OWNERS)}
MODES = {108: 1, 86: 2, 185: 3, 140: 4}


def tracker_blocks(blocks):
    """Share one archive scan between augment and item readers."""
    return [
        row
        for row in blocks
        if row[3] in (26, 311, 1127, 292, 1288, 225, 252)
        or (row[3] in ROSTER_IDS and row[:2] == (2, 1))
    ]


def roster(rosters, ordered, build):
    first, second = (rosters[op] for op in ROSTER_IDS)
    if (
        build not in BUILDS
        or first != second
        or not first
        or len(first) != len(ordered)
        or len(set(ordered)) != len(ordered)
        or max(first) - min(first) + 1 != len(first)
        or not BASE <= min(first) <= max(first) < BASE + len(SOURCES)
    ):
        raise ValueError("Unverified 16.24 tracker roster")
    return dict(zip(sorted(first), ordered, strict=True))


def buff(payload, entity):
    """Only live, self-applied permanent effects with canonical spell IDs."""
    if not BASE <= entity < BASE + len(SOURCES):
        return None
    # Primary spells and secondary tracker buffs have different prefixes.
    if payload[6:10] == bytes.fromhex("68013c8a"):
        start = 12
    elif payload[6:11] == bytes.fromhex("6dd130488a"):
        start = 13
    elif payload[6:12] == bytes.fromhex("b96dd130488a"):
        start = 14
    else:
        return None
    if len(payload) - start not in (8, 9) or payload[start - 1] != SOURCES[entity - BASE]:
        return None
    raw = payload[start:-5].translate(SPELL_BYTES)
    if not 0 < raw[-1] < 128 or any(digit < 128 for digit in raw[:-1]):
        return None
    spell = sum((digit & 127) << (7 * i) for i, digit in enumerate(raw))
    return {
        "slot": payload[start - 2],
        "hash": spell,
        "source": entity,
        "snapshot": False,
        "primary": start == 12,
    }


def _values(p, pos, n):
    values = {}
    for _ in range(n):
        header = p[pos]
        pos += 1
        selector = header & 7
        if selector in (0, 1, 5):
            index = {0: 0, 1: 1, 5: 2}[selector]
        elif selector in (3, 4, 6, 7):
            index = INDICES.index(p[pos]) + 3
            pos += 1
        else:
            raise ValueError("Unrecognized tooltip index")
        case = header >> 3
        if case in (0, 1, 7):
            value = {0: 1, 1: 2, 7: 0}[case]
        elif case in (3, 4, 5, 6):
            value = struct.unpack(">f", p[pos : pos + 4].translate(FLOAT_BYTES))[0]
            pos += 4
        else:
            raise ValueError("Unrecognized tooltip value")
        if index in values or not math.isfinite(value):
            raise ValueError("Invalid tooltip variable")
        values[index] = value
    return tuple(values.items()), pos


def tooltips(p):
    """Parse a complete batch before returning any records. Skip nonhero owners."""
    if len(p) < 2 or p[0] != 221 or p[1] not in COUNTS:
        return []
    pos = 2
    result = []
    try:
        for _ in range(COUNTS[p[1]]):
            header = p[pos]
            if header >> 4 not in (8, 9, 10, 11, 13, 15) or not header & 1 or p[pos + 1] != 59:
                return []
            values, pos = _values(p, pos + 3, LENGTHS[p[pos + 2]])
            case = header & 15
            if case in (1, 5, 7, 9):
                slot = p[pos]
                pos += 1
            elif case in (3, 11, 13):
                slot = -case
            else:
                return []
            ends = [
                j
                for j in range(pos + 1, min(pos + 5, len(p)))
                if p[j] in MODES
                and (j + 1 == len(p) or (j + 2 < len(p) and p[j + 2] == 59 and p[j + 1] & 1))
            ]
            if len(ends) != 1:
                return []
            end = ends[0]
            owner = TOOLTIP_OWNERS.get(p[pos]) if end == pos + 1 else None
            mode = MODES[p[end]]
            pos = end + 1
            if mode == 1:
                slot = BUFF_SLOTS.get(slot)
            elif mode == 3:
                slot = ITEM_SLOTS.get(slot)
            if owner is not None and slot is not None and mode in (1, 3):
                result.append({"mode": mode, "owner": owner, "slot": slot, "values": values})
    except IndexError, KeyError, ValueError, struct.error:
        return []
    return result if pos == len(p) else []


def augment_events(packets, entities, counts):
    """A live removal ends the current occupant of that entity's buff slot."""
    active = {}
    for time, order, kind, op, entity, p in sorted(packets, key=lambda x: (x[0], x[1])):
        if not math.isfinite(time) or time < 0:
            raise ValueError("Invalid tracker time")
        if op == 292:
            counts[op] += 1
            for entry in tooltips(p):
                if entry["mode"] == 1 and entry["owner"] in entities:
                    yield time, order, 2, "values", entry["owner"], entry
        elif kind == 1 and entity in entities:
            if op == 311 and (entry := buff(p, entity)):
                active[entity, entry["slot"]] = entry
                counts[op] += 1
                yield time, order, 0, "add", entity, entry
            elif op == 1127 and len(p) in (5, 6, 7) and p[0] & 7 == 7:
                removed = active.pop((entity, p[-1]), None)
                if removed:
                    counts[op] += 1
                    yield time, order, 1, "remove", entity, removed


# Purchase identity prefix verified against independent timestamped purchases
# and final inventory slots, including Tear transformations.
ITEM_BYTES = dict(
    zip(
        bytes.fromhex(
            "0102030406090c0e0f1011121314151d212223282a2c2e3031323334383c3f40"
            "4144484a4b4d4e4f51525354585a5b6768696a6b6e70717274757677797a7c81"
            "8385878a8c9495979a9ba0a2a5a7a8a9adb0b1b3b4b6b7b8b9bcbdc1c3c5c8ca"
            "cccdcecfd0d2d3d5d6d7d8dbdfe0e1e4e6e7e8e9eceef2f3f5f7f8f9fafbfcfd"
        ),
        bytes.fromhex(
            "96c834c7ebbeb1d8bda7db2291c58b8ddcf0ef8f813ea2a9abe694ccfd1095a8"
            "b417f486b08acba5caece0fca6d9a4ddd288b3ffe9fbf3d180ae1bd333a1bfe3"
            "129d899931c30fcec4ded6f5a3c90dd5f1e2e73cfad718fe939ec6bcafeaacee"
            "1e828ed4071fc124e585bb0813da8483c08c87aaf6ed98971990e41dd092f99c"
        ),
        strict=True,
    )
)

ITEM_BYTES.update({0x1A: 0xB6, 0xFF: 26, 0xEF: 223})
FIXED_SLOTS = {7: 0, 1: 1, 3: 2}
INVENTORY_SLOTS = {64: 3, 203: 4, 176: 5, 50: 6}
ITEM_SLOTS = {-11: 0, -3: 1, -13: 2, 66: 3, 173: 4, 239: 5, 137: 6}


def item_add(p):
    if not p or p[0] >> 4 not in (13, 14, 15):
        raise ValueError("Unknown purchase layout")
    start = {0: 5, 1: 5, 2: 5, 4: 5, 3: 1, 6: 1}[p[0] & 7]
    selector = p[start + 1] >> 1 & 7
    flag = p[start + 2] >> 4
    cursor = start + 3 + {8: 0, 12: 0, 11: 2, 13: 2, 14: 2, 15: 2}[flag]
    item = 0
    for shift in (0, 7, 14):
        digit = ITEM_BYTES[p[cursor]]
        cursor += 1
        item |= (digit & 127) << shift
        if digit < 128:
            break
    else:
        raise ValueError("Invalid item ID")
    slot = FIXED_SLOTS[selector] if selector in FIXED_SLOTS else INVENTORY_SLOTS[p[cursor]]
    if not digit or cursor + (selector not in FIXED_SLOTS) > len(p):
        raise ValueError("Invalid item identity")
    return {"slot": slot, "itemId": item}


def item_remove(p):
    selector = (p[0] >> 7) + (p[1] & 3) * 2
    if len(p) == 6 and selector in FIXED_SLOTS:
        return FIXED_SLOTS[selector]
    if len(p) == 7 and selector not in FIXED_SLOTS:
        return INVENTORY_SLOTS[p[-1]]
    raise ValueError("Unknown item removal layout")


def item_swap(p):
    cursor = 1
    source = FIXED_SLOTS.get(p[0] & 7)
    destination = {5: 0, 7: 1, 6: 2}.get(p[0] >> 3 & 7)
    if source is None:
        source = INVENTORY_SLOTS[p[cursor]]
        cursor += 1
    if destination is None:
        destination = {99: 3, 139: 4, 181: 5}[p[cursor]]
        cursor += 1
    if len(p) != cursor:
        raise ValueError("Unknown swap layout")
    return source, destination


# Packet 26 stores absolute quest progress by one-based footer position.
# This is a separate owner field from item and buff counters. The short
# progress sequence was verified against takedowns since acquisition.
QUEST_OWNERS = bytes.fromhex("212f2a28292706040503")
QUEST_GROUPS = bytes.fromhex("188a9968f4d9bc54")
QUEST_LENGTHS = bytes.fromhex("b4b2b0bebcba")
QUEST_PROGRESS = bytes.fromhex("111b161415131a1819171e1c1d3f0200")  # 3..18
SHORT_QUESTS = {
    bytes.fromhex("bca133322f"): 737583260,  # Urf's Champion
    bytes.fromhex("301924360b"): 3942529760,  # Wooglet's Witchcap
    bytes.fromhex("23cdbfc402"): 4045964794,  # Icathia's Fall
    bytes.fromhex("19c1268a0d"): 3665676277,  # From Downtown
    bytes.fromhex("e0be883b0c"): 3419737473,  # Pursuit of Power
    bytes.fromhex("9e17962b0c"): 3486120747,  # Ultra Hydra
}


def _quest_group(data):
    if len(data) < 8 or data[0] not in QUEST_LENGTHS or data[-1] not in QUEST_OWNERS:
        return None
    pos = 1
    rows = []
    for _ in range(QUEST_LENGTHS.index(data[0]) + 1):
        if pos + 6 >= len(data) or data[pos] >> 4 != 5:
            return None
        flag = data[pos]
        quest = SHORT_QUESTS.get(data[pos + 1 : pos + 6])
        pos += 6
        value = {10: 0, 8: 1, 0: 2}.get(flag & 14)
        if value is None:
            if data[pos] not in QUEST_PROGRESS:
                return None
            value = QUEST_PROGRESS.index(data[pos]) + 3
            pos += 1
        if flag & 1:
            if pos >= len(data) or data[pos] != 32:
                return None
            pos += 1
        if quest is not None:
            rows.append({"questId": quest, "progress": value, "flag": bool(flag & 1)})
    if pos != len(data) - 1:
        return None
    return {"owner": QUEST_OWNERS.index(data[-1]) + 1, "quests": rows}


def quest_snapshot(payload):
    if len(payload) < 3 or payload[0] != 226 or payload[1] not in QUEST_GROUPS:
        return []
    groups = payload[2:].split(b"\x70")
    if groups[0] or len(groups) != QUEST_GROUPS.index(payload[1]) + 2:
        return []
    return [group for raw in groups[1:] if (group := _quest_group(raw)) is not None]
