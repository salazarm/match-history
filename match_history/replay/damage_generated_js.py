"""Adapt the earlier native-generated JavaScript tables to the same verified cache."""

import collections
import json
import os
import pathlib
import subprocess
import tempfile

from match_history.analysis.damage_validation import validate_damage_events
from match_history.replay.adapters import iter_blocks
from match_history.runtime_paths import APP_ROOT

PROFILES = {
    "16.16.804.9184": ((804, 793), 642, "decoders-16.16.cjs", 3, 2, 9),
    "16.15.802.4387": ((1147, 670), 302, "decoders-16.15.cjs", 4, 0, 2),
}


def decode_damage(path, document, *, revision):
    roster_ids, packet_id, decoder, source_field, target_field, amount_field = PROFILES[
        document["source"]["build"]
    ]
    rosters = collections.defaultdict(set)
    packets = []
    for kind, chunk, at, pid, param, payload in iter_blocks(path):
        if kind == 2 and chunk == 1 and pid in roster_ids:
            rosters[pid].add(param)
        if kind == 1 and pid == packet_id:
            packets.append([at, payload.hex()])
    roster = sorted(rosters[roster_ids[0]])
    people = document["summary"]["participants"]
    if (
        len(roster) != len(people)
        or roster != sorted(rosters[roster_ids[1]])
        or not roster
        or roster != list(range(roster[0], roster[0] + len(roster)))
    ):
        raise ValueError("Unverified native-generated champion entity map")
    with tempfile.TemporaryDirectory(prefix="native-replay-damage-") as folder:
        source = pathlib.Path(folder) / "input.json"
        target = pathlib.Path(folder) / "output.json"
        source.write_text(
            json.dumps(
                {
                    "roster": roster,
                    "packets": packets,
                    "packetId": packet_id,
                    "decoder": decoder,
                    "sourceField": source_field,
                    "targetField": target_field,
                    "amountField": amount_field,
                }
            ),
            encoding="utf-8",
        )
        subprocess.run(
            [
                os.environ.get("REPLAY_NODE", "node"),
                str(APP_ROOT / "match_history/replay/decode_tagged_damage.cjs"),
                str(source),
                str(target),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        events = json.loads(target.read_text(encoding="utf-8"))
    validation = validate_damage_events(document, events)
    if validation["status"] != "passed":
        raise ValueError(
            "Native-generated damage does not reconcile with independent match evidence"
        )
    teams = {p["id"]: p["team"] for p in people}
    for event in events:
        event["relation"] = (
            "self"
            if event["source"] == event["target"]
            else "ally"
            if teams[event["source"]] == teams[event["target"]]
            else "enemy"
        )
    document["damage"] = {
        "status": "available",
        "representation": "events",
        "counterPrecision": "float32",
        "events": events,
        "samples": document["damage"].get("samples", []),
        "source": "rofl-native-generated-damage/v1",
        "validation": validation,
    }
    document["source"]["damageDecoder"] = {
        "id": "rofl-native-generated-damage",
        "revision": revision,
        "build": document["source"]["build"],
    }
    from match_history.analysis.ks import analyze_ks
    from match_history.analysis.spikes import analyze_spikes

    document.setdefault("analysis", {}).update(
        ks=analyze_ks(document), spikes=analyze_spikes(document)
    )
    return document
