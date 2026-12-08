import unittest

from match_history.replay.replay_items import (
    FROZEN_HEART_AURA,
    HEARTSTEEL,
    KNIGHTS_VOW_DAMAGE,
    KNIGHTS_VOW_KNIGHT,
    KNIGHTS_VOW_LIEGE,
    LICH_BANE_SPELLBLADE,
    RAGEBLADE_BUFF,
    SERYLDA_SLOW,
    SQUALL_MARK,
    STORMSURGE_UPGRADE,
    SUNFIRE_AURA,
    collector_bonus_gold,
    estimated_periodic_item_damage,
    item_inventory_changes,
    linked_frozen_heart_hits,
    matched_blade_damage,
    matched_knights_vow_impact,
    matched_rageblade_wrath,
    matched_spellblade_damage,
    matched_sunfire_damage,
    matched_titanic_cleave,
    matched_unending_pulses,
    matched_wrath_circle_damage,
    model_frozen_heart_windup,
    observed_heartsteel_procs,
    observed_rageblade_windows,
    observed_serylda_slows,
    observed_squall_spreads,
    weapon_destiny_stats,
)


class CollectorGoldTests(unittest.TestCase):
    def test_uses_active_inventory_and_credits_the_killer(self):
        data = {
            "summary": {
                "mapId": 12,
                "participants": [{"id": 1, "team": 100}, {"id": 2, "team": 200}],
            },
            "progression": {
                "purchases": [{"participantId": 1, "itemId": 6676, "time": 2, "action": "buy"}],
            },
            "eliminations": {
                "validation": {"status": "passed"},
                "events": [{"killer": 1, "victim": 2, "time": time} for time in (5, 12, 20)],
            },
        }
        active = {1: [(2, True), (8, False), (17, True)]}
        self.assertEqual(
            collector_bonus_gold(data, active),
            [{"participantId": 1, "killTimes": [5, 20], "goldPerKill": 25}],
        )
        self.assertEqual(collector_bonus_gold(data)[0]["killTimes"], [5, 12, 20])


class HeartsteelDestinyTests(unittest.TestCase):
    def test_requires_first_item_evidence_and_75_health_upgrade_steps(self):
        purchase = {"participantId": 1, "itemId": HEARTSTEEL, "time": 30, "type": "ITEM_PURCHASED"}
        metric = {
            "label": "Upgrades",
            "variableIndex": 0,
            "history": [{"samples": [{"time": 60, "value": 1}, {"time": 90, "value": 2}]}],
        }
        document = {
            "summary": {"mapId": 12, "durationSeconds": 100, "details": {"events": [purchase]}},
            "analysis": {
                "augmentTrackers": {
                    "provenance": {
                        "augmentAcquisitions": [
                            {"participantId": 1, "augmentId": 3081, "firstObservedAt": 50}
                        ]
                    },
                    "players": [
                        {"participantId": 1, "augments": [{"augmentId": 3081, "metrics": [metric]}]}
                    ],
                }
            },
        }
        combat = {(1, "maxHealth"): [(0, 1500), (60, 1575), (90, 1650)]}
        result = weapon_destiny_stats(document, combat)
        self.assertEqual(result[0]["observations"][-1], {"time": 90, "upgrades": 2})
        self.assertEqual(result[0]["stats"][0]["perUpgrade"], 75)
        self.assertEqual(weapon_destiny_stats(document, {}), [])
        document["summary"]["details"]["events"].append({**purchase, "itemId": 3075, "time": 20})
        self.assertEqual(weapon_destiny_stats(document, combat), [])


class SeryldaSlowTests(unittest.TestCase):
    def test_counts_early_removal_only_with_a_verified_death(self):
        document = {
            "damage": {
                "validation": {"status": "passed"},
                "events": [
                    {"source": 1, "target": 2, "time": 10, "relation": "enemy", "amount": 9}
                ],
            },
            "eliminations": {
                "validation": {"status": "passed"},
                "events": [{"victim": 2, "time": 10.42}],
            },
        }
        buffs = [(10, True, 2, 1, SERYLDA_SLOW, 1), (10.4, False, 2, 1, SERYLDA_SLOW, 0)]
        inventory = {1: [(5, True)]}
        self.assertEqual(
            observed_serylda_slows(document, buffs, inventory),
            [{"participantId": 1, "target": 2, "start": 10, "end": 10.4}],
        )
        document["eliminations"]["events"][0]["time"] = 11
        self.assertEqual(observed_serylda_slows(document, buffs, inventory), [])


