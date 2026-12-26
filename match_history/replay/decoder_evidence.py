"""Build-specific replay observations. An activation time is never a purchase time."""

import hashlib
from collections import defaultdict
from pathlib import Path

from match_history.replay.adapters import iter_blocks
from match_history.replay.packets.packet1268_16_24 import BUILDS, ROSTER_IDS


def activation_pairs(blocks, ordered):
    rosters = {op: set() for op in ROSTER_IDS}
    ticks = defaultdict(set)
    for kind, chunk, t, op, entity, payload in blocks:
        if kind == 2 and chunk == 1 and op in rosters:
            rosters[op].add(entity)
        if kind == 1 and op == 311 and len(payload) in (22, 23, 26, 27):
            ticks[entity, t, payload[-5:]].add((len(payload) % 2, payload[-9:-5].hex()))
    first, second = rosters.values()
    if (
        first != second
        or len(first) != len(ordered)
        or not first
        or max(first) - min(first) + 1 != len(first)
    ):
        raise ValueError("Unverified replay roster")
    owners = dict(zip(sorted(first), ordered, strict=True))
    pairs = defaultdict(dict)
    for (entity, t, _), effects in ticks.items():
        if entity not in owners or len(effects) != 2:
            continue
        even, odd = sorted(effects)
        if even[0] != 0 or odd[0] != 1:
            continue
        key = f"pair:{even[1]}+{odd[1]}"
        actor = pairs[owners[entity]]
        actor[key] = min(actor.get(key, t), t)
    return pairs


def read_pairs(root, doc):
    source = doc["source"]
    build = source["build"]
    if build not in BUILDS or not source.get("archivePath"):
        return {}
    path = (Path(root) / source["archivePath"]).resolve()
    if not path.is_relative_to((Path(root) / "replays").resolve()) or not path.is_file():
        return {}
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    expected = [source[k] for k in ("archiveSha256", "replaySha256") if source.get(k)]
    if not expected or any(v.lower() != digest for v in expected):
        raise ValueError("Replay checksum mismatch")
    from match_history.replay.replay_augment_trackers import _footer_roster

    ordered, _ = _footer_roster(path, doc["summary"]["participants"], build)
    return activation_pairs(iter_blocks(path, new_format=True), ordered)
