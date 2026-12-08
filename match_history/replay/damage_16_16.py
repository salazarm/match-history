"""Damage adapter for the locally verified16.16.804.9184 executable layout."""

import collections
import json
import os
import pathlib
import subprocess
import tempfile

from match_history.replay.adapters import iter_blocks
from match_history.runtime_paths import APP_ROOT

BUILD = "16.16.804.9184"


def decode_damage(path, document):
    if document["source"]["build"] != BUILD:
        raise ValueError("Unsupported16.16 damage build")
    rosters = collections.defaultdict(set)
    packets = []
    for kind, chunk, t, pid, param, payload in iter_blocks(path):
        if kind == 2 and chunk == 1 and pid in (804, 793):
            rosters[pid].add(param)
        if kind == 1 and pid == 642:
            packets.append([t, param, payload.hex()])
    roster = sorted(rosters[804])
    people = document["summary"]["participants"]
    if (
        roster != sorted(rosters[793])
        or len(roster) != len(people)
        or roster != list(range(roster[0], roster[0] + len(roster)))
    ):
        raise ValueError("Unverified champion entity mapping")
    with tempfile.TemporaryDirectory(prefix="replay16-16-") as folder:
        source = pathlib.Path(folder) / "input.json"
        target = pathlib.Path(folder) / "output.json"
        source.write_text(
            json.dumps(
                {"roster": roster, "teams": [p["team"] for p in people], "packets": packets}
            ),
            encoding="utf-8",
        )
        subprocess.run(
            [
                os.environ.get("REPLAY_NODE", "node"),
                str(APP_ROOT / "match_history/replay/decode_16_16.cjs"),
                str(source),
                str(target),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        events = json.loads(target.read_text(encoding="utf-8"))
    from match_history.analysis.damage_validation import validate_damage_events

    samples = document["damage"].get("samples", [])
    validation = validate_damage_events(document, events)
    if validation["status"] != "passed":
        raise ValueError("Decoded damage differs from independent match evidence")
    document["damage"] = {
        "status": "available",
        "representation": "events",
        "counterPrecision": "float32",
        "events": events,
        "samples": samples,
        "source": "rofl-16.16-damage/v1",
        "validation": validation,
    }
    document["source"]["damageDecoder"] = {
        "id": "rofl-16.16-damage",
        "revision": "1",
        "build": BUILD,
    }
    from match_history.analysis.ks import analyze_ks
    from match_history.analysis.spikes import analyze_spikes

    document.setdefault("analysis", {}).update(
        ks=analyze_ks(document), spikes=analyze_spikes(document)
    )
    return document