class PeriodicItemDamageTests(unittest.TestCase):
    def test_attributes_only_extra_damage_across_the_shadowflame_threshold(self):
        effect = 0x08399FDE
        buffs = [(10, True, 2, 1, effect, 1), (13, False, 2, 1, effect, 0)]
        ownership = {1: [(5, True)]}
        hits = [
            {
                "time": 10 + tick / 30,
                "source": 1,
                "target": 2,
                "effectHash": 0,
                "relation": "enemy",
                "amount": amount,
            }
            for tick, amount in ((16, 20), (32, 24), (48, 24))
        ]
        document = {"damage": {"validation": {"status": "passed"}, "events": hits}}
        combat = {
            (2, "currentHealth"): [(10.4, 450), (11, 370), (11.5, 320)],
            (2, "maxHealth"): [(9, 1000)],
            (2, "magicResistance"): [(9, 40)],
            (1, "flatMagicPen"): [(9, 15)],
            (1, "unscaledAbilityPower"): [(9, 350)],
        }
        _, bonus = estimated_periodic_item_damage(
            document, buffs, {2503: ownership}, ownership, combat
        )
        self.assertEqual(
            bonus, [{"eventIndex": 1, "bonusDamage": 4}, {"eventIndex": 2, "bonusDamage": 4}]
        )
        combat[2, "magicResistance"].append((11, 35))
        _, bonus = estimated_periodic_item_damage(
            document, buffs, {2503: ownership}, ownership, combat
        )
        self.assertEqual(bonus, [])

    def test_extends_only_the_uninterrupted_confirmed_burn(self):
        start = 10
        effect = 0x08399FDE
        buffs = [(start, True, 2, 1, effect, 1), (13, False, 2, 1, effect, 0)]
        inventory = {2503: {1: [(5, True)]}}
        hits = [
            {
                "time": start + tick / 30,
                "source": 1,
                "target": 2,
                "effectHash": 0,
                "relation": "enemy",
                "amount": 9,
            }
            for tick in (16, 32, 48, 64, 80)
        ]
        document = {"damage": {"validation": {"status": "passed"}, "events": hits}}
        self.assertEqual(
            set(estimated_periodic_item_damage(document, buffs, inventory)[0]), set(range(5))
        )
        hits[3]["amount"] = 10
        self.assertEqual(
            set(estimated_periodic_item_damage(document, buffs, inventory)[0]), {0, 1, 2}
        )


class RagebladeUptimeTests(unittest.TestCase):
    def test_models_full_stacks_only_with_four_increases_and_matching_expiry(self):
        events = [
            (4, True, 1, 1, RAGEBLADE_BUFF, 1),
            (10, False, 1, 1, RAGEBLADE_BUFF, 0),
        ]
        inventory = {1: [(2, True)]}
        readings = [(3, 1), (4, 1.08), (5, 1.16), (6, 1.24), (7, 1.32), (10, 1)]
        self.assertEqual(
            observed_rageblade_windows(events, inventory, 15, {(1, "attackSpeed"): readings}),
            [{"participantId": 1, "start": 4, "end": 10, "fullStackStart": 7}],
        )
        interrupted = [*readings[:-1], (8, 1.41), readings[-1]]
        self.assertEqual(
            observed_rageblade_windows(events, inventory, 15, {(1, "attackSpeed"): interrupted}),
            [{"participantId": 1, "start": 4, "end": 10}],
        )

    def test_merges_owned_overlaps_and_rejects_incomplete_or_replaced_slots(self):
        buff = RAGEBLADE_BUFF
        events = [
            (4, True, 1, 1, buff, 1),
            (6, True, 1, 2, buff, 1),
            (7, True, 1, 1, buff, 1),
            (8, False, 1, 1, buff, 0),
            (9, False, 1, 2, buff, 0),
            (10, True, 1, 3, buff, 1),
            (11, True, 1, 3, 999, 1),
            (12, False, 1, 3, buff, 0),
            (13, True, 1, 4, buff, 1),
            (21, False, 1, 4, buff, 0),
            (22, True, 1, 5, buff, 1),
        ]
        inventory = {1: [(2, True), (15, False), (20, True)]}
        self.assertEqual(
            observed_rageblade_windows(events, inventory, 25),
            [{"participantId": 1, "start": 4, "end": 9}],
        )


