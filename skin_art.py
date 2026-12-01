"""Optional Riot splash artwork, fetched on demand into the user's private cache."""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

_gate = threading.BoundedSemaphore(3)
_mutex = threading.Lock()
_locks = {}
_failures = {}


def _download(url):
    with urllib.request.urlopen(url, timeout=12) as response:
        body = response.read(8 * 1024 * 1024 + 1)
    if len(body) > 8 * 1024 * 1024:
        raise ValueError("Oversized artwork response")
    return body


def _atomic(path, body):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(body)
    os.replace(temporary, path)


def artwork_path(root, champion, skin_id):
    root = Path(root)
    roster = json.loads((root / "assets/champions.json").read_text(encoding="utf-8"))
    if champion not in roster["data"] or type(skin_id) is not int or not 0 <= skin_id <= 999999999:
        raise ValueError("Unknown champion or skin")
    key = (str(root), champion, skin_id)
    with _mutex:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        folder = root / "cache/artwork"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{champion}_{skin_id}.jpg"
        if path.is_file():
            return path
        if time.monotonic() < _failures.get(key, 0):
            raise ValueError("Artwork temporarily unavailable")
        with _gate:
            try:
                number = 0
                fallback_reason = None
                if skin_id:
                    metadata = folder / f"{champion}.json"
                    if not metadata.exists():
                        raw = _download(
                            f"https://ddragon.leagueoflegends.com/cdn/{roster['version']}/data/en_US/champion/{champion}.json"
                        )
                        parsed = json.loads(raw)["data"][champion]
                        _atomic(metadata, json.dumps(parsed).encode())
                    skins = json.loads(metadata.read_text(encoding="utf-8"))["skins"]
                    skin = next(
                        (s for s in skins if int(s["id"]) == skin_id or s["num"] == skin_id), None
                    )
                    if skin is None:
                        fallback_reason = "recorded-skin-absent-from-catalog"
                    else:
                        number = skin.get("parentSkin", skin["num"])
                try:
                    body = _download(
                        f"https://ddragon.leagueoflegends.com/cdn/img/champion/splash/{champion}_{number}.jpg"
                    )
                except urllib.error.HTTPError as error:
                    if error.code != 404 or not number:
                        raise
                    fallback_reason = "recorded-skin-splash-unavailable"
                    number = 0
                    body = _download(
                        f"https://ddragon.leagueoflegends.com/cdn/img/champion/splash/{champion}_0.jpg"
                    )
                if not body.startswith(b"\xff\xd8\xff") or not body.endswith(b"\xff\xd9"):
                    raise ValueError("Invalid splash image")
                _atomic(
                    path.with_suffix(".source.json"),
                    json.dumps(
                        {
                            "champion": champion,
                            "recordedSkinId": skin_id,
                            "resolvedSkinNumber": number,
                            "fallbackReason": fallback_reason,
                            "catalogVersion": roster["version"],
                        }
                    ).encode(),
                )
                _atomic(path, body)
                return path
            except OSError, ValueError, KeyError, TypeError:
                _failures[key] = time.monotonic() + 300
                raise ValueError("Artwork unavailable") from None
