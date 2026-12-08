import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from match_history.analysis.augment_stat_bonuses import analyze_stat_bonuses


class StatBonusTests(unittest.TestCase):
    def test_goliath_uses_only_health_samples_with_the_augment(self):
        self.document["summary"].update(mapId=12, participants=[{"id": 1, "champion": "Garen"}])
        acquisitions = self.document["analysis"]["augmentTrackers"]["provenance"][
            "augmentAcquisitions"
        ]
        acquisitions[0]["augmentId"] = 1041
        acquisitions.append({"participantId": 1, "augmentId": 317, "firstObservedAt": 150})
        stats = {
            "snapshots": [
                {"time": time, "players": [{"id": 1, "values": {"healthMax": health}}]}
                for time, health in [(60, 9000), (120, 4050), (180, 9500)]
            ]
        }
        metric = analyze_stat_bonuses(self.document, stats)["players"][0]["metrics"][0]
        self.assertAlmostEqual(metric["value"], 1050)
        self.assertEqual(metric["observedAt"], 120)
        self.assertEqual(metric["sampleCount"], 1)

    def test_juicebox_models_percent_only_during_verified_ownership(self):
        self.document["summary"]["mapId"] = 12
        acquisitions = self.document["analysis"]["augmentTrackers"]["provenance"][
            "augmentAcquisitions"
        ]
        acquisitions[0]["augmentId"] = 2132
        acquisitions.append({"participantId": 1, "augmentId": 317, "firstObservedAt": 150})
        self.stats["snapshots"][-1]["players"][0]["values"]["abilityPower"] = 1200
        metric = analyze_stat_bonuses(self.document, self.stats)["players"][0]["metrics"][0]
        self.assertEqual(
            (round(metric["value"], 2), metric["unit"], metric["sampleCount"]), (7, "percent", 1)
        )

    def setUp(self):
        self.document = {
            "source": {"build": "16.23.841.8428"},
            "summary": {"durationSeconds": 180},
            "analysis": {
                "augmentTrackers": {
                    "provenance": {
                        "augmentAcquisitions": [
                            {"participantId": 1, "augmentId": 1030, "firstObservedAt": 75},
                        ]
                    }
                }
            },
        }
        self.stats = {
            "snapshots": [
                {"time": time, "players": [{"id": 1, "values": {"abilityPower": ap}}]}
                for time, ap in [(60, 1000), (120, 200), (180, 100)]
            ]
        }

    def test_peak_is_sampled_after_acquisition_not_final_or_pregame_max(self):
        result = analyze_stat_bonuses(self.document, self.stats)
        metric = result["players"][0]["metrics"][0]
        self.assertAlmostEqual(metric["value"], 60, places=4)
        self.assertEqual(metric["observedAt"], 120)
        self.assertEqual(metric["sampleCount"], 2)
        self.assertEqual(metric["source"], "calculated-from-recorded-snapshots")

    def test_missing_acquisition_or_stats_never_invents_value(self):
        self.assertEqual(analyze_stat_bonuses(self.document, {})["players"], [])
        d = copy.deepcopy(self.document)
        d["analysis"] = {}
        self.assertEqual(analyze_stat_bonuses(d, self.stats)["players"], [])
        d = copy.deepcopy(self.document)
        d["source"]["build"] = "unknown"
        self.assertEqual(analyze_stat_bonuses(d, self.stats)["players"], [])

    def test_mana_conversion_requires_mana_owner_and_stops_at_pandora(self):
        self.document["summary"].update(mapId=12, participants=[{"id": 1, "champion": "Ryze"}])
        acquisitions = self.document["analysis"]["augmentTrackers"]["provenance"][
            "augmentAcquisitions"
        ]
        acquisitions[0]["augmentId"] = 1056
        acquisitions.append({"participantId": 1, "augmentId": 12317, "firstObservedAt": 150})
        stats = {
            "snapshots": [
                {"time": time, "players": [{"id": 1, "values": {"powerMax": mana}}]}
                for time, mana in [(60, 4000), (120, 2400), (150, 5000), (180, 6000)]
            ]
        }
        metric = analyze_stat_bonuses(self.document, stats)["players"][0]["metrics"][0]
        self.assertEqual(
            (metric["value"], metric["sampleCount"], metric["validBefore"]), (1200, 1, 150)
        )
        self.document["summary"]["participants"][0]["champion"] = "Garen"
        self.assertEqual(analyze_stat_bonuses(self.document, stats)["players"], [])

    def test_zero_is_real_and_other_player_or_nonfinite_values_are_ignored(self):
        self.stats["snapshots"] = [
            {
                "time": 120,
                "players": [
                    {"id": 1, "values": {"abilityPower": 0}},
                    {"id": 2, "values": {"abilityPower": 900}},
                ],
            },
            {"time": 180, "players": [{"id": 1, "values": {"abilityPower": float("nan")}}]},
        ]
        metric = analyze_stat_bonuses(self.document, self.stats)["players"][0]["metrics"][0]
        self.assertEqual(metric["value"], 0)
        self.assertEqual(metric["sampleCount"], 1)

    def test_big_brain_models_capacity_only_during_observed_ownership(self):
        self.document["summary"]["mapId"] = 12
        acquisitions = self.document["analysis"]["augmentTrackers"]["provenance"][
            "augmentAcquisitions"
        ]
        acquisitions[0]["augmentId"] = 1180
        acquisitions.append({"participantId": 1, "augmentId": 317, "firstObservedAt": 150})
        self.stats["snapshots"][-1]["players"][0]["values"]["abilityPower"] = 900
        metric = analyze_stat_bonuses(self.document, self.stats)["players"][0]["metrics"][0]
        self.assertEqual(metric["stat"], "shieldCapacity")
        self.assertEqual(
            (metric["value"], metric["observedAt"], metric["sampleCount"], metric["validBefore"]),
            (600, 120, 1, 150),
        )

    def test_renderer_projection_uses_validated_snapshot_cache(self):
        from match_history.analysis.match_data import match_data
        from tests.test_match_snapshot import document

        doc = document()
        doc["summary"]["durationSeconds"] = 180
        doc["analysis"] = self.document["analysis"]
        stats = {
            **self.stats,
            "schema": "league-advanced-stats/v1",
            "matchId": doc["matchId"],
            "final": [{"id": 1, "values": {}}],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "cache/stats" / (doc["matchId"] + ".json")
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(stats), encoding="utf8")
            with patch(
                "match_history.analysis.match_data.cache_champion_portrait", return_value=None
            ):
                projected = match_data(doc, root)
            self.assertAlmostEqual(
                projected["augmentStatBonuses"]["players"][0]["metrics"][0]["value"], 60, places=4
            )

    def protein(self, observations):
        document = copy.deepcopy(self.document)
        document["summary"]["mapId"] = 12
        document["analysis"]["augmentTrackers"]["provenance"]["augmentAcquisitions"][0][
            "augmentId"
        ] = 1324
        document["analysis"]["nativeAttributes"] = {
            "schema": "league-native-attributes/v1",
            "observations": observations,
        }
        return document

    def test_protein_uses_coherent_post_acquisition_pair_not_independent_maxima(self):
        document = self.protein(
            [
                {
                    "time": time,
                    "participantId": 1,
                    "values": {"bonusArmor": armor, "bonusMagicResistance": resistance},
                }
                for time, armor, resistance in [
                    (60, 1000, 1000),
                    (120, 100, 20),
                    (130, 20, 100),
                    (150, 0, 0),
                ]
            ]
        )
        metric = analyze_stat_bonuses(document, {})["players"][0]["metrics"][0]
        self.assertAlmostEqual(metric["value"], 67, places=4)
        self.assertEqual(metric["unit"], "percent")
        self.assertEqual(metric["source"], "calculated-from-recorded-replay-attributes")
        self.assertEqual(metric["formula"]["kind"], "bonus-defenses")
        self.assertEqual(metric["sampleCount"], 3)

    def test_protein_preserves_negative_actual_stats_and_requires_supported_mode(self):
        document = self.protein(
            [
                {
                    "time": 120,
                    "participantId": 1,
                    "values": {"bonusArmor": -100, "bonusMagicResistance": 0},
                }
            ]
        )
        metric = analyze_stat_bonuses(document, {})["players"][0]["metrics"][0]
        self.assertAlmostEqual(metric["value"], -10, places=4)
        document["summary"]["mapId"] = 30
        self.assertEqual(analyze_stat_bonuses(document, {})["players"], [])

    def test_partial_attribute_rows_never_become_a_fabricated_pair(self):
        document = self.protein(
            [
                {"time": 120, "participantId": 1, "values": {"bonusArmor": 100}},
                {"time": 130, "participantId": 1, "values": {"bonusMagicResistance": 100}},
            ]
        )
        self.assertEqual(analyze_stat_bonuses(document, {})["players"], [])

    def test_protein_shake_not_guessed_from_total_defenses(self):
        self.document["summary"]["mapId"] = 12
        for frame in self.stats["snapshots"]:
            frame["players"][0]["values"].update({"armor": 1000, "magicResist": 1000})
        self.document["analysis"]["augmentTrackers"]["provenance"]["augmentAcquisitions"][0][
            "augmentId"
        ] = 1324
        self.assertEqual(analyze_stat_bonuses(self.document, self.stats)["players"], [])
