"""Backfill saved local replay observations without network access or packet decoding."""

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from match_history.storage.library import ReplayLibrary, _read_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        with urllib.request.urlopen("http://127.0.0.1:8767/api/health", timeout=2) as response:
            running = json.load(response)
        if running.get("root") == str(root):
            raise SystemExit("Close Match History before reprocessing its saved files.")
    except urllib.error.URLError, TimeoutError:
        pass
    os.environ["MATCH_HISTORY_STATE_DIR"] = str(root / "state")
    state = _read_json(root / "state/library-state.json", {})
    folders = {Path(name).parent for name in state.get("files", {})}
    folders.add(root / "replays")
    acquisition = _read_json(root / "state/replay-acquisition-state.json", {})
    if acquisition.get("destinationFolder"):
        folders.add(Path(acquisition["destinationFolder"]))
    library = ReplayLibrary(root, sorted(folders))
    report = library.backfill_details()
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
