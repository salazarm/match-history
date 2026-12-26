"""Exact-build current damage adapter, generated from an offline native oracle."""

import collections
import hashlib
import inspect
import json
import math
import pathlib
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache

import match_history.analysis.damage_validation as damage_validation
from match_history.analysis.damage_origin import REVISION as ORIGIN_REVISION
from match_history.analysis.damage_origin import classify as classify_origin
from match_history.analysis.damage_origin import classify_effect
from match_history.analysis.damage_validation import validate_damage_events
from match_history.replay import projectiles_16_24
from match_history.replay.adapters import iter_blocks
from match_history.replay.damage_generated_js import PROFILES as JS_PROFILES
from match_history.replay.damage_generated_js import decode_damage as decode_generated_js
from match_history.replay.packets import (
    packet197_16_24,
    packet693_16_24,
    packet901_16_24,
    packet1268_16_24,
)
from match_history.replay.packets.packet60_16_6 import decode as decode_16_6
from match_history.replay.packets.packet95_16_19 import decode as decode_16_19
from match_history.replay.packets.packet150_16_20 import decode as decode_16_20
from match_history.replay.packets.packet251_16_2 import decode as decode_16_2
from match_history.replay.packets.packet393_16_22 import decode as decode_16_22
from match_history.replay.packets.packet464_15_24 import decode as decode_15_24
from match_history.replay.packets.packet530_current import decode
from match_history.replay.packets.packet552_16_5 import decode as decode_16_5
from match_history.replay.packets.packet650_16_4 import decode as decode_16_4
from match_history.replay.packets.packet733_16_18 import decode as decode_16_18
from match_history.replay.packets.packet767_16_17 import decode as decode_16_17
from match_history.replay.packets.packet1031_16_21 import decode as decode_16_21
from match_history.replay.packets.packet1138_16_3 import decode as decode_16_3
from match_history.replay.replay_attributes import REVISION as ATTRIBUTES_REVISION
from match_history.replay.replay_attributes import analyze_attributes
from match_history.runtime_paths import APP_ROOT

BUILD = "16.23.841.8428"


@dataclass(frozen=True)
class DamageProfile:
    build: str
    packet_id: int
    roster_ids: tuple[int, int]
    decoder: Callable
    second_clock: bool
    artifact_sha256: str
    chunk_header_bytes: int = 18


