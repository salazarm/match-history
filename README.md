# Match History

A Windows desktop app for exploring League of Legends match history and replay
analysis. The interface is built with React and TypeScript and is shared by the
browser and Electron desktop app.

[Download the latest Windows app](https://github.com/salazarm/match-history/releases/latest)

## Use the app

Download the `.exe` under **Assets** on the release page and open it on Windows x64.
Python and Node are included where needed; you do not need to install development tools.
Keep League of Legends running and signed in to sync games and download replays.

First launch records a sync baseline. Later refreshes import games completed since
the last successful sync. Use **Download & Analyze** to process a listed older game.
Download limits and unavailable replays are reported in the app.

The app includes damage graphs, elimination timelines, an advanced scoreboard and
statistics, a kill map, an action timeline, spike analysis, and item/augment tooltips.
Detailed replay features depend on verified support for the replay's exact build.
Recorded zeroes and missing observations are kept distinct.

Use the overview timeline to inspect all ten champions at a recorded point in the
match. The **Final stats** view compares observed champion attributes by team.
**Play replay** opens a verified saved replay through League; active games and
matchmaking prevent playback. Leaving a match resets its detail view, while live
analysis updates preserve the current view.

## Your data

Games, derived caches, and raw replay archives are stored under
`%APPDATA%\Rift Review\library`. Existing saved games remain available offline.
Replay archives retain verified source checksums and can be reprocessed for new
features without downloading the same game again.

The executable contains no developer match history, replay files, or credentials.
The loopback backend reads the running League client's authentication locally;
credentials are not persisted in the app's library or sent to the renderer.
Custom League installations are detected from Riot metadata, with `RIFT_LEAGUE_DIR`
available as an override.

With the app closed, backend maintenance commands can reprocess local files:

```powershell
python backfill_local.py --root "<library folder>"
python backfill_augment_trackers.py --root "<library folder>"
```

These explicit commands use retained local replay data. They do not enable historical
backfilling at startup. A replay that no longer exists locally cannot be reconstructed
from summary-only data.

## Develop

Install Node 24, pnpm 11.25.0, and Python 3.14, then:

```powershell
pnpm install --frozen-lockfile
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
pnpm dev
```

The repository is a pnpm workspace with one lockfile. The frontend uses React,
Vite, strict TypeScript, runtime API schemas, and behavior tests. The desktop shell
and Python replay pipeline have separate responsibilities and tests.

```powershell
pnpm check          # Type checks, lint, format checks, tests, production renderer build
pnpm format         # Apply Biome and Ruff formatting
pnpm build:desktop  # Build the Windows portable executable
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and verification,
[docs/architecture.md](docs/architecture.md) for ownership and runtime flow, and
[SECURITY.md](SECURITY.md) for security reports.

## Releases

GitHub checks each pull request and push to `main`. A version tag matching
`desktop/package.json` builds the Windows executable and checksum file, runs the
checks, and publishes a release. The build verifies the pinned embedded Python
runtime and bundles static assets so ordinary analysis views work offline.

The project source license has not been selected. Third-party asset and dependency
licenses remain separate; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
