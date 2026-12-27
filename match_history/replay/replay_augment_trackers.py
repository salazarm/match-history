"""Exact-build recorded augment tooltip counters; no hit-based reconstruction."""

import hashlib
import json
import math
import struct
from bisect import bisect_right
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from match_history.replay.packets import tracker_records_16_24 as current
from match_history.replay.replay_attributes import REVISION as ATTRIBUTE_REVISION
from match_history.replay.replay_attributes import P as ATTRIBUTE_PROFILE
from match_history.replay.replay_attributes import analyze_attributes
from match_history.replay.replay_quests import REVISION as QUEST_REVISION
from match_history.replay.replay_quests import observe_quests
from match_history.runtime_paths import APP_ROOT

HERE = APP_ROOT
ASSET = HERE / "assets/replay-augment-trackers-16.23.json"
PROFILE = json.loads(ASSET.read_text())["tooltip"]
PROTOCOL = json.loads(ASSET.read_text())
METADATA_PATH = HERE / "assets/augment-tracker-metadata-16.23.json"
METADATA = json.loads(METADATA_PATH.read_text())
CATALOG_PATH = HERE / "assets/match-catalog.json"
AUGMENT_CATALOG = json.loads(CATALOG_PATH.read_bytes())["augments"]
PANDORA_IDS = {317, 12317}
TRANSMUTE_RULES = {1237: ("gold", 1), 1238: ("prismatic", 1), 1243: (None, 2)}
OMNI_SOUL = 1062
OMNI_SOUL_ROOT = 118279804
CLOUD_SOUL = 257909508
OCEAN_SOUL = 1060
SOUL_CHILDREN = {
    60260844: 1046,  # Infernal Soul
    33444270: 1057,  # Mountain Soul
    258141902: OCEAN_SOUL,
    163189960: 1416,  # Hextech Soul
    # These two souls have no standalone Mayhem augment ID.
    CLOUD_SOUL: CLOUD_SOUL,
    167730808: 167730808,  # Chemtech Soul
}
# The installed definition spells the root DoubelCast. The replay also records
# the corrected DoubleCast spelling, including the buff Pandora replaces.
ECHO_CAST_REPLAY_HASH = 0x01A42414
HEARTSTEEL_STICKERS = 0x0B7786F2
HEARTSTEEL_STICKER_BUILDS = {"16.23.840.6595", "16.23.841.3489", "16.23.841.8428"}
HEARTSTEEL_FIELDS = {
    0: "attackDamage",
    1: "abilityHaste",
    2: "abilityPower",
    3: "statAnvils",
    4: "attackSpeed",
    5: "extraLevels",
    6: "health",
    8: "omnivamp",
}
HEARTSTEEL_FIXED_GAINS = (
    ("Yone", {"attackSpeed": 40, "abilityHaste": 20}),
    ("Aphelios", {"statAnvils": 2}),
    ("Kayn", {"omnivamp": 5}),
    ("KSante", {"extraLevels": 1}),
)
HEARTSTEEL_LEVEL_SCALED_STATS = {"attackDamage", "abilityPower", "health"}
REVISION = hashlib.sha256(
    Path(__file__).read_bytes()
    + Path(current.__file__).read_bytes()
    + Path(__file__).with_name("replay_item_trackers.py").read_bytes()
    + ASSET.read_bytes()
    + METADATA_PATH.read_bytes()
    + CATALOG_PATH.read_bytes()
    + QUEST_REVISION.encode()
    + ATTRIBUTE_REVISION.encode()
    + b"counter-histories-v1"
).hexdigest()[:20]


def _repeat_scaled_sticker(prior, gains, stamp, levels):
    if prior is None:
        return None
    old_index = bisect_right(levels, (prior["time"], math.inf)) - 1
    quiet_index = bisect_right(levels, (stamp + 0.5, math.inf)) - 1
    if old_index < 0 or levels[quiet_index][0] >= stamp - 0.5:
        return None
    level = levels[old_index][1]
    if levels[quiet_index][1] != level:
        return None
    old = prior["stats"]
    if gains == {"health": 30 * level} and old.get("health", 0) > 0:
        if old["health"] % (30 * level) == 0:
            return "Sett"
    if gains == {"attackDamage": 4 * level, "abilityPower": 4 * level}:
        damage = old.get("attackDamage", 0)
        if damage > 0 and damage == old.get("abilityPower") and damage % (4 * level) == 0:
            return "Ezreal"
    return None


