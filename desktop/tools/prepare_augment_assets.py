"""Refresh bundled augment assets from the installed League client, without storing credentials."""

import base64
import html
import json
import re
import ssl
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from match_history.league.client_history import ClientHistory  # noqa: E402 — standalone tool bootstraps repository imports.
from match_history.runtime_paths import league_lockfile  # noqa: E402 — standalone tool bootstraps repository imports.


def prepare():
    rows = ClientHistory().request("/lol-game-data/assets/v1/cherry-augments.json")
    lock = league_lockfile().read_text().split(":")
    auth = base64.b64encode(("riot:" + lock[3]).encode()).decode()
    folder = ROOT / "assets/loadouts"
    folder.mkdir(exist_ok=True)
    catalog = {}

    def fetch(row):
        identity = row["id"]
        name = row.get("nameTRA", "").strip() or f"Augment {identity}"
        target = folder / f"augments-{identity}.png"
        source = row["augmentSmallIconPath"]
        if not source.startswith("/lol-game-data/assets/"):
            raise ValueError("Unexpected asset path")
        if not target.exists():
            request = urllib.request.Request(
                f"https://127.0.0.1:{lock[2]}" + source, headers={"Authorization": "Basic " + auth}
            )
            with urllib.request.urlopen(
                request, context=ssl._create_unverified_context(), timeout=30
            ) as response:
                body = response.read()
            if not body.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid augment icon")
            target.write_bytes(body)
        rarity = row.get("rarity", "").removeprefix("k").lower()
        description = html.unescape(
            re.sub("<[^>]+>", " ", row.get("summaryDescription", ""))
        ).strip()
        return str(identity), {
            "name": name,
            "icon": "/assets/loadouts/" + target.name,
            "rarity": rarity,
            "description": " · ".join(filter(None, [rarity.title(), description])),
        }

    with ThreadPoolExecutor(max_workers=6) as pool:
        catalog = dict(pool.map(fetch, rows))
    descriptions = json.loads(
        (ROOT / "assets/augment-descriptions.json").read_text(encoding="utf-8")
    )
    for identity, entry in catalog.items():
        entry.update(descriptions.get(identity, {}))
    (ROOT / "assets/augments.json").write_text(
        json.dumps(catalog, ensure_ascii=False), encoding="utf-8"
    )
    path = ROOT / "assets/match-catalog.json"
    combined = json.loads(path.read_text(encoding="utf-8"))
    combined["augments"] = catalog
    path.write_text(
        json.dumps(combined, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(f"Bundled {len(catalog)} augment icons and metadata from installed League assets.")


if __name__ == "__main__":
    prepare()
