import unittest

from match_history.replay.replay_boom_bass import CHARGE, MOVE_SPEED, linked_boom_bass_hits


class BoomBassTests(unittest.TestCase):
    def test_requires_a_unique_landed_auto_and_the_consumed_charge(self):
        document = {
            "damage": {
                "validation": {"status": "passed"},
                "events": [
                    {
                        "time": 11,
                        "source": 1,
                        "target": 2,
                        "amount": 55,
                        "relation": "enemy",
                        "instanceKind": "attack",
                        "effectName": "AsheBasicAttack",
                    }
                ],
            }
        }
        packets = [
            (10, True, 1, 4, CHARGE, 1),
            (11, False, 1, 4, CHARGE, 0),
            (11, True, 1, 5, MOVE_SPEED, 1),
        ]
        combat = {(1, "attackSpeed"): [(9.9, 1.3), (10.01, 3.3)]}
        windows = {1: (5, 20)}
        self.assertEqual(
            linked_boom_bass_hits(document, packets, windows, combat),
            [{"eventIndex": 0, "attackSpeedPercent": [130, 330]}],
        )
        self.assertEqual(linked_boom_bass_hits(document, packets[1:], windows, combat), [])
        document["damage"]["events"].append({**document["damage"]["events"][0], "target": 3})
        self.assertEqual(linked_boom_bass_hits(document, packets, windows, combat), [])

    def test_models_only_a_reconciled_melee_windup_with_stable_speed_and_aura(self):
        document = {
            "summary": {"participants": [{"id": 1, "champion": "Yone"}]},
            "damage": {
                "validation": {"status": "passed"},
                "events": [
                    {
                        "time": 11,
                        "source": 1,
                        "target": 2,
                        "amount": 90,
                        "relation": "enemy",
                        "instanceKind": "attack",
                        "effectName": "YoneCritAttack",
                    }
                ],
            },
        }
        packets = [
            (10, True, 1, 4, CHARGE, 1),
            (11, False, 1, 4, CHARGE, 0),
            (11, True, 1, 5, MOVE_SPEED, 1),
        ]
        windows = {1: (5, 20)}
        combat = {(1, "attackSpeed"): [(9.9, 1.7829), (10.01, 3.4229)]}
        starts = [{"eventIndex": 0, "start": 11 - 4 / 30}]
        aura = [{"eventIndex": 0, "itemOwnerId": 3, "auraStart": 8}]
        rows = linked_boom_bass_hits(
            document, packets, windows, combat, attack_starts=starts, frozen_heart_hits=aura
        )
        self.assertEqual(rows[0]["estimatedWindupTicksSaved"], 2)
        aura[0]["auraStart"] = 9.95
        rows = linked_boom_bass_hits(
            document, packets, windows, combat, attack_starts=starts, frozen_heart_hits=aura
        )
        self.assertNotIn("estimatedWindupTicksSaved", rows[0])