def _heartsteel_stickers(events, entities, acquisitions, levels=None):
    active = {}
    observations = defaultdict(list)
    awards = []
    by_owner = defaultdict(list)
    for (owner, augment), time in acquisitions.items():
        by_owner[owner].append((time, augment))

    for time, same_frame in groupby(events, key=lambda event: event[0]):
        changed = {}
        for _, _, _, operation, entity, entry in same_frame:
            slot = (entity, entry["slot"])
            if operation == "add":
                if entry["hash"] == HEARTSTEEL_STICKERS:
                    active.setdefault(slot, {})
                else:
                    active.pop(slot, None)
            elif operation == "remove" and entry["hash"] == HEARTSTEEL_STICKERS:
                active.pop(slot, None)
            elif operation == "values" and slot in active:
                values = active[slot]
                for index, value in entry["values"]:
                    if index in HEARTSTEEL_FIELDS and value >= 0:
                        values[HEARTSTEEL_FIELDS[index]] = value
                changed[entities[entity]] = values
        for owner, values in changed.items():
            previous = observations[owner][-1] if observations[owner] else None
            prior = previous["stats"] if previous else {}
            if values == prior:
                continue
            observations[owner].append({"time": time, "stats": dict(values)})
            picks = [augment for at, augment in by_owner[owner] if 0 <= time - at <= 0.3]
            if len(picks) != 1:
                continue
            delta = {stat: value - prior.get(stat, 0) for stat, value in values.items()}
            gains = {stat: value for stat, value in delta.items() if value != 0}
            fixed_gains = {
                stat: value
                for stat, value in gains.items()
                if stat not in HEARTSTEEL_LEVEL_SCALED_STATS
            }
            member = next(
                (name for name, expected in HEARTSTEEL_FIXED_GAINS if fixed_gains == expected), None
            )
            if member is None and not prior.get("attackDamage") and not prior.get("abilityPower"):
                if gains.keys() == {"attackDamage", "abilityPower"} and (
                    gains["attackDamage"] == gains["abilityPower"] > 0
                    and gains["attackDamage"] % 4 == 0
                ):
                    member = "Ezreal"
            if member is None and not prior.get("health") and gains.keys() == {"health"}:
                if gains["health"] > 0 and gains["health"] % 30 == 0:
                    member = "Sett"
            if member is None and levels:
                member = _repeat_scaled_sticker(previous, gains, time, levels.get(owner, ()))
            if member:
                awards.append(
                    {"participantId": owner, "augmentId": picks[0], "time": time, "member": member}
                )
    return {
        "observations": [
            {"participantId": owner, "samples": samples} for owner, samples in observations.items()
        ],
        "awards": awards,
    }


def _pandora_grants(events, entities, selected):
    prismatic_by_hash = {}
    for key, metadata in METADATA["augments"].items():
        augment_id = int(key)
        spell_hash = metadata.get("rootSpellHash")
        if (
            spell_hash is not None
            and metadata.get("metadataStatus") == "verified"
            and AUGMENT_CATALOG.get(key, {}).get("rarity") == "prismatic"
            and augment_id not in PANDORA_IDS
        ):
            prismatic_by_hash.setdefault(spell_hash, []).append(augment_id)

    grants = []
    for entity, participant in entities.items():
        pandora = next(
            (augment for augment in selected[participant] if augment in PANDORA_IDS), None
        )
        if pandora is None:
            continue
        root = METADATA["augments"].get(str(pandora), {}).get("rootSpellHash")
        activated = None
        grant_time = None
        seen = set()
        for time, _, _, action, owner, entry in events:
            if owner != entity or action != "add":
                continue
            if activated is not None and time > activated + 1:
                break
            spell_hash = entry["hash"]
            if spell_hash == root and not entry["snapshot"] and activated is None:
                activated = time
            candidates = prismatic_by_hash.get(spell_hash, [])
            if (
                activated is not None
                and (grant_time is None or time == grant_time)
                and not entry["snapshot"]
                and spell_hash not in seen
                and len(candidates) == 1
            ):
                grant_time = time
                grants.append(
                    {
                        "participantId": participant,
                        "pandoraId": pandora,
                        "augmentId": candidates[0],
                        "firstObservedAt": time,
                    }
                )
            seen.add(spell_hash)
    return grants


def _pandora_replacements(events, entities, acquisition_hashes, grants):
    by_frame = defaultdict(set)
    for grant in grants:
        by_frame[grant["participantId"], grant["firstObservedAt"]].add(grant["augmentId"])
    if not by_frame:
        return []
    additions = defaultdict(set)
    removals = defaultdict(set)
    granted_hashes = {
        METADATA["augments"][str(augment)]["rootSpellHash"]: augment
        for candidates in by_frame.values()
        for augment in candidates
    }
    for time, _, _, action, entity, entry in events:
        participant = entities.get(entity)
        candidates = by_frame.get((participant, time))
        if candidates is None or action not in ("add", "remove") or entry["snapshot"]:
            continue
        key = participant, time, entry["slot"]
        if action == "add" and (augment := granted_hashes.get(entry["hash"])) in candidates:
            additions[key].add(augment)
        if action == "remove" and (augment := acquisition_hashes.get((entity, entry["hash"]))):
            if augment not in PANDORA_IDS:
                removals[key].add(augment)
    replacements = []
    for key, added in additions.items():
        removed = removals.get(key, ())
        if len(added) != 1 or len(removed) != 1 or added == removed:
            continue
        participant, time, _ = key
        replacements.append(
            {
                "participantId": participant,
                "augmentId": next(iter(removed)),
                "replacementAugmentId": next(iter(added)),
                "time": time,
            }
        )
    return replacements


def project_pandora_replacements(trackers):
    if not trackers:
        return trackers
    provenance = trackers.get("provenance", {})
    acquisitions = provenance.get("augmentAcquisitions", ())
    grants = provenance.get("pandoraGrants", ())
    replacements = list(provenance.get("augmentReplacements", ()))
    known = {(row["participantId"], row["augmentId"]) for row in replacements}
    for opening in acquisitions:
        owner = opening["participantId"]
        pandora_id = opening["augmentId"]
        opened_at = opening["firstObservedAt"]
        if pandora_id not in PANDORA_IDS:
            continue
        replaced_at = min(
            (
                row["firstObservedAt"]
                for row in grants
                if row["participantId"] == owner
                and row["pandoraId"] == pandora_id
                and row["firstObservedAt"] >= opened_at
            ),
            default=opened_at,
        )
        for prior in acquisitions:
            augment_id = prior["augmentId"]
            if (
                prior["participantId"] == owner
                and augment_id not in PANDORA_IDS
                and prior["firstObservedAt"] < opened_at
                and (owner, augment_id) not in known
            ):
                replacements.append(
                    {"participantId": owner, "augmentId": augment_id, "time": replaced_at}
                )
                known.add((owner, augment_id))
    if len(replacements) == len(provenance.get("augmentReplacements", ())):
        return trackers
    if len(replacements) == len(provenance.get("augmentReplacements", ())):
        return trackers
    return {**trackers, "provenance": {**provenance, "augmentReplacements": replacements}}


