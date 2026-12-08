import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import match_history.analysis.augment_damage as augment_damage


class AugmentAPScalingTests(unittest.TestCase):
    def test_peaks_follow_each_augment_acquisition_until_replacement(self):
        acquisitions = [
            {"participantId": 1, "augmentId": 1030, "firstObservedAt": 7},
            {"participantId": 1, "augmentId": 2009, "firstObservedAt": 9},
            {"participantId": 1, "augmentId": 2132, "firstObservedAt": 10},
            {"participantId": 1, "augmentId": 317, "firstObservedAt": 13},
        ]
        combat = {
            (1, "unscaledAbilityPower"): [(5, 100), (10, 200), (14, 400)],
            (1, "abilityPowerMultiplierBonus"): [(5, 0), (10, 0.5)],
        }
        rows = augment_damage.observed_ap_scaling(
            {"summary": {"durationSeconds": 20}}, {1}, acquisitions, combat
        )
        self.assertEqual(
            [(row["augmentId"], row["time"], round(row["amount"], 2)) for row in rows],
            [(1030, 7, 30), (2009, 9, 5), (1030, 10, 90), (2009, 10, 15), (2132, 10, 10.5)],
        )


class AugmentHitHealingTests(unittest.TestCase):
    def test_matches_uncapped_healing_on_an_isolated_attack_after_acquisition(self):
        hit = {
            "source": 1,
            "target": 2,
            "time": 9,
            "amount": 100,
            "effectName": "SwainBasicAttack",
            "relation": "enemy",
        }
        document = {
            "summary": {"mapId": 12, "durationSeconds": 15},
            "damage": {"validation": {"status": "passed"}, "events": [hit]},
        }
        acquisitions = [{"participantId": 1, "augmentId": 2132, "firstObservedAt": 5}]
        stats = {
            (1, "currentHealth"): [(8.9, 600), (9.03, 613.5)],
            (1, "maxHealth"): [(5, 800), (12, 800)],
            (1, "unscaledAbilityPower"): [(5, 100), (12, 100)],
            (1, "abilityPowerMultiplierBonus"): [(5, 0), (12, 0)],
        }
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(document, acquisitions, stats),
            [{"participantId": 1, "augmentId": 2132, "time": 9.03, "amount": 13.5}],
        )
        self.assertEqual(augment_damage.matched_augment_hit_healing(document, [], stats), [])
        still_here = dict(acquisitions[0], augmentId=3131)
        still_here_stats = stats | {(1, "currentHealth"): [(8.9, 600), (9.03, 608.75)]}
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(document, [still_here], still_here_stats),
            [{"participantId": 1, "augmentId": 3131, "time": 9.03, "amount": 8.75}],
        )
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(
                document, [*acquisitions, still_here], still_here_stats
            ),
            [],
        )
        document["damage"]["events"].append(dict(hit, source=2, target=1))
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(document, acquisitions, stats), []
        )

    def test_goredrink_spell_heals_require_a_reviewed_spell_and_a_clear_health_gain(self):
        hit = {
            "source": 1,
            "target": 2,
            "time": 9,
            "amount": 100,
            "effectName": "CaitlynQ",
            "relation": "enemy",
        }
        document = {
            "summary": {"mapId": 12, "durationSeconds": 15},
            "damage": {"validation": {"status": "passed"}, "events": [hit]},
        }
        acquisitions = [{"participantId": 1, "augmentId": 1138, "firstObservedAt": 5}]
        stats = {
            (1, "currentHealth"): [(8.9, 600), (9.03, 615)],
            (1, "maxHealth"): [(5, 800), (12, 800)],
        }
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(document, acquisitions, stats),
            [
                {
                    "participantId": 1,
                    "augmentId": 1138,
                    "time": 9.03,
                    "amount": 15,
                    "spell": "CaitlynQ",
                }
            ],
        )
        hit["effectName"] = "UnreviewedSpell"
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(document, acquisitions, stats), []
        )
        hit.update(effectName="CaitlynQ", amount=20)
        stats[1, "currentHealth"][-1] = (9.03, 603)
        self.assertEqual(
            augment_damage.matched_augment_hit_healing(document, acquisitions, stats), []
        )


