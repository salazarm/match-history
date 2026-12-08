# Architecture

## The running application

Match History has one interface shared by the browser and Windows desktop app.
React owns the application shell, history, match views, and their updates. Vite
builds that interface into local static files. Electron supplies the native window
and serves the same renderer through the `match-history://` application protocol.
It starts a Python backend when needed and never owns a service it merely attaches to.

Python owns League client access, replay acquisition, build-specific decoding,
normalized caches, and derived analysis. The Python package is match_history.
The source checkout and installed runtime use the same package layout. Assets and
the local library resolve from the application root.

The shared data boundary is the normalized match cache and the renderer's API.
The frontend validates external payloads into schema-derived TypeScript models.
Components consume those models rather than arbitrary dictionaries or Python's
preformatted presentation tree.

## Ownership and updates

- The query cache owns remote match/index data. Components subscribe to the data
  they display; local presentation state is not duplicated into another store.
- The router owns navigation. A small Zustand store owns local view preferences,
  filters, player selection, and time windows. Components use narrow selectors so
  unrelated state changes do not rerender them. Server data stays in the query cache.
  History keeps its list position. Within an open match, tab state and scroll survive
  tab switches and pushed updates. Leaving a detail route clears its view session;
  reopening that match starts at Overview and the top without recreating the app shell.
- Analysis notifications arrive over the existing server-pushed stream. A progress
  update changes the progress indicator. A new result revision invalidates the
  affected data, rather than reloading the page or rebuilding unrelated screens.
- React owns view lifetimes, event cleanup, and DOM updates. Feature components
  retain their own bounded interaction state.
- `library.publish_match()` is the only normalized match-document publication
  boundary. It computes derived analysis and replaces the cache atomically before
  notifying readers. Repeated unchanged publications do not write or notify.

## Repository boundaries

| Location                   | Responsibility                                                                              |
| -------------------------- | ------------------------------------------------------------------------------------------- |
| `frontend/`                | React renderer, validated API models, interaction state, UI tests, Vite build               |
| `desktop/`                 | Electron lifecycle, local resource protocol, backend process ownership, portable packaging  |
| match_history/analysis/    | Match statistics, damage attribution, and API match projections                             |
| match_history/league/      | League client, match details, replay acquisition and playback                               |
| match_history/replay/      | Replay readers and build-specific decoders, with generated readers and metadata in packets/ |
| match_history/storage/     | Library, atomic cache publication, import requests, and diagnostics                         |
| match_history/maintenance/ | Explicit import and backfill commands                                                       |
| match_history/server.py    | Loopback HTTP entry point                                                                   |
| `assets/`                  | Pinned catalogs, decoder metadata, fonts, icons, and artwork needed offline                 |
| tests/                     | Python tests and anonymized protocol fixtures                                               |
| `.github/workflows/`       | Pull-request checks and reproducible Windows release builds                                 |

The pnpm workspace and root lockfile own JavaScript dependency resolution. Python
runtime dependencies remain standard-library based; Ruff and the Riot metadata
hashing helper are development tools.
The application does not import test, formatter, or build tools at runtime.

## Design decision

Two migration shapes were considered: a React shell hosting the existing imperative
DOM renderers, and a declarative React renderer with domain-specific components.
The shell/adapter approach has a smaller initial diff, but retains competing DOM
writers, WeakMap interaction state, and asymmetric mount/dispose paths. That would
preserve the causes of stale widgets and whole-page redraws.

The declarative renderer is the target. It keeps tested Python decoding and cache
behavior while replacing the presentation layer. No parallel legacy component
engine should remain an alternative for new UI work. Charts may use SVG or canvas,
but React owns their data and lifecycle.

## Verification and maintenance

`pnpm check` is the contributor and CI entry point: type checking, linting,
formatting, behavior tests, and a production renderer build. Biome checks and formats
JavaScript, TypeScript, JSX, CSS, and configuration. Ruff checks and formats handwritten
Python. Generated protocol transcriptions and vendored assets have explicit exclusions.

Python behavior tests protect decoder and cache semantics. Frontend tests protect
observable interactions and subscriptions; Electron tests protect service ownership
and resource routing. Before shipping a UI change, also drive the built app through
its affected flow. A passing compiler cannot prove visual or interaction parity.

The release payload is an explicit allowlist and is verified before packaging.
Personal histories, raw replay archives, state, logs, and credentials remain under
the user's library and are never release inputs.

For the 0.5.0 migration, the complete automated gate passed with 161 Python,
45 frontend, and five desktop tests. The former imperative renderer files were
removed. The [migration record](react-migration.md) separates those completed
checks from final packaged-application verification. The Windows workflow starts
from a clean checkout, installs the pinned workspace lock and Python development
requirements, runs the same checks, and builds the allowlisted portable payload.
The embedded Python download is verified against a pinned SHA-256 checksum.