class RagebladeWrathTests(unittest.TestCase):
    def test_matches_one_isolated_wrath_amount_during_uncontested_ownership(self):
        frame = {"source": 1, "target": 2, "time": 9, "relation": "enemy"}
        auto = dict(frame, amount=80, effectName="VayneBasicAttack")
        wrath = dict(frame, amount=25, effectHash=1782721020)
        events = [auto, wrath]
        document = {"damage": {"validation": {"status": "passed"}, "events": events}}
        combat = {
            (owner, field): [(7, value), (10, value)]
            for owner, field, value in (
                (1, "flatMagicPen", 0),
                (1, "magicResistanceRemaining", 1),
                (2, "magicResistance", 20),
            )
        }
        inventory = {1: [(5, True)]}
        self.assertEqual(
            matched_rageblade_wrath(document, inventory, {}, combat),
            {1: (3124, "Rageblade Wrath (estimated)", 1)},
        )
        self.assertEqual(
            matched_rageblade_wrath(document, inventory, {3115: inventory}, combat), {}
        )
        self.assertEqual(matched_rageblade_wrath(document, {1: [(9, True)]}, {}, combat), {})
        events.append(dict(wrath))
        self.assertEqual(matched_rageblade_wrath(document, inventory, {}, combat), {})


class LichBaneDamageTests(unittest.TestCase):
    def test_requires_spellblade_consumption_and_a_unique_matching_record(self):
        frame = {"source": 1, "target": 2, "time": 9, "relation": "enemy"}
        hit = dict(frame, amount=100, effectHash=1782721020)
        events = [dict(frame, amount=80, effectName="EzrealBasicAttack"), hit]
        document = {"damage": {"validation": {"status": "passed"}, "events": events}}
        buffs = [
            (8, True, 1, 4, LICH_BANE_SPELLBLADE, 1),
            (9, False, 1, 4, LICH_BANE_SPELLBLADE, 0),
        ]
        inventory = {1: [(5, True)]}
        combat = {
            (owner, field): [(7, value), (10, value)]
            for owner, field, value in (
                (1, "baseAttackDamage", 100),
                (1, "unscaledAbilityPower", 100),
                (1, "abilityPowerMultiplierBonus", 0),
                (2, "magicResistance", 20),
                (1, "magicResistanceRemaining", 1),
                (1, "flatMagicPen", 0),
                (2, "shield", 0),
            )
        }
        self.assertEqual(
            set(matched_spellblade_damage(document, 3100, inventory, buffs, combat)), {1}
        )
        self.assertEqual(
            matched_spellblade_damage(document, 3100, inventory, buffs[:1], combat), {}
        )
        events.append(dict(hit))
        self.assertEqual(matched_spellblade_damage(document, 3100, inventory, buffs, combat), {})

        events[:] = [events[0], dict(hit, amount=50)]
        combat.update(
            {
                (2, "armor"): [(7, 100), (10, 100)],
                (1, "armorRemaining"): [(7, 1), (10, 1)],
                (1, "lethality"): [(7, 0), (10, 0)],
            }
        )
        sheen = [
            (time, added, owner, slot, 0x0079EBBE, source)
            for time, added, owner, slot, _, source in buffs
        ]
        self.assertEqual(
            set(matched_spellblade_damage(document, 3057, inventory, sheen, combat)), {1}
        )
        self.assertEqual(matched_spellblade_damage(document, 3078, inventory, sheen, combat), {})

        events[:] = [events[0], dict(hit, amount=75)]
        iceborn = [
            (time, added, owner, slot, 0x09989856, source)
            for time, added, owner, slot, _, source in buffs
        ]
        self.assertEqual(
            set(matched_spellblade_damage(document, 6662, inventory, iceborn, combat)), {1}
        )
        self.assertEqual(matched_spellblade_damage(document, 6662, inventory, sheen, combat), {})