class BigBrainShieldGrantTests(unittest.TestCase):
    def test_requires_zero_baseline_and_stable_scaled_ability_power(self):
        acquisition = {"participantId": 1, "firstObservedAt": 5, "augmentId": 1180}
        combat = {
            (1, "shield"): [(4, 0), (5.03, 360)],
            (1, "unscaledAbilityPower"): [(4, 100), (6, 100)],
            (1, "abilityPowerMultiplierBonus"): [(4, 0.2), (6, 0.2)],
        }
        result = augment_damage.big_brain_shield_grants([acquisition], combat, 10)
        self.assertEqual(result, [{"participantId": 1, "time": 5.03, "amount": 360}])
        for change in (
            {(1, "shield"): [(4, 40), (5.03, 360)]},
            {(1, "abilityPowerMultiplierBonus"): [(4, 0.2), (6, 0.3)]},
            {(1, "unscaledAbilityPower"): [(4, 100), (5.01, None), (6, 100)]},
            {(1, "shield"): [(4, 0), (5.03, 400)]},
        ):
            self.assertEqual(
                augment_damage.big_brain_shield_grants([acquisition], combat | change, 10), []
            )


class HeavyHitterDamageTests(unittest.TestCase):
    def test_matches_only_an_isolated_bonus_with_agreeing_primary_damage(self):
        values = {
            (1, "maxHealth"): 2000,
            (1, "baseAttackDamage"): 80,
            (1, "bonusAttackDamage"): 20,
            (1, "attackDamageMultiplierBonus"): 0.2,
            (1, "armorRemaining"): 0.6,
            (1, "lethality"): 20,
            (2, "armor"): 200,
            (2, "shield"): 0,
        }
        event = {"source": 1, "target": 2, "time": 5, "relation": "enemy"}
        attack = dict(event, amount=60, instanceKind="attack", effectName="NautilusBasicAttack")
        bonus = dict(event, amount=35, effectHash=0)
        for events, shield, expected in (
            ([attack, bonus], 0, 1),
            ([bonus, attack], 0, 0),
            ([attack, bonus], 50, None),
            ([dict(attack, amount=62), bonus], 0, None),
            ([attack, bonus, bonus], 0, None),
        ):
            values[2, "shield"] = shield
            readings = {key: [(0, value), (10, value)] for key, value in values.items()}
            result = augment_damage.heavy_hitter_damage({1: [(5, 2)]}, readings, events)
            self.assertEqual(result[0]["hits"][0].get("recordedDamageIndex"), expected)

    def test_estimates_only_landed_autos_bracketed_by_agreeing_health(self):
        readings = {
            (1, "maxHealth"): [
                (0, 2000),
                (10, 2000),
                (20, None),
                (30, 2100),
                (40, 2100),
                (110, 2100),
            ],
            (1, "armorRemaining"): [(0, 0.6), (10, 0.6)],
            (1, "lethality"): [(0, 20), (10, 20)],
            (2, "armor"): [(0, 200), (10, 200)],
        }
        observations = augment_damage.heavy_hitter_damage(
            {1: [(time, 2) for time in (5, 10, 20, 35, 50)]}, readings
        )
        self.assertEqual(
            observations,
            [
                {
                    "participantId": 1,
                    "hits": [
                        {"time": 5, "rawBonus": 70.0, "armorAdjustedBonus": 35.0},
                        {"time": 35, "rawBonus": 73.5},
                    ],
                }
            ],
        )


def document(build="16.23.841.8428"):
    return {
        "source": {"build": build},
        "summary": {
            "participants": [
                {"id": 1, "champion": "Ahri", "team": 100},
                {"id": 2, "champion": "Lux", "team": 100},
                {"id": 3, "champion": "Garen", "team": 200},
            ],
            "details": {
                "players": [
                    {"id": 1, "augments": [10, 20]},
                    {"id": 2, "augments": []},
                    {"id": 3, "augments": []},
                ]
            },
        },
        "damage": {"status": "available", "validation": {"status": "passed"}, "events": []},
    }


def profile():
    return {
        "schema": "league-augment-effect-map/v1",
        "builds": ["16.23.841.8428"],
        "mappingMethod": "Explicit test association",
        "metricMeaning": "Associated hits, not incremental damage",
        "effects": {
            "101": [
                {"augmentId": 10, "name": "Augment_Example", "metric": "associated"},
                {"augmentId": 10, "name": "Augment_Example", "metric": "associated"},
            ],
            "202": [
                {"augmentId": 10, "name": "Augment_Shared"},
                {"augmentId": 20, "name": "Augment_Shared"},
            ],
        },
        "blockedChampionHashes": {},
    }


