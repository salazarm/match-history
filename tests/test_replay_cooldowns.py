import unittest

from match_history.replay.replay_cooldowns import (
    ULTIMATE_REVOLUTION_COOLDOWN,
    _karthus_cooldown_advances,
    _xerath_cooldown_records,
    cooldown_advances,
    decode_cooldown,
    link_thresh_hook_refunds,
    revolution_cooldown_windows,
)


class ReplayCooldownTests(unittest.TestCase):
    def test_thresh_refund_uses_resumed_timer_after_paired_hook_end(self):
        document = {
            "summary": {"details": {"events": [{"participantId": 1, "skillSlot": 1, "time": 3}]}},
            "damage": {
                "events": [
                    {"source": 1, "target": 2, "relation": "enemy", "amount": 100, "time": 11}
                ]
            },
        }
        cast = {
            "participantId": 1,
            "ability": "Death Sentence",
            "time": 10,
            "hitEventIndices": [0],
            "controlEventIndices": [0],
        }
        control = [(1, 2, "Death Sentence", "hook", 11, 12.5)]
        combat = {(1, "abilityHaste"): [(8, 0), (14, 0)]}
        for readings, expected in (
            ({330: {0.5}, 375: {15.5}}, 2),
            ({330: {0.5}}, None),
            ({330: {0.5}, 375: {17.5}}, None),
        ):
            row = dict(cast)
            link_thresh_hook_refunds(document, [row], control, {1: readings}, combat)
            self.assertEqual(row.get("cooldownRefundSeconds"), expected)

    def test_revolution_cooldown_must_have_a_closed_source_bound_buff(self):
        marker = ULTIMATE_REVOLUTION_COOLDOWN
        events = [(10, True, 1, 3, marker, 1), (85, False, 1, 3, marker, 0)]
        self.assertEqual(revolution_cooldown_windows(events), {1: [(10, 85)]})
        self.assertFalse(revolution_cooldown_windows(events[:1]))
        self.assertFalse(revolution_cooldown_windows([*events, (40, True, 1, 3, 42, 1)]))

    def test_decodes_ultimate_cooldown_and_rejects_an_unseen_header(self):
        slot, remaining, total = decode_cooldown(bytes.fromhex("407af7e5370d5743434a0a"))
        self.assertEqual(slot, 3)
        self.assertAlmostEqual(remaining, 98.81749, places=5)
        self.assertEqual(total, 120)
        self.assertIsNone(decode_cooldown(bytes.fromhex("fffff7e5370d5743434a0a")))

    def test_shortening_uses_remaining_time_after_the_latest_update(self):
        rows = [(10, (80, 0)), (15, (61, 80)), (25.1, (35.9, 80))]
        self.assertEqual(cooldown_advances(rows, [25]), [(25.1, 15.0)])
        self.assertEqual(cooldown_advances(rows, [25, 25.01]), [])
        self.assertEqual(cooldown_advances([*rows, (23, None)], [25]), [])
        self.assertEqual(cooldown_advances([*rows, (15, (0, 0))], [25]), [])

    def test_ignores_small_shifts_and_advances_beyond_axioms_range(self):
        start = [(0, (100, 0))]
        self.assertEqual(cooldown_advances([*start, (40.1, (58, 100))], [40]), [])
        self.assertEqual(cooldown_advances([*start, (40.1, (20, 100))], [40]), [])
        self.assertEqual(cooldown_advances([*start, (92.1, (0.5, 100))], [92]), [(92.1, 7.4)])

    def test_xerath_refund_uses_full_cooldown_on_the_verified_final_shot(self):
        rows = [(10, (0.6, 0)), (10, (35, 35)), (18.6, (16.8, 35))]
        self.assertEqual(
            cooldown_advances(_xerath_cooldown_records(rows, [10]), [18.5]), [(18.6, 9.6)]
        )
        self.assertEqual(cooldown_advances(_xerath_cooldown_records(rows, []), [18.5]), [])
        self.assertEqual(
            cooldown_advances(_xerath_cooldown_records([*rows, (10, None)], [10]), [18.5]), []
        )

    def test_karthus_missing_nominal_at_passive_exit_requires_a_corroborated_cast(self):
        rows = [(365.3405, (163.05914, 0)), (365.9755, (127.13039, 166.66666))]
        deaths = [365.8755]
        passive = [(360.1635, 365.3405)]
        self.assertEqual(
            _karthus_cooldown_advances(rows, deaths, passive, [361.4665]), [(365.9755, 35.29)]
        )
        self.assertEqual(_karthus_cooldown_advances(rows, deaths, passive, [361.2]), [])
        self.assertEqual(_karthus_cooldown_advances(rows, deaths, [], [361.4665]), [])