class StormsurgeTests(unittest.TestCase):
    def test_spread_requires_the_original_mark_to_end_and_the_item_to_stay_equipped(self):
        document = {
            "summary": {
                "durationSeconds": 20,
                "participants": [
                    {"id": 1, "team": 100},
                    {"id": 2, "team": 200},
                    {"id": 3, "team": 200},
                ],
            },
            "damage": {
                "validation": {"status": "passed"},
                "events": [
                    {"source": 1, "target": target, "time": 9, "relation": "enemy", "amount": 100}
                    for target in (2, 3)
                ],
            },
        }
        acquisitions = [{"participantId": 1, "augmentId": STORMSURGE_UPGRADE, "firstObservedAt": 5}]
        events = [(7, True, 2, 4, SQUALL_MARK, 1), (9, True, 3, 5, SQUALL_MARK, 1)]
        inventory = {1: [(6, True)]}
        self.assertEqual(observed_squall_spreads(document, acquisitions, inventory, events), [])
        events.append((9, False, 2, 4, SQUALL_MARK, 0))
        self.assertEqual(
            observed_squall_spreads(document, acquisitions, inventory, events),
            [{"time": 9, "participantId": 1, "primaryId": 2, "targetId": 3}],
        )
        inventory[1].append((8, False))
        self.assertEqual(observed_squall_spreads(document, acquisitions, inventory, events), [])


class KnightsVowImpactTests(unittest.TestCase):
    def test_estimates_avoided_damage_and_matches_healing_with_separate_health_checks(self):
        people = [{"id": 1, "team": 100}, {"id": 2, "team": 100}, {"id": 3, "team": 200}]
        event = {"relation": "enemy", "effectHash": 0, "time": 5}
        damage = [
            dict(event, source=3, target=1, effectHash=KNIGHTS_VOW_DAMAGE, amount=7),
            dict(event, source=3, target=2, amount=86),
            dict(event, source=2, target=3, time=6, amount=100),
        ]
        document = {
            "summary": {"participants": people},
            "damage": {"validation": {"status": "passed"}, "events": damage},
        }
        snapshots = [
            entry
            for time in (1, 9)
            for entry in (
                (time, True, 1, 1, KNIGHTS_VOW_KNIGHT, 1),
                (time, True, 2, 1, KNIGHTS_VOW_LIEGE, 1),
            )
        ]
        values = {
            (1, "maxHealth"): 1000,
            (1, "shield"): 0,
            (2, "shield"): 0,
            (1, "armor"): 300,
            (2, "armor"): 100,
            (1, "magicResistance"): 50,
            (2, "magicResistance"): 50,
            (3, "armorRemaining"): 1,
            (3, "lethality"): 0,
            (3, "magicResistanceRemaining"): 1,
            (3, "flatMagicPen"): 0,
        }
        combat = {key: [(4, value)] for key, value in values.items()}
        combat[1, "currentHealth"] = [(4.95, 700), (5.02, 693), (5.97, 693), (6.05, 705)]
        combat[2, "currentHealth"] = [(4.95, 800), (5.02, 714)]
        impact = matched_knights_vow_impact(document, {1: [(2, True)]}, combat, snapshots, {0: 2})
        self.assertEqual([row["kind"] for row in impact], ["avoided", "healing"])
        self.assertAlmostEqual(impact[0]["amount"], 14)
        self.assertAlmostEqual(impact[1]["amount"], 12)
        shielded = combat | {(1, "shield"): [(4, 50)]}
        impact = matched_knights_vow_impact(document, {1: [(2, True)]}, shielded, snapshots, {0: 2})
        self.assertEqual([row["kind"] for row in impact], ["healing"])