class AugmentDamageTests(unittest.TestCase):
    def analyze(self, data, effect_profile=None):
        with patch.object(augment_damage, "PROFILE", effect_profile or profile()):
            return augment_damage.analyze_augment_damage(data)

    def test_en_passant_adds_confirmed_activations_once_without_a_damage_record(self):
        data = document()
        data["damage"]["events"] = [{"source": 1, "time": 20.01}]
        acquisitions = [
            {"participantId": 1, "augmentId": 2098, "firstObservedAt": 10},
            {"participantId": 1, "augmentId": 317, "firstObservedAt": 30},
        ]
        times = (5, 19.9998, 25.0002, 35)
        buffs = [(time, True, 1, 0, augment_damage.EN_PASSANT_COUNT, 1) for time in times]
        markers = {(round(time, 3), 1) for time in times} | {(28, 1)}
        self.assertEqual(
            augment_damage.confirmed_vital_activations_without_damage(
                data, acquisitions, buffs, markers, [0]
            ),
            [{"participantId": 1, "time": 25}],
        )

    def test_get_jinxed_requires_recap_and_a_unique_hit_from_the_credited_killer(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [3004]
        rocket = {
            "source": 1,
            "target": 3,
            "time": 40.001,
            "effectHash": 121552196,
            "amount": 140.5,
        }
        data["damage"]["events"] = [rocket]
        recap = {"participantId": 1, "spellName": "augment_getjinxed", "physicalDamage": 140}
        data["eliminations"] = {
            "events": [{"killer": 1, "victim": 3, "time": 40, "damageReceived": [recap]}],
        }

        def row():
            return augment_damage.analyze_augment_damage(data)["players"][0]["augments"][0]

        self.assertEqual(row()["eliminationTriggers"]["times"], [40])
        data["damage"]["events"].append(dict(rocket, source=2, effectHash=0, amount=5))
        data["damage"]["events"].append(dict(rocket, time=39.968, effectHash=0, amount=5))
        self.assertEqual(row()["eliminationTriggers"]["times"], [40])
        recap["spellName"] = "unrelated"
        self.assertNotIn("eliminationTriggers", row())
        recap["spellName"] = "augment_getjinxed"
        data["damage"]["events"].append(dict(rocket, effectHash=0, amount=5))
        self.assertNotIn("eliminationTriggers", row())
        self.assertEqual(row()["damage"], 140.5)

    def test_shared_effect_requires_a_confirmed_acquisition_and_ends_on_reset(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [3048, 2103]
        data["damage"]["events"] = [
            {"source": 1, "target": 3, "time": t, "effectHash": h, "amount": 100}
            for t, h in ((5, 138564005), (16, 138564005), (17, 148026437), (25, 138564005))
        ]
        data["analysis"] = {
            "augmentTrackers": {
                "provenance": {
                    "augmentAcquisitions": [
                        {"participantId": 1, "augmentId": 3048, "firstObservedAt": 10},
                        {"participantId": 1, "augmentId": 317, "firstObservedAt": 20},
                    ]
                }
            }
        }
        downtown, bees = self.analyze(data)["players"][0]["augments"]
        self.assertIsNone(downtown["damage"])
        self.assertEqual((bees["damage"], bees["firstHitAt"], bees["instances"]), (100, 16, 1))

    def test_heavy_hitter_counts_only_identified_autos_during_ownership(self):
        data = document()
        data["summary"]["mapId"] = 12
        data["analysis"] = {
            "augmentTrackers": {
                "provenance": {
                    "augmentAcquisitions": [
                        {"participantId": 1, "augmentId": 1181, "firstObservedAt": 10},
                        {"participantId": 1, "augmentId": 12317, "firstObservedAt": 20},
                    ]
                }
            }
        }
        data["damage"]["events"] = [
            {
                "source": 1,
                "target": target,
                "time": time,
                "relation": "enemy",
                "amount": 50,
                "instanceKind": "attack",
                "effectName": name,
            }
            for time, target, name in [
                (9, 3, "AhriBasicAttack"),
                (12, 3, "AhriBasicAttack"),
                (12, 3, "AhriBasicAttack"),
                (14, 3, "AhriCritAttack"),
                (15, 2, "AhriBasicAttack"),
                (16, 3, "UnverifiedHit"),
                (20, 3, "AhriBasicAttack"),
            ]
        ]
        self.assertEqual(augment_damage.heavy_hitter_hits(data), {1: [(12, 3), (14, 3)]})

    def test_arcane_axiom_counts_only_verified_enemy_deaths_after_acquisition(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [3118]
        data["analysis"] = {
            "augmentTrackers": {
                "provenance": {
                    "augmentAcquisitions": [
                        {"participantId": 1, "augmentId": 3118, "firstObservedAt": 10}
                    ]
                }
            }
        }
        data["eliminations"] = {
            "status": "available",
            "validation": {"status": "passed"},
            "events": [{"time": time, "victim": 3} for time in (10, 13, 14, 21, 25)],
        }
        data["damage"]["events"] = [
            {"source": 1, "target": 3, "time": time, "amount": 20} for time in (9, 11, 17, 24)
        ]
        row = self.analyze(data)["players"][0]["augments"][0]
        self.assertEqual(
            row["eliminationTriggers"], {"count": 2, "lastObservedAt": 25, "times": [13, 25]}
        )
        data["eliminations"]["validation"]["status"] = "failed"
        row = self.analyze(data)["players"][0]["augments"][0]
        self.assertNotIn("eliminationTriggers", row)

    def test_infinite_recursion_counts_verified_takedowns_even_without_damage(self):
        data = document()
        data["summary"]["mapId"] = 12
        data["summary"]["details"]["players"][0]["augments"] = [1388]
        data["analysis"] = {
            "augmentTrackers": {
                "provenance": {
                    "augmentAcquisitions": [
                        {"participantId": 1, "augmentId": 1388, "firstObservedAt": 10}
                    ]
                }
            }
        }
        data["damage"]["status"] = "unavailable"
        data["eliminations"] = {
            "status": "available",
            "validation": {"status": "passed"},
            "events": [
                {"time": 10, "victim": 3, "killer": 1},
                {"time": 15, "victim": 3, "killer": 2, "assists": [1]},
                {"time": 20, "victim": 3, "killer": 1, "assists": [1]},
                {"time": 25, "victim": 2, "killer": 1},
            ],
        }
        row = self.analyze(data)["players"][0]["augments"][0]
        self.assertEqual(
            row["eliminationTriggers"], {"count": 2, "lastObservedAt": 20, "times": [15, 20]}
        )
        data["summary"]["mapId"] = 30
        row = self.analyze(data)["players"][0]["augments"][0]
        self.assertNotIn("eliminationTriggers", row)

    def test_attributes_hits_from_a_granted_augment_only_after_the_grant(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [20]
        data["analysis"] = {
            "augmentTrackers": {
                "provenance": {
                    "pandoraGrants": [{"participantId": 1, "augmentId": 10, "firstObservedAt": 5}]
                }
            }
        }
        data["damage"]["events"] = [
            {"source": 1, "target": 3, "time": time, "effectHash": 101, "amount": 20}
            for time in (4, 6)
        ]
        row = self.analyze(data)["players"][0]["augments"][0]
        self.assertEqual((row["augmentId"], row["instances"], row["damage"]), (10, 1, 20))

    def test_nightstalking_requires_credit_and_recent_damage_but_get_excited_only_credit(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [1322, 1326]
        data["analysis"] = {
            "augmentTrackers": {
                "provenance": {
                    "augmentAcquisitions": [
                        {"participantId": 1, "augmentId": augment, "firstObservedAt": 10}
                        for augment in (1322, 1326)
                    ]
                }
            }
        }
        data["eliminations"] = {
            "status": "available",
            "validation": {"status": "passed"},
            "events": [
                {"time": 15, "victim": 3, "killer": 2, "assists": [1]},
                {"time": 25, "victim": 3, "killer": 2, "assists": []},
                {"time": 35, "victim": 3, "killer": 1, "assists": []},
            ],
        }
        data["damage"]["events"] = [
            {"source": 1, "target": 3, "time": time, "amount": 20} for time in (13, 23, 30)
        ]
        excited, nightstalking = self.analyze(data)["players"][0]["augments"]
        self.assertEqual(
            excited["eliminationTriggers"], {"count": 2, "lastObservedAt": 35, "times": [15, 35]}
        )
        self.assertEqual(
            nightstalking["eliminationTriggers"], {"count": 1, "lastObservedAt": 15, "times": [15]}
        )

    def test_reference_duplicates_do_not_double_count_but_real_duplicate_hits_remain(self):
        data = document()
        event = {"source": 1, "target": 3, "time": 2, "effectHash": 101, "amount": 12.5}
        data["damage"]["events"] = [event, copy.deepcopy(event)]
        result = self.analyze(data)
        row = result["players"][0]["augments"][0]
        self.assertEqual(row["damage"], 25)
        self.assertEqual(row["instances"], 2)
        self.assertEqual(row["championsHit"], 1)
        self.assertEqual(row["largestHit"], 12.5)
        self.assertEqual((row["firstHitAt"], row["lastHitAt"]), (2, 2))
        self.assertEqual(row["metric"], "associated")
        self.assertEqual(row["method"], "reconstructed")
        self.assertEqual(result["scope"], "enemy-champions")
        self.assertEqual(result["status"], "partial")

    def test_unmapped_unobserved_and_unsupported_are_not_claimed_zero(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"].append(30)
        result = self.analyze(data)
        self.assertEqual(
            [row["status"] for row in result["players"][0]["augments"]],
            ["not-observed", "not-observed", "unmapped"],
        )
        self.assertTrue(all(row["damage"] is None for row in result["players"][0]["augments"]))
        result = self.analyze(document("16.24.1.1"))
        self.assertEqual(result["status"], "unavailable")
        self.assertTrue(
            all(
                row["status"] == "unsupported-build" and row["damage"] is None
                for row in result["players"][0]["augments"]
            )
        )

    def test_friendly_unselected_ambiguous_and_champion_hash_collisions_are_excluded(self):
        data = document()
        data["damage"]["events"] = [
            {"source": 1, "target": 2, "effectHash": 101, "amount": 100},
            {"source": 2, "target": 3, "effectHash": 101, "amount": 100},
            {"source": 1, "target": 3, "effectHash": 202, "amount": 100},
            {"source": 1, "target": 3, "effectHash": 303, "amount": 100},
        ]
        effects = profile()
        effects["effects"]["303"] = [{"augmentId": 10, "name": "Augment_Collision"}]
        effects["blockedChampionHashes"]["303"] = ["Ahri"]
        result = self.analyze(data, effects)
        self.assertTrue(
            all(
                row["damage"] is None and row["instances"] == 0
                for player in result["players"]
                for row in player["augments"]
            )
        )

    def test_shared_item_aura_is_not_attributed_to_icathias_fall(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [1361]
        data["damage"]["events"] = [
            {"source": 1, "target": 3, "effectHash": 76827873, "amount": 100}
        ]
        result = augment_damage.analyze_augment_damage(data)
        row = result["players"][0]["augments"][0]
        self.assertIsNone(row["damage"])
        self.assertNotIn("76827873", augment_damage.PROFILE["effects"])
        self.assertTrue(
            any(row["name"] == "Item3068Aura" for row in augment_damage.PROFILE["rejectedEffects"])
        )

    def test_unverified_event_stream_does_not_publish_associations(self):
        data = document()
        data["damage"]["validation"]["status"] = "failed"
        data["damage"]["events"] = [{"source": 1, "target": 3, "effectHash": 101, "amount": 100}]
        result = self.analyze(data)
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["players"][0]["augments"][0]["damage"])

    def test_real_cache_event_audit_uses_only_existing_enemy_hits(self):
        root = Path(os.environ.get("MATCH_HISTORY_AUDIT_ROOT", Path(__file__).parents[1]))
        index_path = root / "cache/index.json"
        if not index_path.exists():
            self.skipTest("No personal cache is bundled in source releases")
        index = json.loads(index_path.read_text(encoding="utf-8"))
        match = next(
            (
                row
                for row in index["matches"]
                if row.get("build") in augment_damage.PROFILE["builds"]
                and row.get("damageInstancesReady")
            ),
            None,
        )
        if not match:
            self.skipTest("No supported decoded match in this cache")
        raw = json.loads((root / match["documentHref"]).read_text(encoding="utf-8"))
        result = augment_damage.analyze_augment_damage(raw)
        people = {person["id"]: person for person in raw["summary"]["participants"]}
        for player in result["players"]:
            for row in player["augments"]:
                if row["damage"] is None:
                    continue
                hashes = set(row["effectHashes"])
                hits = [
                    event
                    for event in raw["damage"]["events"]
                    if event["source"] == player["participantId"]
                    and event.get("effectHash") in hashes
                    and event["amount"] > 0
                    and people[event["source"]]["team"] != people[event["target"]]["team"]
                ]
                self.assertEqual(row["instances"], len(hits))
                self.assertAlmostEqual(
                    row["damage"], sum(event["amount"] for event in hits), places=6
                )
                self.assertEqual(row["metric"], "associated")
