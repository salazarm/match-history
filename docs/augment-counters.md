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
covering 270 unique augments. The compiled metadata declares 151 root numeric
variables and 15 variables on seven additional counter buffs, across 109 augments.
The other augments do not necessarily have a numeric counter to report.

The additional bindings cover Shrink Engine, Titan's Pulse, Bursting Teeth, Tank
Engine, Phenomenal Evil, Soul Eater, and Slap Around. Root and child meanings are
reviewed separately; bonus health is not classified as healing.

Three localization templates remain unresolved: Specialized Recursion,
Bang! Bang!, and Specialized Empowerment. Their internal selector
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

## Stage-selected tooltips

Pressure Cooker (2102) selects one of four localized tooltips with `f4`. Every
reviewed stage declares `f2` as burn damage dealt to champions; `f3` is a changing
quest goal, and `f4` is the tooltip selector. The compiler verifies all four exact
localized texts before accepting the invariant damage counter. It does not expose
the selector as a damage statistic or assume that a buff exists implies a value
was recorded. The verified root buff does not receive these variables in the retained encounters.
Its live counter instead comes from the separate quest-progress channel described below.

## Calculated stat bonuses

Eureka's Riot spell calculation explicitly converts Ability Power to Ability Haste
at a coefficient of 0.3. The metadata compiler verifies the named calculation,
uniform coefficient data, and its AP conversion description. `augment_stat_bonuses.py`
projects the maximum among recorded stat snapshots after the selected root buff
was first observed. It preserves the sample time, first observation, sample count,
and formula. The API exposes these under `augmentStatBonuses`, separate from
recorded tooltip counters. A sampled peak can be lower than the continuous peak.

Protein Shake's native calculation uses bonus armor and bonus magic resistance.
Total armor and resistance snapshots alone do not establish those bonuses. The
adapter does not substitute an assumed champion growth formula or show a guessed
conversion value.

Four reviewed conversion-stat counters retain their maximum recorded reading:
ADAPt's Ability Power gained, Purist Caster's conversion haste, Crit'N Cast's
haste gained, and Blunt Force's bonus Attack Damage. These metrics explicitly use
`aggregation: max-observed`, say "Peak Observed" in their labels, and preserve the
actual observation time. This policy is limited to those declared stat counters;
damage, healing, shielding, and unrelated counters retain their normal latest
coherent observation policy. Ambiguous lifetime observations are discarded from
both latest and peak state.

## Recorded quest progress

The source audit also follows explicit `AugmentData.QuestData` references into
`ModesQuestData` and localized milestone descriptions. Ten reviewed identities
have consistent `QuestProgress` labels. Pressure Cooker's label is "Burn Damage
Dealt". This is Riot's reported quest progress, not counterfactual extra damage
caused by that augment; the quest can count qualifying burn sources.

`replay_quests.py` reads native-verified snapshot packet 1175 and delta packet 304.
The pure parser was checked against the native deserializer on all five supported
16.23 builds. Synthetic public fixtures independently verify both packet classes.
The selected augment, exact quest ID, original roster owner, and observed root
acquisition must agree before a metric is attached. Quest readings identify their
source with `source: recorded-quest-progress` and `sourceQuestId`; they do not
pretend to be a buff's `fN` variable.

Pressure Cooker uses native modulo-uint32 addition of every stream delta. Identical
deltas in the same frame remain separate occurrences. Independent minute snapshots
validate that accumulation; they are never added into the stream. A one-millisecond
validation window handles the separately recorded keyframe clock's submillisecond
skew without moving observation times, changing delta counts, or interpolating
values. Seven retained replay totals agree with this native reconstruction.

The other reviewed quest labels currently expose only their latest actual absolute
snapshot. Missing, reset, malformed, flagged, or inconsistent stream evidence falls
back to a verified absolute observation. Stage and requirement values are not
inferred from the progress number. Quest failures are isolated from unrelated buff
counters, and the observation time remains the actual packet time.

The public audit reports missing quest declarations separately from root variables
and additional buffs. A clean `fN` inventory alone no longer implies complete
tracker coverage.

Protein Shake now uses native hero replication for its actual bonus defenses.
`replay_attributes.py` binds the hero-specific registry's bonus-armor and
bonus-magic-resistance properties and emits complete pairs after applying each
packet. It sorts observations chronologically, preserves real zeroes and negative
values, and invalidates carried state after a malformed packet until both fields
are observed again. The maximum conversion is calculated from each coherent pair,
not from independently maximized armor and resistance.

For the verified Howling Abyss/Kiwi rules, the reviewed Riot calculation is
`25 + 0.35 × (bonus armor + bonus magic resistance)`. The stored float coefficient
is retained without rounding. Cherry/Arena has a different override and is not
silently assigned the Kiwi calculation. The metric uses percent units and
`calculated-from-recorded-replay-attributes` provenance. Native attributes remain
separate from Riot timeline observations; unavailable native data does not validate
the timeline's unpopulated haste fields or erase other augment counters.
