"""Explicitly backfill recorded augment counters from archived local replays only."""

import argparse
import json
import math
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from match_history.analysis.augment_trackers import attach_recorded_trackers
from match_history.storage.library import _atomic_json, _read_json, publish_match


def require_offline(root):
    root = Path(root).resolve()
    try:
        with urllib.request.urlopen("http://127.0.0.1:8767/api/health", timeout=2) as response:
            running = json.load(response)
        active = running.get("root")
        if active and Path(active).resolve() == root:
            raise RuntimeError("Close Match History before reprocessing its saved files.")
    except urllib.error.URLError, TimeoutError:
        pass


def archived_replay(root, document):
    relative = document.get("source", {}).get("archivePath")
    if not isinstance(relative, str) or not relative:
        return None
    folder = (root / "replays").resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        return None
    return path


def summarize(result):
    counts = Counter({"available": 0, "unavailable": 0, "zero": 0, "nonzero": 0})
    for player in result.get("players", []):
        for augment in player.get("augments", []):
            counts["augments-" + augment.get("status", "unavailable")] += 1
            for metric in augment.get("metrics", []):
                value = metric.get("value")
                if type(value) in (int, float) and math.isfinite(value):
                    counts["available"] += 1
                    counts["zero" if value == 0 else "nonzero"] += 1
                else:
                    counts["unavailable"] += 1
    return dict(counts)


def process_match(path, replay, force):
    try:
        document = _read_json(path, None)
        if not isinstance(document, dict):
            raise ValueError("Match document could not be read")
        if force:
            attach_recorded_trackers(document, replay, force=True)
        publish_match(path, document, replay_path=replay)
        result = document.get("analysis", {}).get("augmentTrackers", {})
        return {
            "matchId": document.get("matchId", path.stem),
            "status": result.get("status", "unavailable"),
            "counts": summarize(result),
            "reason": result.get("reason"),
        }
    except Exception as error:
        return {"matchId": path.stem, "status": "error", "error": type(error).__name__}


def process_matches(candidates, workers, force):
    count = min(len(candidates), max(1, min(8, workers)))
    if count <= 1:
        for path, replay in candidates:
            yield process_match(path, replay, force)
        return
    with ProcessPoolExecutor(max_workers=count) as pool:
        for future in as_completed(
            [pool.submit(process_match, path, replay, force) for path, replay in candidates]
        ):
            yield future.result()


def backfill(root, *, match_id=None, force=False, workers=2, report_path=None):
    root = Path(root).resolve()
    require_offline(root)
    report_path = (
        Path(report_path) if report_path else root / "state/augment-trackers-backfill.json"
    )
    candidates = []
    seen = set()
    skipped = Counter()
    for path in sorted((root / "cache/matches").glob("*.json"), reverse=True):
        if match_id and path.stem != match_id:
            continue
        document = _read_json(path, None)
        if not isinstance(document, dict):
            skipped["invalid-document"] += 1
            continue
        identity = document.get("matchId", path.stem)
        if identity in seen:
            skipped["duplicate-match"] += 1
            continue
        seen.add(identity)
        replay = archived_replay(root, document)
        if replay is None:
            skipped["no-archive"] += 1
            continue
        candidates.append((path, replay))
    report = {
        "schema": "league-augment-tracker-backfill/v1",
        "status": "running",
        "total": len(candidates),
        "completed": 0,
        "skipped": dict(skipped),
        "matches": [],
        "counts": {},
    }
    _atomic_json(report_path, report)

    totals = Counter()
    for row in process_matches(candidates, workers, force):
        report["matches"].append(row)
        report["completed"] += 1
        totals[row["status"]] += 1
        for key, value in row.get("counts", {}).items():
            totals["metrics-" + key] += value
        report["counts"] = dict(totals)
        _atomic_json(report_path, report)
    report["status"] = "complete"
    _atomic_json(report_path, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--match-id")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        report = backfill(
            args.root,
            match_id=args.match_id,
            force=args.force,
            workers=args.workers,
            report_path=args.report,
        )
    except RuntimeError as error:
        raise SystemExit(str(error)) from error
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "matches"}, ensure_ascii=False
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
