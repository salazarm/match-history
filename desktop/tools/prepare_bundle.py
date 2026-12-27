"""Build the distributable payload from an explicit public-file allowlist."""

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
DEST = ROOT / "desktop/build/backend"
PYTHON_VERSION = "3.14.10"
PYTHON_SHA256 = "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159"


def prepare_portraits():
    """Require the full pinned roster, rather than only locally played champions."""
    from concurrent.futures import ThreadPoolExecutor

    roster = json.loads((ROOT / "assets/champions.json").read_text(encoding="utf8"))
    folder = ROOT / "assets/champions"
    folder.mkdir(parents=True, exist_ok=True)

    def fetch(champion):
        path = folder / (champion + ".png")
        if not path.exists():
            url = f"https://ddragon.leagueoflegends.com/cdn/{roster['version']}/img/champion/{champion}.png"
            with urllib.request.urlopen(url, timeout=30) as response:
                image = response.read()
            if not image.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid portrait: " + champion)
            path.write_bytes(image)
        if not path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid portrait: " + champion)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(fetch, roster["data"]))
    print(f"Bundling all {len(roster['data'])} champion portraits ({roster['version']}).")


def public_files(*, research=False):
    package = ROOT / "match_history"
    files = list(package.glob("*.py"))
    for folder in ("analysis", "league", "maintenance", "replay", "replay/packets", "storage"):
        files += list((package / folder).glob("*.py"))
    if not research:
        files = [p for p in files if p.name != "decoder_lab.py"]
    files += list((package / "replay").glob("decode_*.cjs"))
    files += list((package / "replay/packets/assets").glob("packet*.json"))
    files += [ROOT / "LICENSE", ROOT / "THIRD_PARTY_NOTICES.md"]
    renderer = ROOT / "renderer"
    if not (renderer / "index.html").is_file():
        raise ValueError("Run pnpm build before preparing the desktop bundle")
    files += [p for p in renderer.rglob("*") if p.is_file()]
    assets = ROOT / "assets"
    files += [
        assets / name
        for name in [
            "champions.json",
            "champion-abilities.json",
            "items-16.15.json",
            "buy-item-table-16.15.json",
            "decoders-16.15.cjs",
            "decoders-16.16.cjs",
            "damage-origin-16.23.json",
            "augment-damage-effects-16.23.json",
            "augment-tracker-metadata-16.23.json",
            "replay-augment-trackers-16.23.json",
            "replay-item-trackers-16.23.json",
            "item-tracker-metadata-16.23.json",
            "replay-appearance-16.23.json",
            "replay-attributes-16.23.json",
            "replay-quests-16.23.json",
            "replay-cooldowns-16.23.json",
            "BeaufortforLOL-Bold.woff",
            "Spiegel-Regular.woff",
            "back-arrow.svg",
            "history-emblem.svg",
            "portrait-placeholder.svg",
            "howling-abyss.png",
        ]
    ]
    files += list((assets / "champions").glob("*.png"))
    files += list((assets / "metrics").glob("*.svg"))
    files += [
        assets / "match-catalog.json",
        assets / "augments.json",
        assets / "augment-descriptions.json",
    ] + list((assets / "loadouts").glob("*.png"))
    files += [
        assets / name
        for name in [
            "app-icon.svg",
            "app-icon.ico",
            "app-icon-32.png",
            "app-icon-256.png",
            "app-icon-1024.png",
        ]
    ]
    return files


