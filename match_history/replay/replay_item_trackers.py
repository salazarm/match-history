"""Recorded item tooltip counters joined to explicit replay inventory identities."""

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from match_history.replay.packets import tracker_records_16_24 as records
from match_history.replay.replay_augment_trackers import (
    REVISION as TOOLTIP_REVISION,
)
from match_history.replay.replay_augment_trackers import (
    _footer_identity_order,
    _varuint,
    decode_tooltip_updates,
)
from match_history.replay.replay_items import THE_COLLECTOR
from match_history.runtime_paths import APP_ROOT

HERE = APP_ROOT
ASSET = HERE / "assets/replay-item-trackers-16.23.json"
METADATA_PATH = HERE / "assets/item-tracker-metadata-16.23.json"
PROFILE = json.loads(ASSET.read_text(encoding="utf-8"))
METADATA = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
HEARTSTEEL_STACKS = {
    "label": "Recorded Heartsteel bonus health",
    "index": 0,
    "unit": "health",
    "kind": "stat",
    "scope": "item-stacks",
    "decimals": 0,
}
REVISION = hashlib.sha256(
    Path(__file__).read_bytes()
    + Path(records.__file__).read_bytes()
    + ASSET.read_bytes()
    + METADATA_PATH.read_bytes()
    + TOOLTIP_REVISION.encode()
).hexdigest()[:20]


def decode_item_add(payload):
    """Read packet840's bounded item-ID/inventory-slot identity prefix."""
    if not payload:
        raise ValueError("Truncated item add header")
    profile = PROFILE["buy840"]
    header = payload[0]
    cursor = 1 + profile["costSizes"][(header >> 3) & 7]
    if cursor > len(payload):
        raise ValueError("Truncated item add cost")
    if not header & 1:
        return {"itemId": 0, "slot": 0, "prefixBytes": cursor}
    if cursor + 3 > len(payload):
        raise ValueError("Truncated item identity header")
    item_header = payload[cursor : cursor + 3]
    cursor += 3
    item = profile["itemCases"][item_header[2] & 7]
    if item is None:
        item, cursor = _varuint(payload, cursor, profile["itemBytes"])
    slot = profile["slotCases"][item_header[1] & 7]
    if slot is None:
        if cursor >= len(payload):
            raise ValueError("Truncated item inventory slot")
        slot = profile["slotBytes"][payload[cursor]]
        cursor += 1
    return {"itemId": item, "slot": slot, "prefixBytes": cursor}


def decode_item_remove(payload):
    profile = PROFILE["remove797"]
    if len(payload) < 2:
        raise ValueError("Truncated item remove header")
    header = payload[0]
    cursor = (
        2
        + profile["wordSizes"][(header >> 7) + ((payload[1] & 3) * 2)]
        + profile["flagSizes"][header & 7]
    )
    case = profile["slotCases"][(header >> 3) & 7]
    if case["size"]:
        if cursor >= len(payload):
            raise ValueError("Truncated item remove slot")
        slot = case["values"][payload[cursor]]
        cursor += 1
    else:
        slot = case["constant"]
    if cursor != len(payload):
        raise ValueError("Invalid item remove boundary")
    return slot


def decode_item_swap(payload):
    if not payload:
        raise ValueError("Truncated item swap header")
    cursor = 1
    slots = []
    for name, selector in (("source", payload[0] & 7), ("destination", (payload[0] >> 3) & 7)):
        case = PROFILE["swap226"][name][selector]
        if case["size"]:
            if cursor >= len(payload):
                raise ValueError("Truncated item swap slot")
            slots.append(case["values"][payload[cursor]])
            cursor += 1
        else:
            slots.append(case["constant"])
    if cursor != len(payload):
        raise ValueError("Invalid item swap boundary")
    return slots


