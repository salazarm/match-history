"""Exact-build observed bonus defenses from native hero replication."""

import hashlib
import json
import math
import struct
from pathlib import Path

ASSET = Path(__file__).parent / "assets/replay-attributes-16.23.json"
P = json.loads(ASSET.read_text(encoding="utf8"))
REVISION = hashlib.sha256(Path(__file__).read_bytes() + ASSET.read_bytes()).hexdigest()[:20]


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


def _bonus_records(b, entities):
    c = 0
    out = []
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
            if group == 8 and entity in entities:
                vals = {}
                for bit in range(5):
                    if not fields >> bit & 1:
                        continue
                    if c >= end:
                        raise ValueError("truncated bonus attributes")
                    if b[c] == 255:
                        v = 0.0
                        c += 1
                    else:
                        if b[c] == 254:
                            c += 1
                        if c + 4 > end:
                            raise ValueError("truncated bonus float")
                        v = struct.unpack_from("<f", b, c)[0]
                        c += 4
                        if not math.isfinite(v):
                            raise ValueError("nonfinite bonus float")
                    if bit in (3, 4):
                        vals["bonusArmor" if bit == 3 else "bonusMagicResistance"] = v
                if vals:
                    out.append({"participantId": entities[entity], **vals})
            c = end
    return out


def analyze_attributes(path, build, *, entities):
    from adapters import iter_blocks

    supported = build in P["builds"]
    observations = []
    packets = []
    counts = {"packets": 0, "decoded": 0, "failed": 0}
    if supported:
        for _kind, _chunk, time, packet_id, _sender, payload in iter_blocks(path, True):
            if packet_id != P["packetId"]:
                continue
            counts["packets"] += 1
            try:
                records = _bonus_records(decode_attribute_packet(payload), entities)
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
