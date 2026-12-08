"""Exact-build selected skins from the startup packet's final typed roster vector.

The scalar maps and structural decisions are generated offline from the native
reader. Runtime decoding uses no native executable, emulator, network, or player
name heuristics. A result requires one complete vector ending at the packet
boundary and an exact ordered match with the independently supplied roster.
"""

import json
import re
import struct
from compression import zstd
from functools import lru_cache
from pathlib import Path

from match_history.runtime_paths import APP_ROOT

HERE = APP_ROOT
PROFILE = HERE / "assets/replay-appearance-16.23.json"


@lru_cache(maxsize=1)
def _profile():
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    if profile.get("schema") != "replay-appearance/v1":
        raise ValueError("Unsupported appearance decoder profile")
    return profile


def _startup(path, expected_builds):
    with Path(path).open("rb") as stream:
        size = stream.seek(0, 2)
        if size < 40:
            raise ValueError("Truncated replay")
        stream.seek(0)
        header = stream.read(15)
        if header[:4] != b"RIOT" or struct.unpack_from("<H", header, 4)[0] != 2:
            raise ValueError("Unsupported replay container")
        length = header[14]
        if not 1 <= length <= 80:
            raise ValueError("Invalid replay build length")
        build = stream.read(length).decode("ascii")
        if build not in expected_builds:
            return build, None
        stream.seek(-4, 2)
        footer = struct.unpack("<I", stream.read(4))[0]
        end = size - 4 - footer - 256
        cursor = 15 + length
        while cursor < end:
            stream.seek(cursor)
            chunk = stream.read(18)
            if len(chunk) != 18:
                raise ValueError("Truncated replay chunk")
            _, _, kind, raw, compressed = struct.unpack_from("<IIBII", chunk)
            packed = compressed or raw
            if packed > 256 * 1024 * 1024 or cursor + 18 + packed > end:
                raise ValueError("Invalid replay chunk bounds")
            cursor += 18 + packed
            if kind != 3:
                continue
            if raw > 1024 * 1024:
                raise ValueError("Oversized startup packet")
            block = stream.read(packed)
            block = zstd.decompress(block) if compressed else block
            if len(block) != raw or len(block) < 19:
                raise ValueError("Invalid startup chunk")
            count = struct.unpack_from("<I", block)[0]
            length, packet_id, sender = struct.unpack_from("<IHI", block, 9)
            if (
                count != 1
                or block[4] != 0
                or packet_id != 1022
                or sender != 0
                or length != len(block) - 19
            ):
                raise ValueError("Unsupported startup framing")
            return build, block[19:]
    raise ValueError("Replay has no startup packet")


def _selector(expression, header):
    if isinstance(expression, int):
        return expression
    kind = expression[0]
    if kind == "byte":
        return header[expression[1]]
    if kind == "shr":
        return _selector(expression[1], header) >> expression[2]
    if kind == "and":
        return _selector(expression[1], header) & expression[2]
    if kind == "sum":
        return _selector(expression[1], header) + _selector(expression[2], header) * expression[3]
    raise ValueError("Unsupported appearance selector")


def _varuint(payload, cursor, mapping):
    result = 0
    for shift in range(0, 35, 7):
        if cursor >= len(payload):
            raise ValueError("Truncated appearance scalar")
        byte = mapping[payload[cursor]]
        cursor += 1
        result |= (byte & 127) << shift
        if not byte & 128:
            if result > 0xFFFFFFFF:
                raise ValueError("Oversized appearance scalar")
            return result, cursor
    raise ValueError("Overlong appearance scalar")


def _metadata(payload, cursor, tables):
    if cursor >= len(payload):
        raise ValueError("Truncated appearance metadata")
    flags = payload[cursor]
    cursor += 1
    for present, key in ((bool(flags & 2), "first"), (not flags & 1, "second")):
        if not present:
            continue
        count, cursor = _varuint(payload, cursor, tables[key])
        if count > 128:
            raise ValueError("Oversized appearance metadata list")
        for _ in range(count):
            if cursor >= len(payload):
                raise ValueError("Truncated appearance metadata item")
            reader = tables["cases"][payload[cursor] & 3]
            cursor += 1
            if reader is not None:
                length, cursor = _varuint(payload, cursor, tables[reader])
                if length > 1024 or cursor + length > len(payload):
                    raise ValueError("Invalid appearance metadata string")
                cursor += length
    return cursor


