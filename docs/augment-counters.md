# Recorded augment counters

The replay adapter reads reported tooltip variables. It does not estimate an
augment's contribution from champion damage, and it does not treat a missing
observation as zero. The frontend displays the numeric readings that exist and
keeps their recorded match times.

## Binding and lifetime rules

A value is accepted only when its owner, buff slot, verified spell identity, and
buff lifetime agree. Root and additional-counter spells retain separate variable
sets: `f1` on a root tooltip can mean a different statistic from `f1` on its counter
buff. An explicit Riot `AugmentData.AdditionalSpells` reference and a reviewed buff
tooltip are required before an additional binding is promoted.

Each lifetime has its own observations. The output uses the most recent verified
coherent instance for each binding. A later empty instance, including a postgame
re-add, cannot erase a real earlier reading. Such readings have
`observationScope: previous-instance`; they are not promoted to final totals.
A new recorded zero overrides an earlier nonzero. When timestamps tie, replay
processing order determines which observation is newer. Values from another
augment that reuses the same slot are never carried across.

Metrics include `sourceSpellHash` so metadata audits can identify the exact binding.
Semantic duplicates exposed by both a root and a child tooltip use the most recent
actual reading. Their ordering also respects replay order when times tie.

## Catalog audit

The reviewed 16.23 catalog has 300 input definitions with 30 identical overlaps,
covering 270 unique augments. The compiled metadata declares 150 root numeric
variables and 15 variables on seven additional counter buffs, across 108 augments.
The other augments do not necessarily have a numeric counter to report.

The additional bindings cover Shrink Engine, Titan's Pulse, Bursting Teeth, Tank
Engine, Phenomenal Evil, Soul Eater, and Slap Around. Root and child meanings are
reviewed separately; bonus health is not classified as healing.

Four localization templates remain unresolved: Specialized Recursion,
Pressure Cooker, Bang! Bang!, and Specialized Empowerment. Their internal selector
variables are not assumed to be displayed numeric statistics. The audit reports
them explicitly rather than fabricating counter labels or values.

Metadata coverage does not establish that a particular replay observed every
counter. A bounded archive audit observed six of the seven additional bindings;
Titan's Pulse has a verified declaration but no observed reading in that sample.
Wire decoding has also been exercised against retained replays from each of the
five supported hotfix builds. No other replay builds are enabled by this audit.

## Rerun the audit

Use exported Riot BIN JSON and the installed English RST table. No credentials or
network access are required. `requirements-dev.txt` supplies the RST hashing tool.

```powershell
python desktop/tools/audit_augment_trackers.py `
  --definitions "<exported-cherry-bin.json>" `
  --definitions "<exported-kiwi-bin.json>" `
  --strings "<english-strings.rst>" `
  --output work/augment-counter-audit.json
```

To sample retained replay archives without modifying the library:

```powershell
python desktop/tools/audit_augment_trackers.py `
  --definitions "<exported-cherry-bin.json>" `
  --definitions "<exported-kiwi-bin.json>" `
  --strings "<english-strings.rst>" `
  --library "<library folder>" `
  --max-replays 12 `
  --output work/augment-counter-audit.json
```

The report compares every visible `fN` declaration with compiled metadata, checks
additional spell references and root aliases, reports unowned counter buffs and
unresolved templates, and records provenance hashes. It reads local archives only;
it does not download games, publish matches, or change the running application.
Keep reports from personal replay libraries under ignored `work/` paths.

The compiler's reviewed inline labels and additional bindings live in
`desktop/tools/augment_counter_bindings.json`. Updates must match the actual Riot
script and tooltip declarations and include a regression test. Run the focused
checks with:

```powershell
python -m unittest test_augment_audit test_augment_tracker_metadata test_replay_augment_trackers test_augment_trackers -q
```