def _transmute_grants(events, entities, selected):
    owners = {
        entity: (participant, set(selected[participant]) & TRANSMUTE_RULES.keys())
        for entity, participant in entities.items()
        if set(selected[participant]) & TRANSMUTE_RULES.keys()
    }
    if not owners:
        return []
    spell_augments = {}
    for key, metadata in METADATA["augments"].items():
        if metadata.get("metadataStatus") == "verified" and metadata.get("rootSpellHash"):
            spell_augments.setdefault(metadata["rootSpellHash"], []).append(int(key))
    seen = {entity: set() for entity in owners}
    grants = []
    for time, batch in groupby(events, key=lambda event: event[0]):
        live = {}
        observed = {}
        for _, _, _, action, entity, entry in batch:
            if action != "add" or entity not in owners:
                continue
            candidates = spell_augments.get(entry["hash"], ())
            if len(candidates) != 1:
                continue
            augment = candidates[0]
            observed.setdefault(entity, set()).add(augment)
            if not entry["snapshot"] and augment not in seen[entity]:
                live.setdefault(entity, set()).add(augment)
        for entity, augments in live.items():
            participant, eligible = owners[entity]
            markers = augments & TRANSMUTE_RULES.keys()
            if len(markers) != 1 or not markers <= eligible:
                continue
            marker = next(iter(markers))
            rarity, expected_count = TRANSMUTE_RULES[marker]
            rewards = {
                augment
                for augment in augments - markers - PANDORA_IDS
                if rarity is None or AUGMENT_CATALOG.get(str(augment), {}).get("rarity") == rarity
            }
            if len(rewards) == expected_count:
                grants.extend(
                    {
                        "participantId": participant,
                        "grantingAugmentId": marker,
                        "augmentId": reward,
                        "firstObservedAt": time,
                    }
                    for reward in sorted(rewards)
                )
        for entity, augments in observed.items():
            seen[entity].update(augments)
    return grants


def _soul_grants(events, entities):
    roots = {}
    direct = set()
    grants = {}
    direct_roots = {
        root: soul
        for soul in SOUL_CHILDREN.values()
        if (root := METADATA["augments"].get(str(soul), {}).get("rootSpellHash")) is not None
    }
    for time, _, _, operation, entity, entry in events:
        if operation != "add" or entry["snapshot"] or entry["source"] != entity:
            continue
        effect = entry["hash"]
        if effect in direct_roots:
            direct.add((entity, direct_roots[effect]))
        elif effect == OMNI_SOUL_ROOT:
            roots[entity] = time
        elif effect in SOUL_CHILDREN and entity in roots:
            soul = SOUL_CHILDREN[effect]
            # Cloud can arrive after the other two grants in a live acquisition.
            limit = 2.5 if effect == CLOUD_SOUL else 1.7
            if (entity, soul) not in direct and 0 <= time - roots[entity] <= limit:
                grants.setdefault(
                    (entity, soul),
                    {
                        "participantId": entities[entity],
                        "grantingAugmentId": OMNI_SOUL,
                        "augmentId": soul,
                        "firstObservedAt": time,
                    },
                )
    return list(grants.values())


def _varuint(payload, cursor, mapping):
    value = 0
    for shift in range(0, 35, 7):
        if cursor >= len(payload):
            raise ValueError("Truncated augment scalar")
        part = mapping[payload[cursor]]
        cursor += 1
        value |= (part & 127) << shift
        if not part & 128:
            if value > 0xFFFFFFFF:
                raise ValueError("Oversized augment scalar")
            return value, cursor
    raise ValueError("Overlong augment scalar")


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
    raise ValueError("Invalid augment grammar selector")


def _consume_buff_metadata(payload, cursor, profile):
    grammar = profile["grammar"]
    end = cursor + grammar["headerBytes"]
    if end > len(payload):
        raise ValueError("Truncated buff metadata header")
    header = payload[cursor:end]
    cursor = end
    node_id = grammar["start"]
    for _ in range(len(grammar["nodes"]) + 1):
        node = grammar["nodes"][node_id]
        if node.get("done"):
            return cursor
        if "selector" in node:
            node_id = node["cases"][_selector(node["selector"], header)]
            continue
        if "test" in node:
            byte, mask = node["test"]
            node_id = node["yes"] if header[byte] & mask else node["no"]
            continue
        if "read" in node:
            reader = profile["readers"][node["helper"]]
            if reader["kind"] == "varuint":
                _, cursor = _varuint(payload, cursor, reader["bytes"])
            else:
                end = cursor + reader["size"]
                if end > len(payload):
                    raise ValueError("Truncated buff metadata field")
                if "validBytes" in reader and not reader["validBytes"][payload[cursor]]:
                    raise ValueError("Invalid buff metadata enum")
                cursor = end
        node_id = node["next"]
    raise ValueError("Buff metadata grammar did not terminate")


