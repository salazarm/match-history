# Match History

Browse your League of Legends match history while you're in queue or loading into your next game.
Match History runs in its own Windows window, so you can open saved matches, review fights,
and see what your items and augments contributed while the League client is busy.

**[Download Match History for Windows x64](https://github.com/salazarm/match-history/releases/latest)**

![Match History index showing searchable saved games, both teams' scoreboards, and match details](docs/screenshots/match-history-index.webp)

## Compare Mayhem augments

Keep Match History open during ARAM Mayhem. As soon as it recognizes two aligned card names, the click-through overlay shows them in game order. An unread slot says **Reading card…** while the app retries. Only complete offers are saved. Once all three cards are recognized, gold marks the highest-ranked offer, followed by silver and bronze. Ties share a color. A teal star points out a synergy or relevant stat for supported builds. These hints do not change the rankings.

![Example Mayhem overlay with Heavy Hitter highlighted in gold and a Heartsteel synergy hint](docs/screenshots/mayhem-ranks.png)

The example above uses sample local ranks. **Pick rank** shows how popular each augment is in [ARAMMayhem.com’s limited sample](https://arammayhem.com/data/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). The app matches English names to the published ranks. The overlay shows the source patch. The teal ARAMMayhem.com row shows N/A for missing ranks and Offline when no public data is available. The app downloads the same public file for everyone without sending game details, checks for updates after 24 hours and can use a cached copy for up to 14 days when offline.

**Local** measures outcomes separately. Your ranks come from how often players won with each augment across up to 100 recent Mayhem games in your local library. All ten players count. Augments with fewer than 10 picks stay unranked. The letter compares each augment with the full ranked pool. S covers the top 10%, A the next 20%, B the next 30%, and C the rest. These are local trends across champions and patches.

After a game, open **Overview** and hover or focus your chosen augment. **Passed** lists the other cards in the final offer. **Rerolled** lists cards you swapped out. Move onto an alternative to read its description.

<img src="docs/screenshots/mayhem-choices.png" width="360" alt="Goliath tooltip showing Back To Basics and King Me passed, with Final Form and RISE rerolled">

The Windows app uses local OCR to read English card names from the foreground League window and the [Live Client Data API](https://developer.riotgames.com/docs/lol#game-client-api_live-client-data-api) for build context. It saves recognized offers in the library under `cache/offers` and discards screen images. Rapid rerolls, unreadable cards and exclusive fullscreen can affect capture. Only choices that match your recorded picks appear after the game. Earlier games cannot recover unseen cards. Turn off **Settings → Mayhem augment overlay** to stop both capture and the overlay immediately across all profiles. Saved choices stay available. The launch flag `--disable-augment-companion` keeps the overlay off for one session.

## Teach the local decoder

When the latest game leaves an open question, History offers up to two optional questions. Select **Review** to confirm a reward, identify a replacement, report a tooltip total or answer a question about a specific cast. Choose **I don't remember** to skip a question or **Dismiss** to hide that game's prompt.

Open **Settings > Decoder Lab** to edit or clear answers, revisit skipped questions, inspect support and conflicts by replay build, or switch off **Ask after games**. **Review last 30 games** reads recent local match files and available replays. It does not download missing replays. Keep the `decoder-lab` directory with your library to preserve your answers.

On supported 16.24 builds, the lab looks for pairs of effects on the same champion during the same replay tick. Suggestions require examples from other games on different champions. An inferred reward needs at least three other matches with no known conflict. The final scoreboard distinguishes inferred rewards from your confirmations. Neither changes verified damage totals. A missing observation in the compatibility report can mean a mechanic never triggered or the decoder lacks coverage.

## What you can see beyond the League client scoreboard

| Feature                 | What you can review                                                                                                                                     |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Item stats**          | See what an item contributed. Heartsteel can show stack health, Weapon of Destiny health, and total item health in the same tooltip.                    |
| **Augment stats**       | See recorded counters and replay-derived gains, including which item Weapon of Destiny upgraded and what stats it granted.                              |
| **Augment history**     | See augments in replay-recorded acquisition order, which ones Pandora's Box replaced, and which augments it granted.                                    |
| **Damage over time**    | Follow cumulative damage, damage by interval, or individual hits. Filter by team or champion and inspect eliminations alongside the graph.              |
| **Kill map**            | See where kills happened, filter the map to part of the match, and inspect individual events.                                                           |
| **Advanced statistics** | Compare team K/D/A, champion damage, healing, shielding, gold, and other match stats. Scrub the overview back to see the scoreboard at a recorded time. |
| **Local match history** | Browse saved matches offline. The app keeps a local replay archive and can reprocess it as analysis improves.                                           |
| **Open source**         | Inspect the source and build the app yourself. The project source is available under the [MIT License](LICENSE).                                        |

Detailed replay stats depend on the game build and what the replay recorded.

![Ultimate Awakening tooltip showing 10 activations, 131.6 seconds of basic ability haste uptime, and 2.8 seconds of basic cooldown cleared](docs/screenshots/ultimate-awakening.png)

Match History uses replay data to show augment stats beyond what the League client displays. In this match, Leona activated Ultimate Awakening 10 times for 131.6 seconds of basic ability haste uptime. Two verified ability resets cleared 2.8 seconds of basic cooldowns, with partial replay coverage.

![Pyke scoreboard showing augments in acquisition order and Dive Bomber marked as replaced by Pandora’s Box at 7:05](docs/screenshots/pandora-augment-history.webp)

Pyke’s augments are ordered by acquisition. Dive Bomber stays visible with its replacement time and its stats from before the swap.

![Pandora’s Box tooltip showing the three augments granted to Pyke: Dashing, Blade Waltz, and Goliath](docs/screenshots/pandora-augments-granted.webp)

![Match History scoreboard with a Heartsteel tooltip showing 2,400 health from Weapon of Destiny and 6,138 total item health](docs/screenshots/heartsteel.webp)

[Damage over time](docs/screenshots/damage-over-time.webp) · [Kill map](docs/screenshots/kill-map.webp) · [Advanced statistics](docs/screenshots/advanced-statistics.webp) · [Augment tooltip](docs/screenshots/weapon-of-destiny.webp)

![Champion damage over time with separate blue and red elimination timelines](docs/screenshots/damage-over-time.webp)

![Team-colored kill markers on the Howling Abyss map](docs/screenshots/kill-map.webp)

## Use the app

For Windows x64, download and run **Match-History-Setup** under **Assets**.
When a new version is available, Match History links to GitHub Releases.
Download and run the new installer to update. If the app is open, close it first.
The installer preserves your local match library.

The portable `Match-History-…-win-x64.exe` is also available. Download a newer copy to update the portable app.
Python and Node are included where needed; you do not need to install development tools.
Keep League of Legends running and signed in to sync games and download replays.

First launch records a sync baseline. Later refreshes import games completed since
the last successful sync. Use **Download & Analyze** to process a listed older game.
Download limits and unavailable replays are reported in the app.

Use the overview timeline to inspect all ten champions at a recorded point in the
match. The **Final stats** view compares observed champion attributes by team.
**Play replay** opens a verified saved replay through League; active games and
matchmaking prevent playback. Leaving a match resets its detail view, while live
analysis updates preserve the current view.

## Settings and profiles

Use **Settings** to choose library and League installation folders
and create separate profiles for multiple League accounts. Switch to the new profile, sign in
to the corresponding League account, and choose **Connect signed-in League account** in Settings.
Linked profiles pause imports if League is signed into a different account. Changing the active profile
or its folders restarts Match History.

## Your data

Games, derived caches, and raw replay archives are stored under
`%APPDATA%\Match History\library`. Existing saved games remain available offline. The app moves older profiles to this location on upgrade when the destination is available.
Replay archives retain verified source checksums and can be reprocessed for new
features without downloading the same game again.

The executable contains no developer match history, replay files, or credentials.
The loopback backend reads the running League client's authentication locally;
credentials are not persisted in the app's library or sent to the renderer.
Custom League installations are detected from Riot metadata, with `MATCH_HISTORY_LEAGUE_DIR`
available as an override.

With the app closed, backend maintenance commands can reprocess local files:

```powershell
python -m match_history.maintenance.backfill_local --root "<library folder>"
python -m match_history.maintenance.backfill_augment_trackers --root "<library folder>"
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

The project source is licensed under the [MIT License](LICENSE). See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for third-party assets and dependencies.
