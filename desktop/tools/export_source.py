"""Export the distributable source without local game data or dependencies."""

import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = {
    "node_modules",
    "dist",
    "build",
    "logs",
    "cache",
    "state",
    "replays",
    "renderer",
    ".git",
    "__pycache__",
    ".venv",
    "work",
}
SOURCE_DIRS = (
    "frontend",
    "desktop",
    "assets",
    "match_history",
    "tests",
    "docs",
    ".github",
    ".vscode",
    ".agents",
)


def source_files():
    files = {
        p
        for p in ROOT.iterdir()
        if p.is_file()
        and (
            p.suffix in {".py", ".json", ".yaml", ".yml", ".toml", ".txt", ".md", ".cjs"}
            or p.name in {".editorconfig", ".gitattributes", ".gitignore", "LICENSE"}
        )
    }
    for name in SOURCE_DIRS:
        folder = ROOT / name
        if not folder.exists():
            continue
        for directory, children, names in folder.walk():
            children[:] = [child for child in children if child not in EXCLUDED]
            files.update(
                directory / name for name in names if not name.endswith((".rofl", ".log", ".pyc"))
            )
    return sorted(files)


def export_source(destination):
    version = json.loads((ROOT / "desktop/package.json").read_text(encoding="utf8"))["version"]
    output = destination / f"Match-History-{version}-source.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    private = [str(Path.home()).encode(), Path.home().as_posix().encode()]
    index = ROOT / "cache/index.json"
    if index.exists():
        for row in json.loads(index.read_text(encoding="utf8"))["matches"]:
            private.extend([row["matchId"].encode(), row["matchId"].replace("_", "-").encode()])
            for player in row["summary"]["participants"]:
                if (
                    player["id"] == row["summary"].get("selfParticipantId")
                    and len(player["summonerName"]) >= 5
                ):
                    private.append(player["summonerName"].encode())
    files = source_files()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            raw = path.read_bytes()
            if any(value in raw for value in private):
                raise ValueError(
                    "Private identity in public source: " + str(path.relative_to(ROOT))
                )
            archive.write(path, "Match-History/" + path.relative_to(ROOT).as_posix())
    print(f"Exported {len(files)} public source files: {output}")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=ROOT / "desktop/dist")
    export_source(parser.parse_args().destination)
