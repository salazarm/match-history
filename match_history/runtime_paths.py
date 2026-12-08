"""Filesystem locations shared by development and the packaged desktop app."""

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


def state_directory(root):
    configured = os.environ.get("MATCH_HISTORY_STATE_DIR") or os.environ.get("RIFT_STATE_DIR")
    return Path(configured) if configured else Path(root).parent.parent / "work"


def league_lockfile():
    """Locate the existing League installation without storing its credentials."""
    import json

    configured = os.environ.get("MATCH_HISTORY_LEAGUE_DIR") or os.environ.get("RIFT_LEAGUE_DIR")
    candidates = [Path(configured) / "lockfile"] if configured else []
    candidates.append(Path("C:/Riot Games/League of Legends/lockfile"))
    installs = (
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Riot Games/RiotClientInstalls.json"
    )
    try:
        data = json.loads(installs.read_text(encoding="utf8"))
        for install in data.get("associated_client", {}):
            if Path(install).name.lower() == "leagueclient.exe":
                candidates.append(Path(install).parent / "lockfile")
    except OSError, ValueError, TypeError:
        pass
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return next(
        (
            candidate
            for candidate in candidates
            if (candidate.parent / "LeagueClient.exe").is_file()
        ),
        candidates[0],
    )


def league_installation_directory():
    lockfile = league_lockfile()
    return (
        str(lockfile.parent.resolve())
        if lockfile.is_file() or (lockfile.parent / "LeagueClient.exe").is_file()
        else None
    )