class UnendingDespairTests(unittest.TestCase):
    def test_requires_a_unique_damage_pulse_explaining_the_observed_health_gain(self):
        tick = {"source": 1, "time": 5, "relation": "enemy", "effectHash": 1782721020}
        hits = [dict(tick, target=2, amount=50), dict(tick, target=3, amount=50)]
        readings = {
            (1, "currentHealth"): [(4.9, 300), (5.04, 550)],
            (1, "maxHealth"): [(4, 1000)],
            (1, "flatMagicPen"): [(4, 0)],
            (1, "magicResistanceRemaining"): [(4, 1)],
            (2, "magicResistance"): [(4, 100)],
            (3, "magicResistance"): [(4, 100)],
            (2, "shield"): [(4, 0)],
            (3, "shield"): [(4, 0)],
        }

        def run(events, combat=readings):
            document = {"damage": {"validation": {"status": "passed"}, "events": events}}
            return matched_unending_pulses(document, {1: [(3, True)]}, combat)

        healing, damage = run(hits)
        self.assertEqual(healing[0]["amount"], 250)
        self.assertEqual(healing[0]["eventIndices"], (0, 1))
        self.assertEqual(list(damage), [0, 1])
        self.assertEqual(run(hits + [dict(tick, source=2, target=1, amount=10)]), ([], {}))
        self.assertEqual(run(hits + [hits[0]]), ([], {}))
        self.assertEqual(run(hits, readings | {(1, "maxHealth"): [(4, 550)]}), ([], {}))
        incoming = dict(tick, source=2, target=1, amount=260)
        under_fire = readings | {
            (1, "currentHealth"): [(4.9, 300), (5.04, 290)],
            (1, "shield"): [(4.8, 0)],
        }
        self.assertEqual(run(hits + [incoming], under_fire)[0][0]["amount"], 250)
        self.assertEqual(run(hits + [dict(incoming, time=5.02)], under_fire), ([], {}))
        self.assertEqual(
            run(hits + [incoming], under_fire | {(1, "shield"): [(4.8, 0), (5, 30)]}), ([], {})
        )
        self.assertEqual(
            run(hits + [incoming], under_fire | {(1, "maxHealth"): [(4, 500)]}), ([], {})
        )


class SunfireDamageTests(unittest.TestCase):
    def test_requires_two_targets_at_consecutive_formula_matching_pulses(self):
        from match_history.analysis.augment_stat_bonuses import CHAMPIONS

        source = {"id": 1, "champion": "Alistar"}
        health = CHAMPIONS["Alistar"]["stats"]["hp"] + 1000
        events = [
            {
                "source": 1,
                "target": target,
                "time": time,
                "relation": "enemy",
                "effectHash": 1782721020,
                "amount": 17.5,
            }
            for time in (5, 5 + 32 / 30)
            for target in (2, 3)
        ]
        buffs = [(4, True, 1, 1, SUNFIRE_AURA, 1), (8, False, 1, 1, SUNFIRE_AURA, 0)]
        values = {
            (1, "maxHealth"): health,
            (1, "flatMagicPen"): 0,
            (1, "magicResistanceRemaining"): 1,
        }
        for target in (2, 3):
            values[target, "shield"] = 0
            values[target, "magicResistance"] = 100
        combat = {key: [(3, value)] for key, value in values.items()}

        def match(hits, observed=buffs, inventory=None):
            document = {
                "summary": {"participants": [source]},
                "progression": {"events": [{"participantId": 1, "time": 0, "level": 1}]},
                "damage": {"validation": {"status": "passed"}, "events": hits},
            }
            return matched_sunfire_damage(
                document, observed, {1: [(3, True)]} if inventory is None else inventory, combat
            )

        self.assertEqual(list(match(events)), [0, 1, 2, 3])
        self.assertEqual(match(events[::2]), {})
        self.assertEqual(match(events, observed=buffs[:1]), {})
        self.assertEqual(match(events, inventory={1: [(3, True), (6, False)]}), {})


