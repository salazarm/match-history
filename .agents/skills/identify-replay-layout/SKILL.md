---

name: identify-replay-layout
description: Identify and validate changed League of Legends ROFL packet layouts in Match History when a new replay build lacks detailed analysis.
---

Group saved ROFL files by their exact header build. Include one known-good control and hold out independent matches for each proposed build profile. Run the read-only inventory from the Match History checkout:

```sh
python .agents/skills/identify-replay-layout/scripts/inventory.py --repo . --baseline-opcode 530 old.rofl new-a.rofl new-b.rofl
```

Use a nonoverlapping set of matches for verification. Files copied between League and the app library are one observation.

The inventory confirms that the container can be traversed, groups initial entity sets shared by several opcodes, and ranks possible opcodes against the baseline payload length distribution. A matching shape or count is a lead. Establish source, target, amount, and time independently before assigning meaning. Compare same-match champion damage against the footer totals and opponent relationships. Reject layouts with incomplete reads, invalid amounts, or inconsistent attribution on any held-out match.

An opcode change and a payload change are separate questions. If a generator finds no registrations, check whether the binary has analyzable code before changing registration signatures. Use saved replays or a matching verified decoder artifact to validate the wire format. Keep proposed opcodes out of production build allowlists until the current decoder can validate their events. Casts and augment counters require independent checks.

Use `scripts/verify_entity_varint.py --help` to compare a proposed target varint with the replay's outer entity ID. Pass both a candidate opcode and a separate opcode as a control. It also tests changing one bit of the entity ID. A strong match verifies encoding and association. Resolve ambiguous offsets using packet structure before identifying adjacent fields.

When an independently located entity field anchors the payload, compare the number of distinct words and the alphabet at each position of candidate fields. For fixed-width floats, a transformed exponent byte can have fewer distinct values than mantissa bytes. A repeated word that appears only when a champion or item is present may identify an effect. Use these observations to prioritize probes and verify values separately.

For replication packets with an entity inside the body, compare matches whose verified rosters use different entity ranges. Encoded byte sets should change with those ranges. A shared entity across otherwise distinct rosters gives an anchor for the byte mapping. Check unaffected positions and unrelated opcodes as controls.

When the replication body has an independently identified start, calculate its expected byte count from the packet boundary and any optional trailer. Encode that count as unsigned varint digits and pair each digit with its wire byte. Check for conflicting mappings and require a complete bijection before decoding arbitrary bodies. Verify the length and group boundaries on held-out matches without using the original entity anchor.

For the 26.24 replication framing, run `scripts/verify_replication.py --help`. Report ambiguous and unmatched packets. Use decoded health changes to test candidate damage amounts during isolated hits, accounting for shields, regeneration, concurrent damage, and floating-point precision. Health agreement alone cannot establish who dealt the damage.

For the two verified 26.24 builds, the verifier has a built-in profile:

```sh
python .agents/skills/identify-replay-layout/scripts/verify_replication.py --repo . new-a.rofl new-b.rofl
```

After recovering an amount transform, test frozen byte mappings on unseen matches and report the error distribution against isolated health changes. The 26.24 control and held-out comparison can be run with:

```sh
python .agents/skills/identify-replay-layout/scripts/verify_damage_amount.py --repo . new-a.rofl new-b.rofl
```

This compares the final four bytes in candidate packet shapes. A packet can have an effect and omit the amount, so confirm the amount selector before aggregating. Some selectors can encode small constant damage without a float. Include a control that reads four bytes one byte earlier. Confirm source attribution against independent team and scoreboard evidence.

Verify source attribution separately from the amount check. For 26.24, the following probe checks the verified champion source layouts against both roster opcodes, opposing teams, and independent footer totals:

```sh
python .agents/skills/identify-replay-layout/scripts/verify_damage_sources.py --repo . new-a.rofl new-b.rofl
```

Inspect per-player deltas. A discrepancy concentrated on a player can expose an alternate layout. Avoid scanning for a source anywhere in the packet, since that can assign unrelated bytes to champions.

If a candidate cast opcode survives the inventory, compare repeated words on the same champion across separate matches and use other champions as a control:

```sh
python .agents/skills/identify-replay-layout/scripts/find_cast_words.py --repo . --opcode 901 --roster-opcode 967 --champion Mel match-a.rofl match-b.rofl control.rofl
```

The probe reports overlap and offsets from the packet end. A champion-specific word can encode an ability, a model, or another repeated field. Before labeling it, check the candidate against an independent release, impact, or cooldown event. Compare against another actor and shifted timestamps to detect correlations caused by sustained combat.

When matching a cast word to repeated damage, group the decoded damage by source, target, and effect word. Compare the order and timing of the series with labeled legacy replays. Count hits with zero, one, and multiple candidate casts. Run the same join after shifting cast timestamps in both directions. A unique link supports a confirmed hit. A cast with no linked damage needs separate miss evidence.

Use replay footer fields such as `SPELL1_CAST` as an independent total when available. Compare distinct cast timestamps by participant and slot with that total before publishing cast rows. For the verified Mel Q marker, the footer counts were 86 and 173 across the two exact builds.

