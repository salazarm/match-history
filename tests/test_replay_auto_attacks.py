import unittest

from match_history.replay.replay_auto_attacks import (
    attack_start_candidates,
    linked_auto_attack_starts,
)


class AttackStartTests(unittest.TestCase):
    def test_binds_the_attack_to_its_roster_target_and_rejects_ambiguous_links(self):
        entities = {61: 1, 62: 2, 63: 3}
        packets = {61: [(10.0, 106), (14.0, 106), (18.0, 105), (22.0, 106), (22.2, 106)]}
        companions = {61: {10.0, 18.0, 22.0, 22.2}}
        document = {
            "summary": {"participants": [{"id": 1, "champion": "Yone"}]},
            "damage": {
                "validation": {"status": "passed"},
                "events": [
                    {
                        "time": time,
                        "source": 1,
                        "target": 2,
                        "amount": 55,
                        "relation": "enemy",
                        "instanceKind": "attack",
                        "effectName": "YoneBasicAttack",
                    }
                    for time in (10.13, 14.13, 18.13, 22.33)
                ],
            },
        }
        starts = attack_start_candidates(entities, packets, companions)
        self.assertEqual(
            linked_auto_attack_starts(document, starts), [{"eventIndex": 0, "start": 10.0}]
        )
