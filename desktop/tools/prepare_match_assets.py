"""Bundle the complete pinned item, summoner spell and rune catalogs for offline UI."""

import concurrent.futures
import html
import json
import pathlib
import re
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
VERSION = "16.24.1"
CDN = "https://ddragon.leagueoflegends.com/cdn/"


def prepare():
    assets = ROOT / "assets"
    folder = assets / "loadouts"
    folder.mkdir(parents=True, exist_ok=True)

    def read(name):
        with urllib.request.urlopen(
            f"{CDN}{VERSION}/data/en_US/{name}.json", timeout=40
        ) as response:
            return json.load(response)

    catalog = {"version": VERSION, "items": {}, "spells": {}, "runes": {}}
    catalog["augments"] = json.loads((assets / "augments.json").read_text(encoding="utf8"))
    jobs = {}

    def add(kind, identity, value, url):
        filename = f"{kind}-{identity}.png"
        target = folder / filename
        catalog[kind][str(identity)] = {
            "name": value["name"],
            "icon": "/assets/loadouts/" + filename,
            "description": html.unescape(
                re.sub(
                    "<[^>]+>",
                    " ",
                    re.sub(
                        r"<br\s*/?>|</(?:mainText|stats|section)>",
                        "\n",
                        value.get("description", value.get("longDesc", "")),
                        flags=re.I,
                    ),
                )
            ).strip(),
        }
        jobs[target] = url

    for identity, value in read("item")["data"].items():
        add("items", identity, value, f"{CDN}{VERSION}/img/item/" + value["image"]["full"])
    legacy = json.loads((assets / "items-16.15.json").read_text(encoding="utf8"))
    for identity, value in legacy["data"].items():
        if identity in catalog["items"]:
            continue
        add(
            "items", identity, value, f"{CDN}{legacy['version']}/img/item/" + value["image"]["full"]
        )
        catalog["items"][identity]["metadataVersion"] = legacy["version"]
    for value in read("summoner")["data"].values():
        add("spells", value["key"], value, f"{CDN}{VERSION}/img/spell/" + value["image"]["full"])
    for style in read("runesReforged"):
        add("runes", style["id"], style, CDN + "img/" + style["icon"])
        for slot in style["slots"]:
            for rune in slot["runes"]:
                add("runes", rune["id"], rune, CDN + "img/" + rune["icon"])

    def fetch(job):
        path, url = job
        if not path.exists():
            with urllib.request.urlopen(url, timeout=40) as response:
                data = response.read()
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid icon: " + path.name)
            path.write_bytes(data)
        if not path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid icon: " + path.name)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch, jobs.items()))
    (assets / "match-catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
    )
    print(f"Bundled {len(jobs)} loadout icons and names ({VERSION}).")


if __name__ == "__main__":
    prepare()
