"""Observe 16.24 projectile evidence through the cast outcomes the app publishes."""

import unittest

from match_history.replay.projectiles_16_24 import (
    COLLISION,
    COMPLETE,
    CREATE,
    apply_ardent_flights,
    apply_bandage_flights,
)

BANDAGE = bytes.fromhex("1d2934893c41")
ARDENT = bytes.fromhex("8e9292f2f275")


class ProjectileOutcomeTests(unittest.TestCase):
    def test_bandage_completion_counts_as_a_miss_for_the_linked_projectile(self):
        cast = {"ability": "Bandage Toss", "time": 1.0, "participantId": 1}
        launch = 1 + 8 / 30
        end = launch + 17 / 30
        packets = [
            (CREATE, launch, 11, BANDAGE),
            (COMPLETE, end, 11, b"\x04"),
            (COLLISION, end, 12, b""),
        ]
        apply_bandage_flights([cast], [], packets, 20, unit_hits={})
        self.assertEqual(cast["outcome"], "missed")
        self.assertAlmostEqual(cast["projectileFlightSeconds"], 17 / 30)

    def test_bandage_collision_needs_same_caster_unit_damage(self):
        launch = 1 + 8 / 30
        impact = launch + 0.2
        tick = round(impact * 30)
        packets = [(CREATE, launch, 11, BANDAGE), (COLLISION, impact, 11, b"")]
        for caster, expected in ((1, "non-champion"), (2, None)):
            with self.subTest(caster=caster):
                cast = {"ability": "Bandage Toss", "time": 1.0, "participantId": 1}
                apply_bandage_flights([cast], [], packets, 20, unit_hits={(caster, tick): {99}})
                self.assertEqual(cast.get("outcome"), expected)

    def test_ardent_blast_can_hit_at_full_range(self):
        cast = {"ability": "Ardent Blaze", "time": 1.0, "participantId": 1}
        launch = 1 + 8 / 30
        end = launch + 17 / 30
        packets = [(CREATE, launch, 11, ARDENT), (COMPLETE, end, 11, b"\x04")]
        apply_ardent_flights([cast], [], packets)
        self.assertNotIn("outcome", cast)
        self.assertNotIn("hitEventIndices", cast)
        damage = [{"source": 1, "time": end, "effectName": "LucianW"}]
        apply_ardent_flights([cast], damage, packets)
        self.assertEqual(cast["hitEventIndices"], [0])
        self.assertAlmostEqual(cast["projectileFlightSeconds"], 17 / 30)