def _record(payload, start, expected, profile):
    grammar = profile["grammar"]
    cursor = start + grammar["headerBytes"]
    if cursor > len(payload):
        raise ValueError("Truncated appearance header")
    header = payload[start:cursor]
    node_id = grammar["start"]
    champion = ""
    skin = None
    for _ in range(len(grammar["nodes"]) + 1):
        node = grammar["nodes"][node_id]
        if node.get("done"):
            if champion.casefold() != expected.casefold():
                raise ValueError("Appearance roster mismatch")
            return {"champion": expected, "skinId": None if skin == 0xFFFFFFFF else skin}, cursor
        if "selector" in node:
            node_id = node["cases"][_selector(node["selector"], header)]
            continue
        if "test" in node:
            byte, mask = node["test"]
            node_id = node["yes"] if header[byte] & mask else node["no"]
            continue
        if "skinConstant" in node:
            skin = node["skinConstant"]
        if "read" in node:
            helper = node["helper"]
            reader = profile["readers"][helper]
            kind = reader["kind"]
            value = None
            if kind == "fixed1":
                if (
                    cursor < len(payload)
                    and "validBytes" in reader
                    and payload[cursor] not in reader["validBytes"]
                ):
                    raise ValueError("Invalid appearance enum")
                cursor += 1
                if cursor > len(payload):
                    raise ValueError("Truncated appearance byte")
            elif kind in ("varuint", "string"):
                value, cursor = _varuint(payload, cursor, reader["bytes"])
                if kind == "string":
                    if value > 1024 or cursor + value > len(payload):
                        raise ValueError("Invalid appearance string length")
                    if node["read"] in (80, 152):
                        decoded = bytes(
                            reader["characters"][byte] for byte in payload[cursor : cursor + value]
                        )
                        order = reader["order"]
                        if order == "reverse":
                            decoded = decoded[::-1]
                        elif order != "forward":
                            reordered = bytearray(value)
                            left, right = 0, value - 1
                            for index, character in enumerate(decoded):
                                if (index % 2 == 0) == (order == "outside-in"):
                                    reordered[left] = character
                                    left += 1
                                else:
                                    reordered[right] = character
                                    right -= 1
                            decoded = bytes(reordered)
                        text = decoded.decode("ascii")
                        if text.casefold() != expected.casefold():
                            raise ValueError("Appearance champion mismatch")
                        if node["read"] == 80:
                            champion = text
                    cursor += value
            elif kind == "metadata-vector":
                cursor = _metadata(payload, cursor, profile["metadata"])
            elif kind != "empty-metadata":
                raise ValueError("Unsupported appearance field reader")
            if node["read"] == 76:
                if value is None or (value > 65535 and value != 0xFFFFFFFF):
                    raise ValueError("Invalid selected skin number")
                skin = value
        node_id = node["next"]
    raise ValueError("Appearance grammar did not terminate")


def decode_appearance(path, participants):
    """Return ordered verified skin observations, or None for an unsupported build.

    Participants are the replay footer's ordered records with `id` and `champion`.
    A malformed supported packet raises ValueError; no default skin is invented.
    """
    people = list(participants)
    if not 1 <= len(people) <= 128 or any(
        not isinstance(p.get("champion"), str)
        or not re.fullmatch(r"[A-Za-z0-9]{1,40}", p["champion"])
        for p in people
    ):
        raise ValueError("Invalid appearance comparison roster")
    profile = _profile()
    build, payload = _startup(path, profile["builds"])
    if payload is None:
        return None
    expected_count = len(people) + 1
    candidates = []
    # The final native field is a vector: one flag byte, transformed varuint
    # count, then self-delimiting tagged records. Require unique full framing.
    for offset in range(len(payload)):
        if payload[offset] not in (0, 2):
            continue
        try:
            count, cursor = _varuint(payload, offset + 1, profile["vectorCountBytes"])
            if count != expected_count:
                continue
            observations = []
            for person in people:
                record, cursor = _record(payload, cursor, person["champion"], profile)
                observations.append({"id": person["id"], **record})
            extra, cursor = _record(payload, cursor, "", profile)
            if cursor == len(payload) and extra["skinId"] in (0, None):
                candidates.append(observations)
        except ValueError, UnicodeDecodeError:
            continue
    if len(candidates) != 1:
        raise ValueError("Appearance packet has no unique complete roster vector")
    return {"source": "rofl-startup-appearance/v1", "build": build, "players": candidates[0]}