Pass `--slot 1` through `--slot 4` to require an exact per-replay footer count and zero matches on other champions. The scan counts distinct timestamps for each word so duplicate packets cannot satisfy the footer by accident. Confirm the resulting marker on separate matches before assigning its slot.

A known family of numbered effects can provide plain varint digits to pair with wire bytes. Fit a byte transform on those pairs, then test it on unrelated champions and on shifted field offsets. Require the decoded varint and remaining packet fields to fit the packet boundary. The damage-source verifier also reports which events resolve to known effect names.

For nearby known casts, compare the spell hashes as unsigned varints. If matching words share the expected digits, collect consistent byte pairs across unrelated abilities. A partial mapping can predict words for unseen abilities whose digits are all known. Validate each predicted slot against the replay footer. A matching root hash can still include extra activations or omit alternate forms, so keep the per-slot count gate.

Run `scripts/extend_cast_map.py --repo . replay-a.rofl replay-b.rofl` to extend the current byte map. It reports each inferred pair with its contributing matches. Use `--plain-seed` and `--wire-seed` to reproduce a result from an earlier mapping. Choose separate saved replays for the app validation.

Before distributing a new layout, run the bundled backend against a copied replay and verify the renderer can open its analysis. For casts, select a confirmed result, open the inspector, and follow its linked Hits. Check that an existing live library is outside the smoke-test runtime.

To locate elimination packets, rank candidate opcodes against the recorded death count for each victim. Look for a second packet at the same tick with the same victim and independently verify the killer using the roster, opposing teams, and per-player kill totals. Check unmatched notifications for a distinct suffix before counting them as deaths. Leave the killer unset when a death has no champion attribution and the verified kill totals already reconcile.

To find assist records, align known assists and uncredited teammates by replay tick. Rank packets by their ability to separate those groups, including a shifted-time control. Test kills sharing a tick. A participant update alone can cover more than one death, so use a separate victim association for that case. Reconcile every player's assist total before publishing names.

When the stat packet framing is known, verify observed values against independent snapshots per field. A verified packet can still contain a field whose meaning changed. Mark ambiguous packets as a break in the observation series and require both bonus-defense fields before publishing a pair.

For a candidate map coordinate, use `scripts/verify_position_field.py --help` with normalized match documents that contain independently recorded positions. Keep whole matches held out. Compare the candidate byte with a simple baseline before fitting a multi-byte transform. Above-baseline agreement alone does not establish that a field is a coordinate.

Use `scripts/verify_cast_links.py --repo . --matches MATCH_CACHE REPLAY...` after adding a hit window. It reports actual links and two-second shifted controls using the same effect names and time bounds as the app. For multi-stage abilities, check each narrow impact window separately and accept only one eligible cast per damage event.

For projectile outcomes, run `scripts/verify_projectile_lifecycle.py --help` to compare a candidate launch opcode with collision, completion, and destruction records. Confirm links on the same projectile entity against adjacent and shifted entity controls. To verify a miss, require a spell-specific launch, its full-flight completion timing, and no collision, destruction, or contradictory hit evidence.

A collision without champion damage can still be a confirmed non-champion hit. Require the spell's damage event, a verified caster, the same collision tick, and an entity outside the verified champion roster. Exclude ambiguous cases when more than one cast or target fits.

Check whether an ability can deal area damage at normal projectile completion. In that case a completion is evidence of the endpoint. Link any named damage at that time before considering an outcome for a cast without damage.

## Check stats on every patch

Run this from the workspace root with the last verified full build as the baseline. Replace the build numbers for each patch and include each hotfix separately.

```powershell
python -m match_history.maintenance.verify_patch_stats --library "$env:APPDATA/Match History/library" --baseline 16.23.841.8428 --build 16.24.845.1217 --build 16.24.846.9498
```

The command recomputes trackers from archived replays in memory and checks the match API projection. It does not republish the user's history. The default sample is the latest 12 analyzed Mayhem games per build. Increase `--limit` to cover rare effects. Fewer than three matches or missing evidence for a required domain blocks verification. The coverage floor is 65% of eligible selections and at most 15 percentage points below the control. These thresholds flag regressions for investigation. They do not prove correctness.

Check the report alongside fresh replay imports. Confirm damage and elimination counts, visible cast rows, owner and timestamp of augment acquisitions, stat counters, damage attribution, item counters after swaps, and derived bonuses. A calculation probe checks build support even when no real game has both a relevant augment and snapshots. Report that limitation separately. Verify the same values in the built app, including a player's Stats and Passed and rerolled tabs and a range ending before and after a pick.

For 16.24 the sources are rosters 83 and 967, buff add 311, removal 1127, tooltip batch 292, quest snapshots 26, purchases 1288, removal 225 and inventory swap 252. Validate short quest progress against independent takedowns or item progress and check the separate one-based footer owner. Bind only verified self effects to the current owner and slot. Check secondary buffs as well as the root. Corroborate values on held-out replays against independent damage events and item purchases, including wrong-owner, shifted-time and slot-reuse controls. Unknown packets and missing variables cannot establish zero. Never carry a reader forward solely because the damage packet still works.
