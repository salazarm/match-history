# Working in Match History

Read `CONTRIBUTING.md` and `docs/architecture.md` before changing ownership boundaries.

For renderer changes, apply the [Match History design skill](.agents/skills/match-history-design/SKILL.md) and inspect the result in the built app.

## Application boundaries

- Keep the React Compiler enabled and the build coverage gate passing with zero skipped UI components. Do not bypass it with opt-out directives.
- React in `frontend/` owns the shared browser and Electron interface. Do not introduce legacy DOM renderers or a second desktop UI.
- Validate external payloads in the API/domain boundary and derive TypeScript types from schemas. Keep components typed and use exhaustive variants.
- TanStack Query owns server data. Zustand owns local view preferences through narrow selectors; avoid duplicating server data or subscribing whole screens to progress.
- Use server-pushed completion events. Progress changes should update the bounded progress widget, not reload the document.
- Keep replay decoding in match_history/replay and generated packet readers in match_history/replay/packets. Keep runtime paths and portable packaging in sync when moving modules.
- Publish normalized match data only through `library.publish_match()` and preserve atomic cache replacement.

## Data and assets

- Preserve archived replays, source checksums, and normalized caches. Keep automatic imports incremental; do not start historical backfills without an explicit request.
- Never commit personal match data, replay archives, logs, client credentials, or private research outputs.
- Missing observations are not zero. Decoder bindings must prove participant, identity, slot, lifetime, and supported build; keep actual observation timestamps.
- Bundle required static assets and validate their release references. Optional skin artwork may use the application's persistent cache.
- Treat `packet*.py` and vendored assets as generated inputs; change their generator or documented metadata rather than applying broad style edits.

## Verification and delivery

- Use the root pnpm workspace and lockfile. Biome and Ruff are the configured linters and formatters.
- Run `pnpm check` before delivery. Add focused tests for observable changed behavior and known failure modes.
- Drive affected flows in the built app; static checks do not establish visual parity. Preserve keyboard access, reduced motion, navigation state, and scroll position.
- Build releases with `pnpm build:desktop`; keep the runtime allowlist and manifest checks intact. Source exports must exclude personal data and generated dependencies.
- Coordinate file ownership before parallel edits and do not overwrite another worker's changes.

## League patch compatibility

- For every exact build, run the replay-layout skill's stats check against a previously verified build before calling a patch compatible. Damage graphs alone do not establish that the stat dialogs work.
- Require evidence for each reader independently. Keep the prior build as a control and inspect the built Stats and Passed and rerolled tabs, item counters and timestamped scoreboard. Treat missing evidence as a reason to investigate and retry before release.