class BladeDamageTests(unittest.TestCase):
    def test_requires_one_candidate_from_recent_pre_hit_health(self):
        common = {"source": 1, "target": 2, "time": 5, "relation": "enemy"}
        auto = dict(common, effectName="TwitchBasicAttack", instanceKind="attack", amount=50)
        on_hit = dict(common, effectHash=1782721020, amount=30)
        attributes = {
            (1, "armorRemaining"): 1,
            (1, "lethality"): 0,
            (2, "armor"): 100,
            (2, "shield"): 0,
        }
        combat = {key: [(4, value), (6, value)] for key, value in attributes.items()}
        combat[2, "currentHealth"] = [(4.9, 1000), (5.0, 920)]
        inventory = {1: [(3, True)]}

        def match(events, readings=combat, ownership=inventory):
            document = {"damage": {"validation": {"status": "passed"}, "events": events}}
            return matched_blade_damage(document, ownership, readings)

        self.assertEqual(list(match([auto, on_hit])), [1])
        self.assertEqual(match([auto, on_hit, on_hit]), {})
        self.assertEqual(match([auto, on_hit], ownership={1: [(5, True)]}), {})
        self.assertEqual(
            match([auto, on_hit], readings=combat | {(2, "currentHealth"): [(4.7, 1000)]}), {}
        )


class WrathCircleTests(unittest.TestCase):
    def test_requires_unique_resistance_adjusted_pair_with_both_effects_active(self):
        event = {"time": 5, "source": 1, "target": 2, "relation": "enemy"}
        wrath = dict(event, effectHash=0x09EE7858, amount=4.2)
        trigger = dict(event, effectHash=1782721020, amount=100)
        buffs = [(4, True, 1, 10, 0x09EE7858, 1)]
        acquired = [{"participantId": 1, "firstObservedAt": 2, "augmentId": 1015}]
        combat = {
            (1, "flatMagicPen"): [(4, 0)],
            (1, "magicResistanceRemaining"): [(4, 1)],
            (2, "magicResistance"): [(4, 100)],
        }

        def match(events, changes=buffs, augments=acquired):
            document = {"damage": {"validation": {"status": "passed"}, "events": events}}
            return matched_wrath_circle_damage(document, changes, combat, augments)

        self.assertEqual(list(match([trigger, wrath])), [1])
        self.assertEqual(match([trigger, wrath, wrath]), {})
        self.assertEqual(match([trigger, wrath], augments=[]), {})
        self.assertEqual(match([trigger, wrath], changes=buffs + [(4.5, False, 1, 10, 0, 0)]), {})
        self.assertEqual(match([dict(trigger, time=5.033), wrath]), {})


class TitanicCleaveTests(unittest.TestCase):
    def test_requires_a_complete_empowered_attack_and_verified_ownership(self):
        event = {"time": 5, "source": 1, "relation": "enemy"}
        shared_hash = 1782721020
        events = [
            dict(event, target=2, amount=40, effectHash=0),
            dict(event, target=3, amount=90, effectHash=0),
            dict(event, target=2, amount=10, effectHash=shared_hash),
            dict(event, target=3, amount=30, effectHash=shared_hash),
            dict(event, target=2, amount=50, effectName="GarenBasicAttack2", instanceKind="attack"),
        ]
        damage = {"validation": {"status": "passed"}, "events": events}
        values = {
            (1, "baseAttackDamage"): 80,
            (1, "bonusAttackDamage"): 20,
            (1, "attackDamageMultiplierBonus"): 0,
            (1, "maxHealth"): 2000,
            (1, "armorRemaining"): 1,
            (1, "lethality"): 0,
            (2, "armor"): 100,
            (2, "shield"): 0,
            (3, "armor"): 100,
            (3, "shield"): 0,
        }
        combat = {key: [(4, value), (6, value)] for key, value in values.items()}
        purchased = {1: [(3, True)]}
        self.assertEqual(
            sorted(matched_titanic_cleave({"damage": damage}, purchased, combat)), [0, 1, 2, 3]
        )
        passive = {"damage": dict(damage, events=events[2:])}
        recent = combat | {(3, "armor"): [(4, 100), (6, 110)]}
        self.assertEqual(sorted(matched_titanic_cleave(passive, purchased, recent)), [0, 1])
        self.assertEqual(
            matched_titanic_cleave(
                passive, purchased, combat | {(3, "armor"): [(4, 100), (5, 110), (6, 110)]}
            ),
            {},
        )
        self.assertEqual(
            matched_titanic_cleave(passive, purchased, combat | {(3, "armor"): [(-30, 100)]}),
            {},
        )
        for trial, ownership in (
            (events[:-2] + events[-1:], purchased),
            (events, {1: [(5, True)]}),
            (events[:1] + [dict(events[1], amount=89)] + events[2:], purchased),
        ):
            self.assertEqual(
                matched_titanic_cleave({"damage": dict(damage, events=trial)}, ownership, combat),
                {},
            )


