"""Bundle pinned Data Dragon ability descriptions and icons for Actions."""

import html
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
VERSION = json.loads((ASSETS / "champions.json").read_bytes())["version"]
CDN = f"https://ddragon.leagueoflegends.com/cdn/{VERSION}"
PNG = b"\x89PNG\r\n\x1a\n"


def download(url):
    with urllib.request.urlopen(url, timeout=25) as response:
        return response.read()


def ability(entry, icons):
    image = entry["image"]
    group, filename = image["group"], image["full"]
    target = f"ability-{group}-{filename}"
    icons[target] = f"{CDN}/img/{group}/{filename}"
    description = html.unescape(re.sub(r"<[^>]+>", " ", entry["description"]))
    return {
        "name": html.unescape(entry["name"]),
        "description": " ".join(description.split()),
        "icon": f"/assets/loadouts/{target}",
        "effect": entry.get("id", ""),
    }


def ensure_icon(source):
    filename, url = source
    target = ASSETS / "loadouts" / filename
    body = target.read_bytes() if target.exists() else download(url)
    if not body.startswith(PNG):
        raise ValueError(f"Invalid ability icon {filename}")
    if not target.exists():
        target.write_bytes(body)


def main():
    champions = json.loads(download(f"{CDN}/data/en_US/championFull.json"))["data"]
    icons = {}
    catalog = {
        champion: [ability(entry, icons) for entry in [details["passive"], *details["spells"]]]
        for champion, details in champions.items()
    }
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(ensure_icon, icons.items()))
    (ASSETS / "champion-abilities.json").write_text(
        json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf8"
    )
    print(f"Bundled {len(catalog)} champions and {len(icons)} ability icons.")


if __name__ == "__main__":
    main()