def extract_replay_item_trackers(
    path, build, participants, *, selected_items=None, include_history=False, blocks=None
):
    result = {
        "schema": "league-item-trackers/v1",
        "revision": REVISION,
        "status": "unsupported",
        "players": [],
        "provenance": {
            "build": build,
            "reader": "native-generated-840-797-226-817",
            "binding": "native-item-id+inventory-slot+lifetime+mode3",
            "values": "recorded-tooltip-variables",
            "finalTotalsAssumed": False,
        },
    }
    people = list(participants)
    if not people or len(people) > 128:
        raise ValueError("Invalid item comparison roster")
    selected_items = (
        selected_items
        if selected_items is not None
        else {p["id"]: p.get("items", []) for p in people}
    )
    selected = {
        p["id"]: list(selected_items.get(p["id"], selected_items.get(str(p["id"]), [])))
        for p in people
    }

    modern = build in records.BUILDS
    if modern:
        result["provenance"]["reader"] = "recorded-1288-225-252-292"

    def item_counters(item_id):
        if item_id == 3084 and (modern or build == "16.23.841.8428"):
            # Slot 0 starts at zero after purchase and records only stacked health.
            return (HEARTSTEEL_STACKS,)
        return METADATA["items"].get(str(item_id), {}).get("counters", ())

    def unavailable(item_id, slot, unsupported=False):
        known = METADATA["items"].get(str(item_id), {}).get("metadataStatus") == "verified"
        return {
            "itemId": item_id,
            "inventorySlot": slot,
            "metrics": [],
            "status": "unsupported"
            if unsupported
            else "no-tracker"
            if known
            else "metadata-unavailable",
            "reason": "Replay build has no verified item tracker decoder"
            if unsupported
            else "No reported counter declared for this item"
            if known
            else "Counter metadata not verified for this item",
        }

    supported = modern or (build in PROFILE["builds"] and build in METADATA["builds"])
    declared = any(
        item_counters(item_id) for items in selected.values() for item_id in items if item_id
    )
    if not supported or (not declared and not include_history):
        result["players"] = [
            {
                "participantId": p["id"],
                "items": [
                    unavailable(item_id, slot, not supported)
                    for slot, item_id in enumerate(selected[p["id"]])
                    if item_id
                ],
            }
            for p in people
        ]
        if supported:
            result["status"] = (
                "partial"
                if any(
                    row["status"] == "metadata-unavailable"
                    for p in result["players"]
                    for row in p["items"]
                )
                else "available"
            )
        return result
    ordered = _footer_identity_order(path, people, expected_build=build)
    from match_history.replay.adapters import iter_blocks

    rosters = {op: set() for op in records.ROSTER_IDS} if modern else {973: set(), 1214: set()}
    buy, remove, swap, values = (1288, 225, 252, 292) if modern else (840, 797, 226, 817)
    ops = (buy, remove, swap, values)
    packets = []
    seen = set()
    source = iter_blocks(path, new_format=True) if blocks is None else blocks
    for kind, chunk, time, packet_id, sender, payload in source:
        if kind == 2 and chunk == 1 and packet_id in rosters:
            rosters[packet_id].add(sender)
        if packet_id in ops and (not modern or kind == 1 or packet_id == values):
            key = (time, packet_id, sender, payload)
            if key not in seen:
                seen.add(key)
                packets.append((time, len(packets), packet_id, sender, payload))
    if modern:
        entities = records.roster(rosters, ordered, build)
    elif rosters[973] != rosters[1214] or len(rosters[973]) != len(ordered):
        raise ValueError("Unverified item entity roster")
    else:
        entities = dict(zip(sorted(rosters[973]), ordered))
    active = {}
    tracked_history = {}
    collector_ownership = defaultdict(dict)
    counts = dict.fromkeys(ops, 0)
    skipped = 0
    for time, order, packet_id, sender, payload in sorted(
        packets, key=lambda row: (row[0], row[1])
    ):
        if not math.isfinite(time) or time < 0:
            raise ValueError("Invalid item event time")
        if packet_id == values:
            updates = (
                records.tooltips(payload)
                if modern
                else decode_tooltip_updates(payload, build=build)
            )
            for entry in updates:
                key = (entry["owner"], entry["slot"])
                if entry["mode"] == 3 and key in active:
                    for index, value in entry["values"]:
                        if not math.isfinite(value):
                            raise ValueError("Nonfinite item counter")
                        active[key]["values"][index] = (value, time)
                        samples = active[key]["history"].setdefault(index, [])
                        if not samples or samples[-1]["value"] != value:
                            samples.append({"time": time, "value": value})
            counts[values] += 1
        elif sender in entities:
            if modern:
                try:
                    decoded = {
                        buy: records.item_add,
                        remove: records.item_remove,
                        swap: records.item_swap,
                    }[packet_id](payload)
                except KeyError, IndexError, ValueError:
                    # The affected slot cannot be proven. End this owner's
                    # bindings until the next explicit purchases.
                    for slot in range(10):
                        active.pop((sender, slot), None)
                    skipped += 1
                    continue
            if packet_id == buy:
                item = decoded if modern else decode_item_add(payload)
                if item["itemId"] and 0 <= item["slot"] < 10:
                    active[(sender, item["slot"])] = {
                        "itemId": item["itemId"],
                        "values": {},
                        "history": {},
                        "acquiredAt": time,
                    }
                    key = (sender, item["itemId"])
                    if item_counters(item["itemId"]):
                        tracked_history.setdefault(key, []).append(active[sender, item["slot"]])
            elif packet_id == remove:
                active.pop((sender, decoded if modern else decode_item_remove(payload)), None)
            else:
                source, destination = decoded if modern else decode_item_swap(payload)
                left = active.pop((sender, source), None)
                right = active.pop((sender, destination), None)
                if 0 <= source < 10 and 0 <= destination < 10:
                    if left is not None:
                        active[(sender, destination)] = left
                    if right is not None:
                        active[(sender, source)] = right
            counts[packet_id] += 1
            owns_collector = any(
                active.get((sender, slot), {}).get("itemId") == THE_COLLECTOR for slot in range(10)
            )
            if owns_collector or sender in collector_ownership:
                history = collector_ownership[sender]
                if not history or next(reversed(history.values())) != owns_collector:
                    history[time] = owns_collector
    incomplete = bool(skipped)
    if skipped:
        result["provenance"]["skippedInventoryChanges"] = skipped
    for entity, participant_id in entities.items():
        items = []
        final = selected[participant_id]
        entries = [(slot, item_id) for slot, item_id in enumerate(final) if item_id]
        if include_history:
            entries.extend(
                (None, item_id)
                for (owner, item_id), instances in tracked_history.items()
                if owner == entity
                and item_id not in final
                and any(row["history"] for row in instances)
            )
        for slot, item_id in entries:
            counters = item_counters(item_id)
            if not counters:
                row = unavailable(item_id, slot)
                incomplete |= row["status"] == "metadata-unavailable"
                items.append(row)
                continue
            current = active.get((entity, slot))
            values = current["values"] if current and current["itemId"] == item_id else {}
            metrics = []
            for counter in counters:
                observed = values.get(counter["index"])
                history = [
                    {"start": instance["acquiredAt"], "samples": samples}
                    for instance in tracked_history.get((entity, item_id), ())
                    if (samples := instance["history"].get(counter["index"]))
                ]
                metrics.append(
                    {
                        "label": counter["label"],
                        "value": observed[0] if observed else None,
                        "unit": counter["unit"],
                        "kind": counter["kind"],
                        "scope": counter["scope"],
                        "decimals": counter.get("decimals"),
                        "variableIndex": counter["index"],
                        "lastObservedAt": observed[1] if observed else None,
                        **({"history": history} if history else {}),
                    }
                )
            available = sum(
                m["value"] is not None or (slot is None and bool(m.get("history"))) for m in metrics
            )
            status = (
                "available"
                if available == len(metrics)
                else "partial"
                if available
                else "unavailable"
            )
            row = {"itemId": item_id, "status": status, "metrics": metrics}
            if slot is not None:
                row["inventorySlot"] = slot
            if status != "available":
                incomplete = True
                row["reason"] = "No recorded value in the verified item inventory lifetime"
            items.append(row)
        result["players"].append({"participantId": participant_id, "items": items})
    result["status"] = "partial" if incomplete else "available"
    if collector_ownership:
        result["collectorOwnership"] = {
            entities[sender]: sorted(history.items())
            for sender, history in collector_ownership.items()
        }
    result["provenance"].update(
        {
            "binding": "native-item-id+inventory-slot+lifetime",
            "tooltipMode": 3,
            "packetCounts": counts,
            "values": "recorded-tooltip-variables",
            "finalTotalsAssumed": False,
        }
    )
    return result