def decode_buff_add(payload, *, build="16.23.841.8428"):
    """Read the complete bounded identity prefix through the buff slot.

    Remaining fields describe presentation/modifiers and are not interpreted.
    Prefix boundaries and identity values are verified against the native reader.
    """
    if build not in PROTOCOL["builds"]:
        raise ValueError("Unsupported augment decoder build")
    profile = PROTOCOL["buffAdd"]
    grammar = profile["grammar"]
    cursor = grammar["headerBytes"]
    if len(payload) < cursor:
        raise ValueError("Truncated buff header")
    header = payload[:cursor]
    fields = {}
    node_id = grammar["start"]
    al = 0
    for _ in range(len(grammar["nodes"]) + 1):
        node = grammar["nodes"][node_id]
        if node.get("done"):
            if not all(key in fields for key in (24, 32, 56)):
                raise ValueError("Missing buff identity")
            return {
                "hash": fields[24],
                "source": fields[32],
                "slot": fields[56],
                "prefixBytes": cursor,
            }
        if "selector" in node:
            node_id = node["cases"][_selector(node["selector"], header)]
            continue
        if "test" in node:
            byte, mask = node["test"]
            node_id = node["yes"] if header[byte] & mask else node["no"]
            continue
        if "al" in node:
            al = node["al"]
        if "constantField" in node:
            fields[node["constantField"]] = node["value"]
        if node.get("storeSlot"):
            fields[56] = profile["slotStorageGetter"][al]
        if "read" in node:
            field = node["read"]
            helper = node["helper"]
            value = None
            if helper == "inline-varuint":
                _, cursor = _varuint(payload, cursor, profile["inlineBytes"])
            elif field == 40:
                count, cursor = _varuint(payload, cursor, profile["metadataCountBytes"])
                if count > (len(payload) - cursor) // profile["metadata"]["grammar"]["headerBytes"]:
                    raise ValueError("Invalid buff metadata count")
                for _ in range(count):
                    cursor = _consume_buff_metadata(payload, cursor, profile["metadata"])
            else:
                reader = profile["readers"][helper]
                if reader["kind"] == "fixed":
                    cursor += reader["size"]
                    if cursor > len(payload):
                        raise ValueError("Truncated buff float")
                elif reader["kind"] == "byte":
                    if cursor >= len(payload) or not reader["valid"][payload[cursor]]:
                        raise ValueError("Invalid buff byte")
                    value = reader["bytes"][payload[cursor]]
                    cursor += 1
                else:
                    value, cursor = _varuint(payload, cursor, reader["bytes"])
                    if field == 32 and value & 0xFFFFFF:
                        value ^= 0x40000000
                if field in (24, 32, 56):
                    fields[field] = value
            node_id = node["next"]
            continue
        node_id = node["next"]
    raise ValueError("Buff identity grammar did not terminate")


def decode_tooltip_updates(payload, *, build="16.23.841.8428"):
    if build not in PROTOCOL["builds"]:
        raise ValueError("Unsupported tooltip decoder build")
    cursor = 0

    def byte():
        nonlocal cursor
        if cursor >= len(payload):
            raise ValueError("Truncated tooltip packet")
        value = payload[cursor]
        cursor += 1
        return value

    def varuint(table):
        value = 0
        for shift in range(0, 35, 7):
            part = table[byte()]
            value |= (part & 127) << shift
            if not part & 128:
                if value > 0xFFFFFFFF:
                    raise ValueError("Oversized tooltip integer")
                return value
        raise ValueError("Overlong tooltip integer")

    def field(case):
        if "constant" in case:
            return case["constant"]
        reader = PROFILE["readers"][case["helper"]]
        if reader["kind"] == "varuint":
            return varuint(reader["bytes"])
        decoded = bytes(reader["bytes"][byte()] for _ in range(4))
        return struct.unpack("<f", decoded)[0]

    def child():
        header = byte()
        selector = header & 7
        case = PROFILE["indexCases"][selector]
        index = (
            PROFILE["indexBytes"][str(selector)][byte()] if case.get("wire") else case["constant"]
        )
        if index > 15:
            raise ValueError("Tooltip variable index outside array")
        value = field(PROFILE["valueCases"][(header >> 3) & 7])
        return [index, value]

    result = []
    if byte() & 1:
        count = varuint(PROFILE["outerCountBytes"])
        if count > 4096:
            raise ValueError("Oversized tooltip record count")
        for _ in range(count):
            first, second = byte(), byte()
            mode = varuint(PROFILE["modeBytes"]) if first & 1 else 0
            slot = field(PROFILE["mainCases"]["slot"][second & 7])
            owner = field(PROFILE["mainCases"]["owner"][(first >> 1) & 7])
            if "helper" in PROFILE["mainCases"]["owner"][(first >> 1) & 7] and owner & 0xFFFFFF:
                owner ^= 0x40000000
            values = []
            if first & 16:
                length = varuint(PROFILE["childCountBytes"])
                if length > 16:
                    raise ValueError("Oversized tooltip variable count")
                values = [child() for _ in range(length)][::-1]
            flags = field(PROFILE["mainCases"]["flags"][first >> 5])
            result.append(
                {"mode": mode, "owner": owner, "slot": slot, "hideMask": flags, "values": values}
            )
    if cursor != len(payload):
        raise ValueError("Unconsumed tooltip packet bytes")
    return result[::-1]