class ReplayHeartsteelTests(unittest.TestCase):
    def test_procs_follow_purchase_undo_sale_and_repurchase_per_owner(self):
        document = {
            "summary": {
                "mapId": 12,
                "durationSeconds": 60,
                "participants": [{"id": 1, "team": 100}, {"id": 2, "team": 200}],
                "details": {
                    "events": [
                        {"participantId": 1, "time": 20, "type": "ITEM_UNDO", "beforeId": 3084},
                        {"participantId": 1, "time": 50, "type": "ITEM_SOLD", "itemId": 3084},
                    ]
                },
            },
            "progression": {
                "purchases": [
                    {"participantId": 1, "time": time, "itemId": 3084, "action": "purchase"}
                    for time in (10, 30, 55)
                ]
            },
        }
        ownership = item_inventory_changes(document, HEARTSTEEL)
        markers = [(time, 1, 2) for time in (8, 10, 14, 14, 20, 25, 42, 51, 57, 62)]
        markers.extend([(44, 2, 1), (46, 1, 1)])
        self.assertEqual(
            observed_heartsteel_procs(document, markers, ownership),
            [{"time": time, "participantId": 1, "targetId": 2} for time in (14, 42, 57)],
        )


class ReplayFrozenHeartTests(unittest.TestCase):
    def test_windup_estimate_requires_speed_to_remain_stable_after_aura_applies(self):
        document = {
            "summary": {"participants": [{"id": 2, "champion": "Darius"}]},
            "damage": {"events": [{"source": 2, "time": 12}]},
        }
        starts = [{"eventIndex": 0, "start": 12 - 8 / 30}]
        hits = [{"eventIndex": 0, "itemOwnerId": 1, "auraStart": 10}]
        combat = {(2, "attackSpeed"): [(9.9, 2.195), (10.03, 1.756)]}
        model_frozen_heart_windup(document, hits, starts, combat)
        self.assertEqual(hits[0].pop("estimatedWindupTicksAdded"), 1)
        combat[2, "attackSpeed"].extend([(11, 2.015), (11.2, 1.756)])
        model_frozen_heart_windup(document, hits, starts, combat)
        self.assertNotIn("estimatedWindupTicksAdded", hits[0])

    def test_requires_a_unique_paired_aura_and_continuous_ownership(self):
        document = {
            "summary": {
                "participants": [{"id": n, "team": 200 if n == 2 else 100} for n in (1, 2, 3)]
            },
            "damage": {
                "validation": {"status": "passed"},
                "events": [
                    {
                        "time": time,
                        "source": 2,
                        "target": 1,
                        "amount": 100,
                        "relation": "enemy",
                        "instanceKind": "attack",
                        "effectName": "AsheBasicAttack",
                    }
                    for time in (10, 11, 13, 15, 17, 20)
                ],
            },
        }
        buff = FROZEN_HEART_AURA
        records = [
            (10, True, 2, 4, buff, 1),
            (12, True, 2, 5, buff, 3),
            (14, False, 2, 5, buff, 0),
            (20, False, 2, 4, buff, 0),
        ]
        ownership = {1: [(5, True), (16, False)], 3: [(5, True)]}
        self.assertEqual(
            linked_frozen_heart_hits(document, records, ownership),
            [{"eventIndex": index, "itemOwnerId": 1, "auraStart": 10} for index in (1, 3)],
        )