def verify_static_assets(files):
    """Fail a release if UI resource references would require an unbundled file."""
    import posixpath
    import re

    included = {p.relative_to(ROOT).as_posix() for p in files}
    import struct
    import zlib

    for path in files:
        if path.suffix != ".png":
            continue
        raw = path.read_bytes()
        offset = 8
        packed = []
        ended = False
        if raw[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("Invalid PNG: " + str(path))
        while offset < len(raw):
            length = struct.unpack_from(">I", raw, offset)[0]
            kind = raw[offset + 4 : offset + 8]
            body = raw[offset + 8 : offset + 8 + length]
            crc = struct.unpack_from(">I", raw, offset + 8 + length)[0]
            if zlib.crc32(kind + body) != crc:
                raise ValueError("Corrupt PNG: " + str(path))
            if kind == b"IDAT":
                packed.append(body)
            offset += 12 + length
            if kind == b"IEND":
                ended = True
                break
        if not ended or not packed or not zlib.decompress(b"".join(packed)):
            raise ValueError("Incomplete PNG: " + str(path))
    for path in [
        p for p in files if p.suffix in (".html", ".css") and p.is_relative_to(ROOT / "renderer")
    ]:
        content = path.read_text(encoding="utf8")
        for reference in re.findall(
            r'(?:src=["\']([^"\']+)|href=["\']([^"\']+)|url\(["\']?([^\s\)"\']+))', content
        ):
            value = next(v for v in reference if v)
            if value.startswith("data:") or value.startswith("#"):
                continue
            if "://" in value:
                raise ValueError("Remote renderer asset: " + value)
            target = (
                value.lstrip("/")
                if value.startswith("/")
                else posixpath.normpath(
                    posixpath.join(path.parent.relative_to(ROOT).as_posix(), value)
                )
            )
            if target not in included:
                raise ValueError("Unbundled renderer asset: " + target)
    print("Verified local fonts, scripts, icons, portraits, and decoder data.")
    catalog = json.loads((ROOT / "assets/match-catalog.json").read_text(encoding="utf8"))
    for kind in ("items", "spells", "runes", "augments"):
        for entry in catalog[kind].values():
            if entry["icon"].lstrip("/") not in included:
                raise ValueError("Unbundled loadout icon: " + entry["icon"])
    abilities = json.loads((ROOT / "assets/champion-abilities.json").read_bytes())
    for champion in abilities.values():
        for ability in champion:
            if ability["icon"].lstrip("/") not in included:
                raise ValueError("Unbundled ability icon: " + ability["icon"])


def verify_runtime_imports(destination):
    """Fail packaging when startup imports depend on missing files or local state."""
    script = r"""
import importlib, json, os, sys
root = os.path.normcase(os.getcwd())
system = os.path.normcase(os.environ.get("SystemRoot", "C:/Windows"))
def inside(path, parent):
    try:
        return os.path.commonpath((os.path.normcase(os.path.abspath(path)), parent)) == parent
    except ValueError:
        return False
def audit(event, args):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo", "subprocess.Popen", "os.system", "os.startfile"}:
        raise RuntimeError("Bundled startup attempted an external operation: " + event)
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.truncate", "os.symlink", "os.link", "os.chmod", "os.utime"}:
        raise RuntimeError("Bundled startup attempted a filesystem mutation: " + event)
    if event == "open":
        path, mode, flags = args
        if (isinstance(mode, str) and any(value in mode for value in "wax+")) or flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
            raise RuntimeError("Bundled startup attempted a file write")
        if isinstance(path, (str, bytes)) and not (inside(path, root) or inside(path, system)):
            raise RuntimeError("Bundled startup attempted to read outside the runtime")
sys.addaudithook(audit)
names = ("match_history.server", "match_history.replay.replay_item_trackers", "match_history.replay.replay_augment_trackers", "match_history.replay.replay_attributes", "match_history.replay.replay_quests", "match_history.analysis.augment_stat_bonuses", "match_history.league.replay_playback")
for name in names:
    module = importlib.import_module(name)
    if not inside(module.__file__, root):
        raise RuntimeError("Startup module resolved outside the runtime: " + name)
from match_history.replay.damage_current import decoder_revision
from match_history.replay.packets.packet901_16_24 import _champion_markers
assert _champion_markers("Mel"), "Bundled cast catalog has no Mel entries"
assert decoder_revision("16.24.846.9498"), "Bundled 26.24 damage profile unavailable"
print(json.dumps({"modules": list(names), "readerRevision": sys.modules["match_history.replay.replay_augment_trackers"].REVISION}))
"""
    result = subprocess.run(
        [str(destination / "python/python.exe"), "-I", "-B", "-c", script],
        cwd=destination,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise ValueError("Bundled runtime startup import check failed:\n" + result.stderr)
    print("Verified isolated bundled startup imports: " + result.stdout.strip())


def prepare(*, research=False):
    prepare_portraits()
    payload = public_files(research=research)
    has_lab = any(
        b"Help improve match analysis" in p.read_bytes() for p in payload if p.suffix == ".js"
    )
    if has_lab != research:
        raise ValueError("Renderer research mode does not match the requested package")
    verify_static_assets(payload)
    if DEST.resolve().parent != (ROOT / "desktop/build").resolve() or DEST.name != "backend":
        raise ValueError("Unexpected bundle target")
    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.mkdir(parents=True, exist_ok=True)
    for source in payload:
        target = DEST / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    if research:
        (DEST / "match_history/research.enabled").write_text("internal", encoding="ascii")
    archive = ROOT / "desktop/build" / f"python-{PYTHON_VERSION}-embed-amd64.zip"
    if not archive.exists():
        with urllib.request.urlopen(
            f"https://www.python.org/ftp/python/{PYTHON_VERSION}/{archive.name}", timeout=90
        ) as response:
            archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != PYTHON_SHA256:
        raise ValueError("Python archive checksum mismatch")
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(DEST / "python")
    (DEST / "python/python314._pth").write_text("python314.zip\n.\n..\n", encoding="ascii")
    verify_runtime_imports(DEST)
    files = {
        p.relative_to(DEST).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(DEST.rglob("*"))
        if p.is_file() and p.name != "runtime-manifest.json"
    }
    for name in files:
        if any(
            part in ("cache", "matches", "replays", "state", "logs", "__pycache__")
            for part in pathlib.PurePosixPath(name).parts
        ) or name.endswith(".rofl"):
            raise ValueError("Private/runtime data in release: " + name)
    manifest = {"schema": "match-history-runtime/v1", "python": PYTHON_VERSION, "files": files}
    (DEST / "runtime-manifest.json").write_text(
        json.dumps(manifest, sort_keys=True), encoding="utf8"
    )
    print(
        f"Prepared clean payload: {len(files)} files; no histories, replay files, logs, or credentials."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--research", action="store_true")
    prepare(research=parser.parse_args().research)