def decode_buff_remove(payload):
    if len(payload) < 2:
        raise ValueError("Truncated buff remove header")
    profile = PROTOCOL["buffRemove"]
    header = int.from_bytes(payload[:2], "little")
    cursor = 2
    result = {}
    for name, selector in (
        ("word", (header >> 6) & 7),
        ("time", header & 7),
        ("slot", (header >> 3) & 7),
    ):
        case = profile["fields"][name][selector]
        if "constant" in case:
            result[name] = case["constant"]
            continue
        reader = profile["readers"][case["reader"]]
        if reader["kind"] == "varuint":
            value, cursor = _varuint(payload, cursor, reader["bytes"])
        else:
            length = 4 if reader["kind"] == "float" else 1
            if cursor + length > len(payload):
                raise ValueError("Truncated buff remove field")
            decoded = bytes(reader["bytes"][b] for b in payload[cursor : cursor + length])
            cursor += length
            value = struct.unpack("<f", decoded)[0] if length == 4 else decoded[0]
        result[name] = value
    if cursor != len(payload):
        raise ValueError("Unconsumed buff remove payload")
    return {"hash": result["word"], "slot": result["slot"]}


def _footer_identity_order(path, participants, expected_build=None):
    return _footer_roster(path, participants, expected_build)[0]


def _footer_roster(path, participants, expected_build=None):
    """Return footer rows paired with validated caller participant IDs in replay order."""
    with Path(path).open("rb") as stream:
        if expected_build is not None:
            header = stream.read(15)
            if len(header) != 15 or header[:6] != b"RIOT\x02\x00" or not 1 <= header[14] <= 80:
                raise ValueError("Invalid augment replay header")
            if stream.read(header[14]).decode("ascii") != expected_build:
                raise ValueError("Augment replay build does not match its source")
        size = stream.seek(0, 2)
        if size < 32:
            raise ValueError("Truncated replay footer")
        stream.seek(-4, 2)
        length = struct.unpack("<I", stream.read(4))[0]
        if not 0 < length <= min(size - 4, 8 * 1024 * 1024):
            raise ValueError("Invalid replay footer length")
        stream.seek(-4 - length, 2)
        footer = json.loads(stream.read(length))
    raw = footer.get("statsJson")
    raw = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(raw, list) or len(raw) != len(participants):
        raise ValueError("Augment replay roster size mismatch")

    def fingerprint(team, champion, name):
        return (int(team), str(champion).casefold(), str(name).split("#", 1)[0].casefold())

    targets = {}
    for person in participants:
        key = fingerprint(person["team"], person["champion"], person["summonerName"])
        if key in targets:
            raise ValueError("Ambiguous augment participant identity")
        targets[key] = person["id"]
    ordered = []
    short_targets = {}
    for person in participants:
        short_targets.setdefault((int(person["team"]), person["champion"].casefold()), []).append(
            person["id"]
        )
    short_counts = {}
    for person in raw:
        short = (int(person["TEAM"]), person["SKIN"].casefold())
        short_counts[short] = short_counts.get(short, 0) + 1
    for person in raw:
        key = fingerprint(
            person["TEAM"],
            person["SKIN"],
            person.get("RIOT_ID_GAME_NAME") or person.get("NAME") or "Unknown player",
        )
        if key not in targets:
            # Footer strings can contain U+FFFD where the backend retained the
            # name. A unique champion on that team still identifies one player.
            short = key[:2]
            candidates = short_targets.get(short, [])
            if short_counts[short] != 1 or len(candidates) != 1:
                raise ValueError("Augment replay participant identity mismatch")
            ordered.append(candidates[0])
        else:
            ordered.append(targets[key])
    if len(set(ordered)) != len(ordered):
        raise ValueError("Duplicate augment replay participant identity")
    return ordered, raw


def _counter_bindings(metadata):
    if not metadata:
        return []
    bindings = []
    if metadata.get("counters"):
        bindings.append({"spellHash": metadata["rootSpellHash"], "counters": metadata["counters"]})
    bindings.extend(
        binding for binding in metadata.get("additionalTrackers", []) if binding.get("counters")
    )
    return bindings


FINAL_FORM_BUILD = "16.24.846.9498"


def _final_form_grants(blocks, ordered, selected):
    """Match the two simultaneous activation effects, never infer a grant from a pick alone."""
    from match_history.replay.decoder_evidence import activation_pairs

    try:
        pairs = activation_pairs(blocks, ordered)
    except ValueError:
        return []
    grants = []
    for participant, signals in pairs.items():
        time = signals.get("pair:1c65837e+0bfdae40")
        picks = set(selected.get(participant, ()))
        if (
            time is not None
            and 1344 not in picks
            and picks & (PANDORA_IDS | TRANSMUTE_RULES.keys()) == {1238}
        ):
            grants.append(
                {
                    "participantId": participant,
                    "grantingAugmentId": 1238,
                    "augmentId": 1344,
                    "firstObservedAt": time,
                }
            )
    return grants


