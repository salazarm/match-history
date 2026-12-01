# Match history feature audit and UX decisions

Reviewed November 29, 2026. This records implemented coverage and outstanding gaps; it is not a claim of complete current-client or pixel parity.

## Research and organization

Riot’s [post-game walkthrough](https://www.leagueoflegends.com/en-us/news/game-updates/challenges-walkthrough/) separates the scoreboard from account progression. It describes comparative damage, damage taken, healing/shielding and crowd-control columns, plus gold/CS. Its publication is from 2022, so it is evidence of the design pattern, not a complete inventory of today's client. Screenshot searches included client history and advanced details; older screenshots were treated as references rather than proof of current behavior.

[NN/g progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/) supports showing the frequent task first and revealing specialized detail on demand. [Comparison-table guidance](https://www.nngroup.com/articles/comparison-tables/) supports aligned values and consistent attributes when comparing participants. Applied here: History locates a game; Overview compares participants; selecting a player reveals their loadout and observed build events; Stats compares metrics; Graphs examines change over time. Spike Analyzer and Kill Map retain direct navigation. Runes and builds do not each add a tab.

Two candidates were compared: Overview plus nested Analysis, and flat task navigation with contextual player details. The flat navigation was selected to preserve direct access to existing tools and keyboard tab behavior. The shared overview route and summary-only access were adopted from the nested candidate. Criteria: common-task clicks, summary-only usefulness, comparison clarity, preservation of existing analysis, and truthful data coverage. Both proposed contextual loadouts. No independent cross-family judge was available; selection was made by the primary agent after reading both designs. Candidate sketches remain in the workspace research directory, outside the distributable source.

## Coverage

| League review feature | Rift Review behavior | Limits |
| --- | --- | --- |
| Results, dates, duration, patch and mode | Compact history rows, perspective-based outcome, search, pagination and optional outcome/mode filters | Unknown modes retain queue ID; self identity must be known for perspective |
| Recent-history refresh | Incremental client sync, visible checked/added/refreshed/pending feedback | First launch establishes baseline; no automatic historical backfill |
| Ten-player scoreboard | Overview grouped by team, champion/name, KDA, KS and common-scale metric bars | Summaries open even without analysis |
| Damage/taken/healing/shielding/CC | Overview comparison selector; detailed Stats table and player bars | Missing observations show a dash; taken is total damage taken, labeled accordingly |
| Gold and CS | Overview selector, Stats totals/rates, recorded snapshot timelines in Graphs | CS requires both lane and neutral counts; snapshots are not interpolated |
| Final items and summoner spells | Bundled icons/names and hover descriptions; player inventory preserves seven slots | Empty and unknown slots differ; pinned catalog is labeled, not presented as historical item balance |
| Runes and stat shards | Contextual player details show recorded selections, shards and raw effect counters | Counter meanings vary per rune; unverified variables are not renamed as damage/healing; some modes provide no selections |
| Roles | Shown when meaningful recorded position exists | No inferred role for ARAM or unknown positions |
| Team objectives | Reported kills, turrets, inhibitors and map-relevant neutral objectives | No zero-filled missing categories; no guessed historical objective times |
| Bans | Normalized and retained for future presentation | Not yet shown in the UI |
| Advanced statistics | 95 metric definitions in grouped matrix and bar comparison; time slider and elimination rail | Final-only counters stay unavailable before Final; absent evidence remains unknown |
| League-style final graphs | Stats → Compare players uses the same metric registry as the matrix | Available metrics depend on evidence; no duplicate calculations |
| Damage, gold and CS over time | Graphs with distinct participant colors, team toggles, zoom and hover | Gold/CS require recorded observations for every displayed participant |
| Kill locations | Existing Howling Abyss Kill Map with live scrub | Summoner's Rift calibration/asset and other maps remain unsupported |
| Purchase/skill order | Player details list recorded purchase, sell, destroy, undo and skill-level events | A source event stream is not an inferred historical inventory |
| Replay download | Explicit per-game Download & analyze, existing quota/backoff | Import readiness and playback readiness are different |
| Watch replay / highlights | Use League's replay viewer | No verified launch integration in this release; no highlight manager |
| Honor, mastery, LP and challenges | Account progression remains in League | No authoritative archived progression source integrated |
| Profile, social and report actions | Remain in League | No messages, moderation reports or account changes are sent |
| Mode-specific augments / Arena subteams | Not complete | The two-team presentation is not full Arena parity |

Riot's [replay FAQ](https://support.riotgames.com/en-us/league-of-legends/gameplay/replays-faq-pro-tips) documents the last-20-game replay access, hourly acquisition limit and patch-cycle playback expiration. Acquisition retains existing quota handling. Live read-only LCU inspection confirmed a watch endpoint and metadata state, but launch-context semantics were not established, so this release does not expose an untested Watch button.

## Data and module boundaries

`match_details.py` owns sanitized `league-match-details/v1` normalization and evidence-preserving merges for client, backend and verified replay-footer observations. Optional details extend the standardized match document. Existing archived documents are not silently enriched or reread. Explicit per-match recorded-data loading caches a supplemental `league-advanced-stats/v1` document. `library.publish_match()` remains the match publication boundary.

`render.py` embeds cached observations; the server generates only a requested missing/stale detail page from local data. `match_controller.js` owns the current view and preserves the header and each panel's scroll. `match_overview.js` owns scoreboard/player drilldown; `stats_explorer.js` owns metric calculations and comparison presentation. Shared history/navigation composition stays in `ui/shared-ui.json`. Electron uses these same files.

The complete pinned Data Dragon item, spell and rune icon catalog is bundled, as documented by [Riot's static-data guide](https://developer.riotgames.com/docs/lol#data-dragon). Unknown IDs have readable fallbacks. Data observations remain distinct from current-patch descriptions. The existing champion catalog, fonts, icons and map asset remain local.

## Verification

Synthetic adapter tests cover absent/empty slots, rune shapes, identity remapping, event filtering, and lazy local-summary routing. Production controller checks cover shared bindings and actions. Browser review at 1280×720 covered the full scoreboard, player drawer, final stat comparisons, gold timeline and history filters. Installed-build verification is recorded in the delivery response. Full League parity remains gated by the explicit limitations above, especially playback, account progression, other maps and mode-specific layouts.
