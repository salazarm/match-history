# React migration

- [x] Ground: map the running UI, data publication, and packaging contracts.
- [x] Sketch: compare two structural designs and select a coherent target.
- [x] Agree: proceed under the requested refactor; preserve existing behavior.
- [x] Implement: typed React renderer, bounded state subscriptions, tooling, packaging.
- [x] Verify automated gates: type checks, lint, formatting, behavior tests, production renderer build.
- [x] Verify release artifact: drive the packaged Electron application against an existing library.
- [x] Scrap: remove superseded UI composition and migration scaffolding.

## Non-negotiable behavior

One browser/Electron renderer. Existing match URLs remain valid. Preserve local data and replay archives. Startup synchronization stays incremental. No polling for analysis completion. Keep all current analysis tabs and interactions, asset bundling, scroll/view state, and progress binding. Keep the Python decoder/cache publication boundary and loopback-only service.

## Candidate rubric

1. Existing feature coverage and visual parity.
2. React owns rendering and updates; no duplicate state ownership.
3. Explicit validated data contracts and limited public surfaces.
4. Practical testability and package/release reproducibility.
5. Small migration risk and no speculative backend rewrite.

## Version 0.5.0 verification evidence

The final migration gate passed `pnpm check`: 161 Python behavior tests, 45 frontend
behavior tests, five Electron/backend tests, strict TypeScript checking, Biome,
Ruff, formatting, and the production renderer build. These counts describe the
release preparation run; use the command again after changing code.

The legacy imperative view renderers and shared DOM composition engine were
removed. React owns all analysis tabs. Schema parsing was also checked against the
saved normalized match corpus. Decoder changes were checked against retained
replays from each of the five supported 16.23 hotfix builds. The augment counter
pass has its own [coverage and reproduction notes](augment-counters.md).

A source-export smoke test produced an archive containing only the public source,
fixtures, configuration, documentation, and bundled assets. Personal replay and
library data remain outside both source and executable payloads. Local data
reprocessing is an application maintenance operation, not a release-build input.

The packaged Windows executable was installed over an existing library and driven
through history and all six match tabs. The application header retained its DOM
identity during SPA navigation; no broken images, error alerts, or renderer
exceptions were observed. The Cruelty, Sap Magic, and Soul Eater tooltips displayed
verified saved counters. Upgrade checks confirmed the React payload was installed,
obsolete shared DOM code was removed, and archived replay files remained present.
Completion-race behavior is covered by HTTP and React regression tests.