def extract_replay_augment_trackers(
    path, build, participants, *, selected_augments=None, levels=None, blocks=None
):
    """Join recorded mode1 tooltip values to exact selected augment buff lifetimes."""
    result = {
        "schema": "league-augment-trackers/v1",
        "revision": REVISION,
        "status": "unsupported",
        "players": [],
        "provenance": {"build": build},
    }
    people = list(participants)
    if not people or len(people) > 128:
        raise ValueError("Invalid augment comparison roster")
    selected_augments = (
        selected_augments
        if selected_augments is not None
        else {p["id"]: p.get("augments", []) for p in people}
    )
    selected = {}

    def without_counter(augment_id):
        known = METADATA["augments"].get(str(augment_id), {}).get("metadataStatus") == "verified"
        return {
            "augmentId": augment_id,
            "status": "no-tracker" if known else "metadata-unavailable",
            "metrics": [],
            "reason": "No damage counter declared for this augment"
            if known
            else "Counter metadata not verified for this augment",
        }

    for person in people:
        ids = selected_augments.get(person["id"], selected_augments.get(str(person["id"]), []))
        if not isinstance(ids, (list, tuple)):
            raise ValueError("Invalid selected augment list")
        selected[person["id"]] = list(
            dict.fromkeys(int(value) for value in ids if value is not None and int(value) > 0)
        )
    modern = build in current.BUILDS
    if not modern and (build not in PROTOCOL["builds"] or build not in METADATA["builds"]):
        result["players"] = [
            {
                "participantId": person["id"],
                "augments": [
                    {
                        "augmentId": augment_id,
                        "status": "unsupported",
                        "metrics": [],
                        "reason": "Replay build has no verified augment tracker decoder",
                    }
                    for augment_id in selected[person["id"]]
                ],
            }
            for person in people
        ]
        return result
    if not any(
        METADATA["augments"].get(str(augment), {}).get("rootSpellHash") is not None
        for ids in selected.values()
        for augment in ids
    ):
        result["status"] = (
            "partial"
            if any(
                METADATA["augments"].get(str(augment_id), {}).get("metadataStatus") != "verified"
                for ids in selected.values()
                for augment_id in ids
            )
            else "available"
        )
        result["players"] = [
            {
                "participantId": person["id"],
                "augments": [without_counter(augment_id) for augment_id in selected[person["id"]]],
            }
            for person in people
        ]
        result["provenance"].update(
            {
                "values": "recorded-tooltip-variables",
                "coverage": "bundled-declarations-only",
                "reason": "No declared trackers for selected augments",
            }
        )
        return result
    ordered = _footer_identity_order(path, people, expected_build=build)
    from match_history.replay.adapters import iter_blocks

    roster = {op: set() for op in current.ROSTER_IDS} if modern else {973: set(), 1214: set()}
    tracker_ops = (311, 1127, 292) if modern else (631, 817, 838)
    grant_blocks = (
        []
        if build == FINAL_FORM_BUILD and any(1238 in picks for picks in selected.values())
        else None
    )
    packets = []
    quest_packets = []
    attribute_blocks = []
    seen_packets = set()
    for packet_order, (kind, chunk, time, packet_id, sender, payload) in enumerate(
        iter_blocks(path, new_format=True) if blocks is None else blocks
    ):
        if kind == 2 and chunk == 1 and packet_id in roster:
            roster[packet_id].add(sender)
        if grant_blocks is not None and (
            packet_id in current.ROSTER_IDS or packet_id == 311 and len(payload) in (22, 23, 26, 27)
        ):
            grant_blocks.append((kind, chunk, time, packet_id, sender, payload))
        if not modern and packet_id == ATTRIBUTE_PROFILE["packetId"]:
            attribute_blocks.append((kind, chunk, time, packet_id, sender, payload))
        if (modern and packet_id == 26 and kind == 2) or (not modern and packet_id in (304, 1175)):
            quest_packets.append((time, packet_order, kind, packet_id, payload))
        if packet_id in tracker_ops:
            identity = (time, packet_id, sender, payload)
            if identity not in seen_packets:
                seen_packets.add(identity)
                packets.append((time, len(packets), kind, packet_id, sender, payload))
    if modern:
        entities = current.roster(roster, ordered, build)
    elif roster[973] != roster[1214] or len(roster[973]) != len(ordered):
        raise ValueError("Unverified augment entity roster")
    else:
        entities = dict(zip(sorted(roster[973]), ordered))
    events = []
    acquisition_hashes = {
        (entity, metadata["rootSpellHash"]): augment
        for entity, participant in entities.items()
        for augment in selected[participant]
        if (metadata := METADATA["augments"].get(str(augment)))
        and metadata.get("rootSpellHash") is not None
    }
    if modern or build == "16.23.841.8428":
        acquisition_hashes.update(
            ((entity, ECHO_CAST_REPLAY_HASH), 2062)
            for entity, participant in entities.items()
            if 2062 in selected[participant]
        )
    acquisitions = {}
    counts = dict.fromkeys(tracker_ops, 0)
    if modern:
        events = list(current.augment_events(packets, entities, counts))
    else:
        for time, order, kind, packet_id, sender, payload in packets:
            if not math.isfinite(time) or time < 0:
                raise ValueError("Invalid augment event time")
            if packet_id == 817:
                for entry in decode_tooltip_updates(payload, build=build):
                    if entry["owner"] in entities and entry["mode"] == 1:
                        for index, value in entry["values"]:
                            if not math.isfinite(value):
                                raise ValueError("Nonfinite augment counter")
                        events.append((time, order, 2, "values", entry["owner"], entry))
                counts[817] += 1
            elif sender in entities:
                entry = (
                    decode_buff_add(payload, build=build)
                    if packet_id == 631
                    else decode_buff_remove(payload)
                )
                entry["snapshot"] = kind == 2
                events.append(
                    (
                        time,
                        order,
                        0 if packet_id == 631 else 1,
                        "add" if packet_id == 631 else "remove",
                        sender,
                        entry,
                    )
                )
                counts[packet_id] += 1
        # Keyframes may be stored after newer stream events. Timeline order owns state.
        events.sort(key=lambda event: (event[0], event[1]))
    for time, _, _, operation, entity, entry in events:
        if operation != "add" or (modern and not entry["primary"]):
            continue
        if (augment := acquisition_hashes.get((entity, entry["hash"]))) is not None:
            acquisitions.setdefault((entities[entity], augment), time)
    pandora_grants = _pandora_grants(events, entities, selected)
    transmute_grants = _transmute_grants(events, entities, selected)
    if grant_blocks:
        known = {(g["participantId"], g["grantingAugmentId"]) for g in transmute_grants}
        transmute_grants.extend(
            g
            for g in _final_form_grants(grant_blocks, ordered, selected)
            if (g["participantId"], g["grantingAugmentId"]) not in known
        )
    result["provenance"]["pandoraGrants"] = pandora_grants
    result["provenance"]["augmentReplacements"] = _pandora_replacements(
        events, entities, acquisition_hashes, pandora_grants
    )
    result["provenance"]["transmuteGrants"] = transmute_grants
    result["provenance"]["soulGrants"] = _soul_grants(events, entities)
    grant_starts = {}
    for grant in (*pandora_grants, *transmute_grants):
        participant = grant["participantId"]
        augment = grant["augmentId"]
        if augment not in selected[participant]:
            selected[participant].append(augment)
            grant_starts[(participant, augment)] = grant["firstObservedAt"]
            acquisitions[(participant, augment)] = grant["firstObservedAt"]
    result["provenance"]["augmentAcquisitions"] = [
        {"participantId": participant, "augmentId": augment, "firstObservedAt": time}
        for (participant, augment), time in sorted(acquisitions.items())
    ]
    if build in HEARTSTEEL_STICKER_BUILDS:
        stickers = _heartsteel_stickers(events, entities, acquisitions, levels)
        if stickers["observations"]:
            result["provenance"]["heartsteelStickers"] = stickers
    rows = {}
    hash_to_augments = {}
    for entity, participant in entities.items():
        for augment_id in selected[participant]:
            metadata = METADATA["augments"].get(str(augment_id))
            bindings = _counter_bindings(metadata)
            if bindings:
                groups = {}
                for binding in bindings:
                    binding_hash = binding["spellHash"]
                    groups[binding_hash] = {"counters": binding["counters"], "instances": []}
                    hash_to_augments.setdefault((entity, binding_hash), []).append(
                        (augment_id, binding_hash)
                    )
                rows[(entity, augment_id)] = {"metadata": metadata, "bindings": groups}
    active = {}
    for observation_order, (time, order, priority, operation, entity, entry) in enumerate(events):
        key = (entity, entry["slot"])
        if operation == "add":
            prior = active.get(key)
            if entry["snapshot"] and prior and prior["hash"] == entry["hash"]:
                continue
            if prior:
                prior["instance"]["ended"] = True
            active.pop(key, None)
            candidates = hash_to_augments.get((entity, entry["hash"]), [])
            if len(candidates) == 1:
                augment_id, binding_hash = candidates[0]
                if time < grant_starts.get((entities[entity], augment_id), 0):
                    continue
                instance = {
                    "values": {},
                    "history": {},
                    "peakValues": {},
                    "startedAt": time,
                    "ended": False,
                }
                rows[(entity, augment_id)]["bindings"][binding_hash]["instances"].append(instance)
                active[key] = {
                    "hash": entry["hash"],
                    "augmentId": augment_id,
                    "instance": instance,
                    "peakIndices": {
                        counter["index"]
                        for counter in rows[(entity, augment_id)]["bindings"][binding_hash][
                            "counters"
                        ]
                        if counter.get("aggregation") == "max-observed"
                        and counter["kind"] == "stat"
                    },
                }
        elif operation == "remove":
            if key in active and active[key]["hash"] == entry["hash"]:
                instance = active[key]["instance"]
                if instance["startedAt"] == time:
                    # Same-hash removal at the birth timestamp cannot prove
                    # which instance it names. Retain no ambiguous values.
                    instance["values"] = {}
                    instance["history"] = {}
                    instance["peakValues"] = {}
                instance["ended"] = True
                active.pop(key)
        elif key in active:
            bound = active[key]
            for index, value in entry["values"]:
                bound["instance"]["values"][index] = (value, time, observation_order)
                history = bound["instance"]["history"].setdefault(index, [])
                if not history or history[-1]["value"] != value:
                    history.append({"time": time, "value": value})
                if index in bound["peakIndices"]:
                    observed = (value, time, observation_order)
                    prior = bound["instance"]["peakValues"].get(index)
                    if prior is None or observed > prior:
                        bound["instance"]["peakValues"][index] = observed
    additive_quests = {
        entry["questTracker"]["questId"]
        for entry in METADATA["augments"].values()
        if entry.get("questTracker", {}).get("streamMode") == "native-u32-add"
    }
    quest_observations, quest_provenance = observe_quests(
        quest_packets,
        build=build,
        additive_quests=additive_quests,
        history_quests={
            entry["questTracker"]["questId"]
            for entry in METADATA["augments"].values()
            if entry.get("questTracker")
        },
    )
    incomplete = False
    binding_coverage = []
    for entity, participant in entities.items():
        augments = []
        for augment_id in selected[participant]:
            state = rows.get((entity, augment_id))
            if state is None:
                row = without_counter(augment_id)
                if row["status"] == "metadata-unavailable":
                    incomplete = True
                augments.append(row)
                continue
            candidates_by_metric = {}
            for binding_hash, binding in state["bindings"].items():
                counter_indices = {counter["index"] for counter in binding["counters"]}
                observed_instances = [
                    instance
                    for instance in binding["instances"]
                    if counter_indices.intersection(instance["values"])
                ]
                instance = max(
                    observed_instances,
                    key=lambda candidate: max(
                        (observed[1], observed[2])
                        for index, observed in candidate["values"].items()
                        if index in counter_indices
                    ),
                    default=None,
                )
                historical = instance is not None and (
                    instance["ended"] or instance is not binding["instances"][-1]
                )
                if instance is not None:
                    observed_indices = sorted(counter_indices.intersection(instance["values"]))
                    binding_coverage.append(
                        {
                            "participantId": participant,
                            "augmentId": augment_id,
                            "spellHash": binding_hash,
                            "observedIndices": observed_indices,
                            "lastObservedAt": max(
                                instance["values"][index][1] for index in observed_indices
                            ),
                        }
                    )
                for counter in binding["counters"]:
                    observed = instance["values"].get(counter["index"]) if instance else None
                    metric_historical = historical
                    peak = (
                        counter.get("aggregation") == "max-observed" and counter["kind"] == "stat"
                    )
                    if peak:
                        candidates = [
                            (candidate, candidate["peakValues"][counter["index"]])
                            for candidate in binding["instances"]
                            if counter["index"] in candidate["peakValues"]
                        ]
                        peak_instance, observed = max(
                            candidates, key=lambda pair: pair[1], default=(None, None)
                        )
                        metric_historical = peak_instance is not None and (
                            peak_instance["ended"] or peak_instance is not binding["instances"][-1]
                        )
                    metric = {
                        "label": counter["label"],
                        "value": observed[0] if observed else None,
                        "unit": counter["unit"],
                        "scope": counter["scope"],
                        "kind": counter["kind"],
                        "lastObservedAt": observed[1] if observed else None,
                        "variableIndex": counter["index"],
                        "sourceSpellHash": binding_hash,
                        "_observationOrder": observed[2] if observed else -1,
                        "decimals": counter.get("decimals"),
                        "observationScope": "previous-instance"
                        if metric_historical
                        else "current-instance",
                    }
                    history = [
                        {"start": candidate["startedAt"], "samples": samples}
                        for candidate in binding["instances"]
                        if (samples := candidate["history"].get(counter["index"]))
                    ]
                    if history:
                        metric["history"] = history
                    if peak:
                        metric["aggregation"] = "max-observed"
                    key = (metric["label"], metric["unit"], metric["kind"], metric["scope"])
                    prior = candidates_by_metric.get(key)
                    metric_order = (
                        metric["lastObservedAt"] if metric["lastObservedAt"] is not None else -1,
                        metric["_observationOrder"],
                    )
                    prior_order = (
                        prior["lastObservedAt"]
                        if prior and prior["lastObservedAt"] is not None
                        else -1,
                        prior["_observationOrder"] if prior else -1,
                    )
                    if prior is None or metric_order > prior_order:
                        candidates_by_metric[key] = metric
            metrics = list(candidates_by_metric.values())
            for metric in metrics:
                metric.pop("_observationOrder")
            available = sum(metric["value"] is not None for metric in metrics)
            status = (
                "available"
                if available == len(metrics)
                else "partial"
                if available
                else "unavailable"
            )
            row = {"augmentId": augment_id, "status": status, "metrics": metrics}
            if status != "available":
                incomplete = True
                row["reason"] = "No recorded value in the verified augment buff lifetime"
            augments.append(row)
        result["players"].append({"participantId": participant, "augments": augments})
    owners = {participant: owner for owner, participant in enumerate(ordered, 1)}
    for person in result["players"]:
        participant = person["participantId"]
        for row in person["augments"]:
            tracker = METADATA["augments"].get(str(row["augmentId"]), {}).get("questTracker")
            if not tracker:
                continue
            observed = quest_observations.get((owners[participant], tracker["questId"]))
            acquired = acquisitions.get((participant, row["augmentId"]))
            if observed is None or acquired is None or observed["time"] < acquired:
                continue
            metric = {
                **tracker["metric"],
                "value": observed["value"],
                "lastObservedAt": observed["time"],
                "source": "recorded-quest-progress",
                "sourceQuestId": tracker["questId"],
                "sourcePacketIndex": observed["packetIndex"],
                "observationPolicy": observed["policy"],
                "decimals": 0,
            }
            if samples := [
                {"time": time, "value": value}
                for time, value in observed.get("history", ())
                if time >= acquired
            ]:
                metric["history"] = [{"start": acquired, "samples": samples}]
            row["metrics"] = [
                prior
                for prior in row["metrics"]
                if (prior["label"], prior["kind"], prior["unit"])
                != (metric["label"], metric["kind"], metric["unit"])
            ] + [metric]
            count = sum(value["value"] is not None for value in row["metrics"])
            row["status"] = "available" if count == len(row["metrics"]) else "partial"
            if row["status"] == "available":
                row.pop("reason", None)
    incomplete = any(
        row["status"] not in ("available", "no-tracker")
        or METADATA["augments"].get(str(row["augmentId"]), {}).get("metadataStatus") != "verified"
        for person in result["players"]
        for row in person["augments"]
    )
    result["status"] = "partial" if incomplete else "available"
    result["provenance"]["questProgress"] = quest_provenance
    if not modern:
        try:
            result["nativeAttributes"] = analyze_attributes(
                path, build, entities=entities, blocks=attribute_blocks
            )
        except (ValueError, OSError, struct.error) as error:
            result["nativeAttributes"] = {
                "schema": "league-native-attributes/v1",
                "revision": ATTRIBUTE_REVISION,
                "status": "unavailable",
                "observations": [],
                "provenance": {
                    "source": "recorded-hero-replication",
                    "reason": type(error).__name__,
                },
            }
    result["provenance"].update(
        {
            "reader": "recorded-311-292-1127" if modern else "native-generated-631-817-838",
            "packetCounts": counts,
            "binding": "selected-verified-spell-hash+entity+buff-slot+lifetime",
            "observationPolicy": "last observed coherent instance; later empty instances retain historical readings",
            "bindingCoverage": binding_coverage,
            "values": "recorded-tooltip-variables",
            "finalTotalsAssumed": False,
        }
    )
    return result
