# Contributing

Match History uses React and TypeScript for its shared browser/Electron interface,
Electron for the desktop shell, and Python 3.14 for replay decoding and local data.
The [architecture guide](docs/architecture.md) describes their boundaries.

## Set up

Install Node 24, pnpm 11.25.0, and Python 3.14. From the repository root:

```powershell
pnpm install --frozen-lockfile
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

On macOS or Linux, activate the virtual environment with `source .venv/bin/activate`.
Python development dependencies are not needed by people running the Windows executable.

## Work on the app

```powershell
pnpm dev
pnpm dev:desktop
```

Use the browser renderer for interface work. Electron consumes the same production
renderer; do not create a second desktop implementation. Keep the development
backend on loopback and avoid writing development tests into a personal replay library.

## Verify a change

```powershell
pnpm check
```

This runs TypeScript checking, Biome and Ruff checks, formatting checks, frontend
and desktop tests, Python behavior tests, and the production frontend build. Each
step can also be run separately:

```powershell
pnpm typecheck
pnpm lint
pnpm format:check
pnpm test
pnpm build
```

Run `pnpm format` to apply formatting and `pnpm lint:fix` for safe lint fixes.
Use the repository configuration rather than introducing a second formatter.
Generated packet adapters and bundled third-party assets are excluded explicitly;
handwritten application code must pass the checks.

Add tests for observable behavior or a bug's failure mode. Exercise changed UI
flows in the real renderer as well as in tests. Preserve keyboard access, reduced
motion, scroll position, and match-history filters when updating the interface.

## Rendering performance

The pinned React Compiler runs for application components and hooks in development,
tests, and release builds. `pnpm build` emits `renderer/react-compiler-report.json`
with successful functions and memoization slots. The build fails on compiler skips,
errors, or an unvisited UI module. Keep that coverage gate enabled; do not silence
failures with an opt-out directive. The class error boundary uses `PureComponent`.

Keep Zustand subscriptions narrow and server data in TanStack Query. Compiler
memoization does not eliminate work when inputs actually change: index large event
collections before hover/scrub handlers, and reuse those indexes by data revision.
Existing behavior tests cover progress isolation, scroll preservation, and indexed
hit-test equivalence. Preserve those checks when changing interactions.

## Replay and cache changes

- Publish normalized match documents through `library.publish_match()`.
- Preserve archived replay files and their source checksums.
- Keep automatic import incremental; historical imports require an explicit request.
- Gate native packet decoders on builds that have actually been verified.
- Keep missing observations distinct from recorded zeroes.
- Never commit replay files, personal match caches, client credentials, or logs.

## Build a Windows executable

```powershell
pnpm build:desktop
```

This builds the renderer, prepares the clean backend payload, and produces the
portable executable under `desktop/dist`. The embedded Python runtime is downloaded
from Python's official distribution and checked against a pinned SHA-256 digest.

A `v` tag matching `desktop/package.json` triggers the Windows release workflow.
Checks run before release assets are published. Manual workflow runs produce a
build artifact without creating a public release.