CURRENT = DamageProfile(
    BUILD,
    530,
    (973, 1214),
    decode,
    True,
    "c7288a5607c95d50f8333385a0fa84cb089ac53c24375433d6432a1e65c009d7",
)
PROFILES = {
    build: CURRENT
    for build in (BUILD, "16.23.841.3489", "16.23.840.6595", "16.23.840.5218", "16.23.839.9929")
}
PROFILES["16.22.834.8910"] = DamageProfile(
    "16.22.834.8910",
    393,
    (1258, 422),
    decode_16_22,
    False,
    "368dcf59f0409deb35fce0743bcc2c10fa9d2ea5d040445332c705de8f00f5b5",
)
PROFILES["16.21.834.2754"] = DamageProfile(
    "16.21.834.2754",
    1031,
    (879, 390),
    decode_16_21,
    False,
    "6be829d70604e00837230bdb8736b75a312f4dfd9042a7cd4ffcde853c14ace4",
)
PROFILES["16.21.829.8620"] = PROFILES["16.21.834.2754"]
PROFILES["16.20.824.8524"] = DamageProfile(
    "16.20.824.8524",
    150,
    (905, 227),
    decode_16_20,
    False,
    "f0ff0944c204e51cce8df8493f8d769c82e0b0f70bae63fe90e074c30a973671",
    17,
)
PROFILES["16.19.823.0722"] = DamageProfile(
    "16.19.823.0722",
    95,
    (1257, 855),
    decode_16_19,
    False,
    "be2e11657edf8d882611b0c2b9a3908d19f7a238c3cc31c327af75a363cd10d8",
    17,
)
PROFILES["16.19.821.7343"] = PROFILES["16.19.823.0722"]
PROFILES["16.18.817.5716"] = DamageProfile(
    "16.18.817.5716",
    733,
    (1236, 850),
    decode_16_18,
    False,
    "97edcf2c88fec3169a1ec36345276569de3329e27fd9b32c8162957a77135c6c",
    17,
)
PROFILES["16.18.816.5012"] = PROFILES["16.18.817.5716"]
PROFILES["16.17.810.4348"] = DamageProfile(
    "16.17.810.4348",
    767,
    (300, 101),
    decode_16_17,
    False,
    "0edfe5741b4b609e827af12bc9506745110ca63579d5ff21bc16ff09a8f88570",
    17,
)
PROFILES["16.6.753.8272"] = DamageProfile(
    "16.6.753.8272",
    60,
    (64, 590),
    decode_16_6,
    False,
    "907f864a7764e53dbed44aed7a10ca43a51db8587d91eec85502383a47825b3d",
    17,
)
PROFILES["16.5.752.7101"] = DamageProfile(
    "16.5.752.7101",
    552,
    (39, 403),
    decode_16_5,
    False,
    "57e06b0d8ef50fbed8c5f4cd394c3d9839b6fa698251b3732394741649401409",
    17,
)
PROFILES["16.5.751.1533"] = PROFILES["16.5.752.7101"]
PROFILES["16.4.748.0682"] = DamageProfile(
    "16.4.748.0682",
    650,
    (1003, 638),
    decode_16_4,
    False,
    "517dfd5d74c5527503558b4b786ed1d75088c6f2a82933d7f950c2b120f15280",
    17,
)
PROFILES["16.3.745.7600"] = DamageProfile(
    "16.3.745.7600",
    1138,
    (887, 522),
    decode_16_3,
    False,
    "cd1d7f828b1365e95246e8d7fdb8520ee44319445edd5cf1f21e8a6cff72b930",
    17,
)
PROFILES["16.3.744.7656"] = PROFILES["16.3.745.7600"]
PROFILES["16.2.740.1491"] = DamageProfile(
    "16.2.740.1491",
    251,
    (594, 659),
    decode_16_2,
    False,
    "83070206e06ff651b00d0f5ee4f24e8cafc013a0c369d0136f0cac079a293d0a",
    17,
)
PROFILES["15.24.734.7485"] = DamageProfile(
    "15.24.734.7485",
    464,
    (119, 1128),
    decode_15_24,
    False,
    "84c0ac136655cb21663e96dc6f8305e83bcb68cdb34c131be116b227fed20efb",
    17,
)
for compatible in ("15.24.733.6673", "15.24.732.0064", "15.24.731.5210"):
    PROFILES[compatible] = PROFILES["15.24.734.7485"]
SUPPORTED_BUILDS = frozenset(PROFILES) | frozenset(JS_PROFILES) | packet1268_16_24.BUILDS


@cache
def decoder_revision(build):
    """Invalidate only the decoder profile whose implementation or evidence gate changed."""
    parts = [
        inspect.getsource(decode_damage).encode(),
        inspect.getsource(damage_validation).encode(),
        inspect.getsource(iter_blocks).encode(),
        (APP_ROOT / "match_history/analysis/damage_validation.py").read_bytes(),
        (APP_ROOT / "match_history/analysis/damage_counters.py").read_bytes(),
        ORIGIN_REVISION.encode(),
    ]
    if build in packet1268_16_24.BUILDS:
        from match_history.replay.replay_augment_trackers import _footer_roster

        parts.extend(
            [
                inspect.getsource(_decode_16_24_events).encode(),
                inspect.getsource(_publish_damage).encode(),
                inspect.getsource(_footer_roster).encode(),
                pathlib.Path(packet1268_16_24.__file__).read_bytes(),
                pathlib.Path(packet901_16_24.__file__).read_bytes(),
                pathlib.Path(packet197_16_24.__file__).read_bytes(),
                packet901_16_24.ABILITY_CATALOG.read_bytes(),
                pathlib.Path(projectiles_16_24.__file__).read_bytes(),
                ATTRIBUTES_REVISION.encode(),
            ]
        )
    elif build in JS_PROFILES:
        profile = JS_PROFILES[build]
        parts.extend(
            [
                json.dumps(profile).encode(),
                inspect.getsource(decode_generated_js).encode(),
                (APP_ROOT / "match_history/replay/decode_tagged_damage.cjs").read_bytes(),
                (APP_ROOT / "assets" / profile[2]).read_bytes(),
            ]
        )
    else:
        profile = PROFILES[build]
        decoder_globals = profile.decoder.__globals__
        parts.extend(
            [
                json.dumps(
                    [
                        profile.build,
                        profile.packet_id,
                        profile.roster_ids,
                        profile.second_clock,
                        profile.chunk_header_bytes,
                        profile.artifact_sha256,
                    ]
                ).encode(),
                pathlib.Path(decoder_globals["__file__"]).read_bytes(),
                json.dumps(
                    decoder_globals["ARTIFACT"], sort_keys=True, separators=(",", ":")
                ).encode(),
            ]
        )
    return "native-damage/v4-" + hashlib.sha256(b"\0".join(parts)).hexdigest()[:16]


