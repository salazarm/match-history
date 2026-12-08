import unittest

from match_history.analysis.advanced_stats import normalize_stats


class AdvancedStatsTests(unittest.TestCase):
    def fixture(self):
        return (
            {
                "gameId": 1,
                "mapId": 12,
                "participants": [
                    {
                        "participantId": 1,
                        "summonerId": 999,
                        "goldEarned": 1500,
                        "totalHeal": 27,
                        "riotIdGameName": "Private name",
                    }
                ],
            },
            {
                "gameId": 1,
                "participants": [{"participantId": 1}],
                "frames": [
                    {
                        "timestamp": 60321,
                        "participantFrames": {
                            "1": {
                                "level": 4,
                                "currentGold": 100,
                                "damageStats": {"physicalDamageDoneToChampions": 500},
                                "championStats": {"armor": 55},
                                "timeEnemySpentControlled": 48000,
                            }
                        },
                    }
                ],
            },
        )

    def test_preserves_observation_times_and_units_without_identity_data(self):
        summary, timeline = self.fixture()
        result = normalize_stats("NA1_1", summary, timeline)
        self.assertEqual(result["snapshots"][0]["time"], 60.321)
        values = result["snapshots"][0]["players"][0]["values"]
        self.assertEqual(values["physicalDamageDoneToChampions"], 500)
        self.assertEqual(values["totalTimeCCDealt"], 48)
        self.assertEqual(values["armor"], 55)
        self.assertNotIn("summonerId", result["final"][0]["values"])
        self.assertNotIn("riotIdGameName", result["final"][0]["values"])
        self.assertEqual(result["final"][0]["values"]["totalHeal"], 27)

    def test_rejects_other_matches_and_participant_maps(self):
        summary, timeline = self.fixture()
        with self.assertRaises(ValueError):
            normalize_stats("NA1_2", summary, timeline)
        timeline["participants"] = [{"participantId": 2}]
        with self.assertRaises(ValueError):
            normalize_stats("NA1_1", summary, timeline)


if __name__ == "__main__":
    unittest.main()
