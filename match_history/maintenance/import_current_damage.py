"""Newest-first evidence-gated upgrade from sampled cache to detailed replay events."""

import json
import pathlib
import struct
from compression import zstd

from match_history.league.client_history import HERE
from match_history.replay.damage_current import SUPPORTED_BUILDS, decode_damage, decoder_revision
from match_history.storage.library import _atomic_json, _read_json, publish_match


def run(
    *, limit=None, verbose=True, match_ids=None, workers=1, replay_dirs=None, requested_at=None
):
    index = json.loads((HERE / "cache/index.json").read_text(encoding="utf-8"))
    folders = (
        list(replay_dirs)
        if replay_dirs is not None
        else [
            pathlib.Path.home() / "Documents/League of Legends/Replays",
            pathlib.Path.home() / "OneDrive/Documents/League of Legends/Replays",
        ]
    )
    report = {"imported": [], "alreadyDetailed": [], "unverified": [], "missing": []}
    jobs = []
    prior = _read_json(HERE / "cache/current-damage-backfill.json", {})
    parked = {row["matchId"]: row for row in prior.get("unverified", []) if "inputs" in row}
    inputs = {}
    revisions = {}
    for match in sorted(
        index["matches"], key=lambda row: row["summary"].get("playedAt") or "", reverse=True
    ):
        if match_ids is not None and match["matchId"] not in match_ids:
            continue
        if match["build"] not in SUPPORTED_BUILDS:
            continue
        identity = match["matchId"]
        cache = HERE / match["documentHref"]
        document = json.loads(cache.read_text(encoding="utf-8"))
        build = match["build"]
        if build not in revisions:
            revisions[build] = decoder_revision(build)
        if document["source"].get("damageDecoder", {}).get("revision") == revisions[build]:
            report["alreadyDetailed"].append(identity)
            continue
        path = next(
            (
                folder / (identity.replace("_", "-") + ".rofl")
                for folder in folders
                if (folder / (identity.replace("_", "-") + ".rofl")).exists()
            ),
            None,
        )
        if path is None:
            report["missing"].append(identity)
            continue
        # Rechecking a known mismatch must not consume the worker budget every pass.
        inputs[identity] = [
            revisions[build],
            cache.stat().st_mtime_ns,
            path.stat().st_mtime_ns,
            path.stat().st_size,
            requested_at(identity) if requested_at else 0,
        ]
        if parked.get(identity, {}).get("inputs") == inputs[identity]:
            report["unverified"].append(parked[identity])
            continue
        if limit is not None and len(jobs) >= limit:
            continue
        jobs.append((identity, cache, path, document))
    from concurrent.futures import ProcessPoolExecutor
    from contextlib import nullcontext

    # Each worker owns one match. Only this parent publishes cache/report writes.
    parallel = workers > 1 and len(jobs) > 1
    with (
        ProcessPoolExecutor(max_workers=min(workers, len(jobs)))
        if parallel
        else nullcontext() as pool
    ):
        pending = (
            [pool.submit(decode_damage, path, document) for _, _, path, document in jobs]
            if parallel
            else []
        )
        for index, (identity, cache, path, document) in enumerate(jobs):
            try:
                document = pending[index].result() if parallel else decode_damage(path, document)
                publish_match(cache, document)
                report["imported"].append(identity)
                if verbose:
                    print(
                        json.dumps(
                            {
                                "matchId": identity,
                                "events": len(document["damage"]["events"]),
                                "ksStatus": document["analysis"]["ks"]["status"],
                            }
                        ),
                        flush=True,
                    )
            except (ValueError, struct.error, zstd.ZstdError, OSError) as error:
                failure = {"matchId": identity, "reason": str(error)}
                if isinstance(error, ValueError):
                    failure["inputs"] = inputs[identity]
                report["unverified"].append(failure)
            _atomic_json(HERE / "cache/current-damage-backfill.json", report)
    _atomic_json(HERE / "cache/current-damage-backfill.json", report)
    if verbose:
        print(json.dumps({key: len(value) for key, value in report.items()}), flush=True)
    return report


if __name__ == "__main__":
    run()