def decode_damage(path, document):
    if document["source"]["build"] not in SUPPORTED_BUILDS:
        raise ValueError("Unsupported current damage build")
    revision = decoder_revision(document["source"]["build"])
    if document["source"]["build"] in packet1268_16_24.BUILDS:
        events, casts, eliminations, attributes = _decode_16_24_events(path, document)
        result = _publish_damage(
            document, events, revision, document["source"]["build"], eliminations=eliminations
        )
        if attributes["status"] == "partial":
            document["analysis"]["nativeAttributes"] = attributes
        if casts is not None:
            document["analysis"]["verifiedCasts"] = casts
        else:
            document["analysis"].pop("verifiedCasts", None)
        return result
    if document["source"]["build"] in JS_PROFILES:
        return decode_generated_js(path, document, revision=revision)
    profile = PROFILES[document["source"]["build"]]
    roster_ids = profile.roster_ids
    rosters = collections.defaultdict(set)
    decoded = []
    for kind, chunk, at, pid, param, payload in iter_blocks(
        path, new_format=profile.second_clock, chunk_header_bytes=profile.chunk_header_bytes
    ):
        if kind == 2 and chunk == 1 and pid in roster_ids:
            rosters[pid].add(param)
        if kind == 1 and pid == profile.packet_id:
            decoded.append((at, profile.decoder(payload)))
    roster = sorted(rosters[roster_ids[0]])
    people = document["summary"]["participants"]
    if (
        len(roster) != len(people)
        or roster != sorted(rosters[roster_ids[1]])
        or not roster
        or roster != list(range(roster[0], roster[0] + len(roster)))
    ):
        raise ValueError("Unverified current champion entity map")
    identities = {entity: i + 1 for i, entity in enumerate(roster)}
    teams = {p["id"]: p["team"] for p in people}
    champions = {p["id"]: p["champion"] for p in people}
    events = []
    for at, packet in decoded:
        source = identities.get(packet["field40"])
        target = identities.get(packet["field24"])
        amount = packet["amount"]
        if source is None or target is None:
            continue
        if amount is None or not math.isfinite(amount) or amount < 0:
            raise ValueError("Invalid current champion damage")
        events.append(
            {
                "time": at,
                "source": source,
                "target": target,
                "amount": amount,
                "relation": "self"
                if source == target
                else "ally"
                if teams[source] == teams[target]
                else "enemy",
                **classify_origin(packet, champions[source], document["source"]["build"]),
            }
        )
    return _publish_damage(document, events, revision, profile.build, profile.artifact_sha256)


