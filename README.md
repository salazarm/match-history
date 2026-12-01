# Match History

A Windows desktop app for reviewing League of Legends damage, eliminations, damage instances, and champion power spikes.

[Download the latest Windows app](https://github.com/salazarm/match-history/releases/latest)

## Run

Download `Match-History-0.4.22-win-x64.exe` and open it. Python and Node do not need to be installed. Keep League of Legends running and signed in when syncing or downloading replays.

First launch records a sync baseline without importing historical games. Later refreshes import games completed since the last successful sync. Existing saved games remain available offline. Use **Download & Analyze** on a listed game to explicitly request detailed analysis. Download limits and unavailable replays are reported in the app.

Damage-per-interval tooltips show damage by target when individual replay events are available. Attack/spell classification is partial and exact-build gated; unresolved effects remain unknown.

Augment tooltips show recorded replay counters when an exact-build decoder and a verified augment binding are available. Labels and target scope follow Riot’s tooltip definitions; each value shows its last recorded match time. Missing observations are not zero. Reconstructed associated-effect damage is labeled separately. The recorded-counter adapter supports the five verified 16.23 builds (`839.9929`, `840.5218`, `840.6595`, `841.3489`, and `841.8428`). Other patches remain unavailable for recorded counters.

Data is saved under `%APPDATA%\Rift Review\library`. The executable contains no personal match history, replays, authentication tokens, or account credentials. The app reads the running League client's existing credentials locally; it does not save them. A loopback service runs while the app is open.

Raw replay files are retained in that library's `replays` folder, with verified SHA-256 provenance and versioned derived caches. They survive app updates and can be reprocessed for new features. With the app closed, `python backfill_local.py --root "<library folder>"` updates loadouts from already-local replays without downloading games or decoding damage packets. Replays that are no longer on disk cannot be reconstructed from summary-only records.

With the app closed, `python backfill_augment_trackers.py --root "<library folder>"` reprocesses archived local replays for augment counters. It verifies source checksums, caches standardized results, and makes no historical game downloads. New replay imports analyze counters automatically.

Custom League installations are detected from Riot's installation metadata. `RIFT_LEAGUE_DIR` can override the installation directory. The replay folder is read from the League client.

## Build on Windows x64

Build prerequisites: Node 24, pnpm 11.25.0, and Python 3.14. These are build tools only.

```powershell
pnpm --dir desktop install --frozen-lockfile
python desktop/tools/prepare_bundle.py
pnpm --dir desktop run dist:win
```

The build script downloads the official Python 3.14.10 embedded runtime and verifies its pinned SHA-256 checksum. The resulting portable executable is in `desktop/dist`.

```powershell
python -m unittest discover -q
node --test desktop/backend.test.cjs desktop/runtime.test.cjs
```

## GitHub releases

The included workflow builds and uploads a Windows executable on manual dispatch. Pushing a version tag such as `v0.4.2` also creates a GitHub release with the executable and checksum file. No repository or release is created merely by building locally.

This initial build is unsigned. The project source license has not been selected; third-party licenses remain separate. See `THIRD_PARTY_NOTICES.md`.