def _decode_16_24_events(path, document):
    from match_history.replay.replay_augment_trackers import _footer_roster

    people = document["summary"]["participants"]
    ordered, footer = _footer_roster(path, people, document["source"]["build"])
    cast_footer = dict(zip(ordered, footer, strict=True))
    rosters = {opcode: set() for opcode in packet1268_16_24.ROSTER_IDS}
    packets = []
    cast_packets = []
    elimination_packets = []
    attribute_packets = []
    projectile_packets = []
    has_supported_projectiles = any(row["SKIN"] in {"Amumu", "Lucian"} for row in footer)
    for kind, chunk, time, opcode, entity, payload in iter_blocks(path, new_format=True):
        if kind == 2 and chunk == 1 and opcode in rosters:
            rosters[opcode].add(entity)
        if kind == 1 and opcode == packet1268_16_24.PACKET_ID:
            packets.append((time, entity, payload))
        if cast_footer and kind == 1 and opcode == packet901_16_24.PACKET_ID:
            cast_packets.append((time, entity, payload))
        if kind == 1 and opcode in packet197_16_24.PACKET_IDS:
            elimination_packets.append((opcode, time, entity, payload))
        if kind == 1 and opcode == packet693_16_24.PACKET_ID:
            attribute_packets.append((kind, chunk, time, opcode, entity, payload))
        if has_supported_projectiles and kind == 1 and opcode in projectiles_16_24.PACKET_IDS:
            projectile_packets.append((opcode, time, entity, payload))
    first, second = rosters.values()
    entities = sorted(first)
    if (
        first != second
        or len(entities) != len(ordered)
        or not entities
        or entities != list(range(entities[0], entities[0] + len(entities)))
    ):
        raise ValueError("Unverified 16.24 champion entity map")
    identities = dict(zip(entities, ordered, strict=True))
    teams = {p["id"]: p["team"] for p in people}
    champions = {p["id"]: p["champion"] for p in people}
    events = list(packet1268_16_24.champion_damage(packets, identities, teams))
    for event in events:
        event.update(classify_effect(champions[event["source"]], event.get("effectHash")))
    casts = packet901_16_24.verified_casts(
        cast_packets, identities, cast_footer, events, document["summary"]["durationSeconds"]
    )
    if casts and projectile_packets:
        projectiles_16_24.apply_bandage_flights(
            casts["events"],
            events,
            projectile_packets,
            document["summary"]["durationSeconds"],
            unit_hits=projectiles_16_24.bandage_unit_hits(packets, identities, champions),
        )
        projectiles_16_24.apply_ardent_flights(casts["events"], events, projectile_packets)
    eliminations = packet197_16_24.verified_eliminations(
        elimination_packets,
        identities,
        {p["id"]: p for p in people},
        document["summary"]["durationSeconds"],
    )
    attributes = analyze_attributes(
        path, document["source"]["build"], entities=identities, blocks=attribute_packets
    )
    return events, casts, eliminations, attributes


def _publish_damage(
    document, events, revision, profile_build, artifact_sha256=None, *, eliminations=None
):
    validation = validate_damage_events(document, events)
    if validation["status"] != "passed":
        # A small shortfall isolated to one participant should not hide the other lanes.
        # Keep validation failed so analyses requiring exact damage still abstain.
        gaps = {
            p["participantId"]: p["recorded"] - int(p["decoded"])
            for p in validation["participants"]
            if not p["matches"]
        }
        if (
            profile_build not in packet1268_16_24.BUILDS
            or len(gaps) != 1
            or len(validation["participants"]) < 2
            or any(
                not 0 < gaps[p["participantId"]] < p["recorded"] * 0.01
                for p in validation["participants"]
                if not p["matches"]
            )
            or any(s["participantId"] not in gaps for s in validation["snapshotMismatches"])
        ):
            raise ValueError("Current damage attribution does not reconcile")
        validation["partialParticipants"] = list(gaps)
    prior_eliminations = document.get("eliminations", {})
    if eliminations is not None and not (
        prior_eliminations.get("status") == "available"
        and prior_eliminations.get("validation", {}).get("status") == "passed"
    ):
        document["eliminations"] = eliminations
    samples = document["damage"].get("samples", [])
    document["damage"] = {
        "status": "partial" if validation.get("partialParticipants") else "available",
        "representation": "events",
        "counterPrecision": "float32",
        "events": events,
        "samples": samples,
        "source": "rofl-current-damage/v1",
        "validation": validation,
    }
    document["source"]["damageDecoder"] = {
        "id": "rofl-current-damage",
        "revision": revision,
        "build": document["source"]["build"],
        "profileBuild": profile_build,
    }
    if artifact_sha256 is not None:
        document["source"]["damageDecoder"]["oracleArtifactSha256"] = artifact_sha256
    from match_history.analysis.ks import analyze_ks
    from match_history.analysis.spikes import analyze_spikes

    document.setdefault("analysis", {}).update(
        ks=analyze_ks(document), spikes=analyze_spikes(document)
    )
    return document
