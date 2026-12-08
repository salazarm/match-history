import unittest

from match_history.analysis.damage_validation import validate_damage_events


class DamageValidationTests(unittest.TestCase):
    def fixture(self):
        doc = {
            "summary": {
                "durationSeconds": 120,
                "participants": [
                    {"id": 1, "team": 100, "championDamage": 100},
                    {"id": 2, "team": 200, "championDamage": 0},
                ],
            },
            "damage": {"samples": [{"participantId": 1, "time": 60, "cumulativeDamage": 40}]},
        }
        events = [
            {"time": 30, "source": 1, "target": 2, "amount": 40},
            {"time": 90, "source": 1, "target": 2, "amount": 60},
        ]
        return doc, events

    def test_final_and_snapshot_evidence_pass(self):
        d, e = self.fixture()
        self.assertEqual(validate_damage_events(d, e)["status"], "passed")

    def test_same_final_total_with_wrong_timing_fails(self):
        d, e = self.fixture()
        e[0]["time"] = 80
        result = validate_damage_events(d, e)
        self.assertTrue(all(p["matches"] for p in result["participants"]))
        self.assertEqual(result["status"], "failed")

    def test_wrong_source_total_fails(self):
        d, e = self.fixture()
        e[0]["amount"] = 50
        self.assertEqual(validate_damage_events(d, e)["status"], "failed")

    def test_same_timestamp_rounding_requires_matching_timeline(self):
        d, e = self.fixture()
        d["summary"]["participants"][0]["championDamage"] = 8388609
        e[1]["amount"] = 8388608 - 40
        e.extend([{**e[1], "amount": 0.3}, {**e[1], "amount": 0.3}])
        result = validate_damage_events(d, e)
        self.assertEqual(result["status"], "passed")
        self.assertTrue(result["participants"][0]["withinTimestampOrder"])
        d["damage"]["samples"][0]["cumulativeDamage"] = 80
        self.assertEqual(validate_damage_events(d, e)["status"], "failed")
        d["damage"]["samples"][0]["cumulativeDamage"] = 40
        e[2]["time"] += 0.01
        self.assertEqual(validate_damage_events(d, e)["status"], "failed")

    def test_recorded_self_damage_is_preserved(self):
        d, e = self.fixture()
        e[0]["target"] = 1
        self.assertEqual(validate_damage_events(d, e)["status"], "passed")

    def test_counter_accumulation_rounds_after_each_hit(self):
        d, e = self.fixture()
        d["summary"]["participants"][0]["championDamage"] = 16777216
        d["damage"]["samples"] = []
        e[0]["amount"] = 16777216.0
        e[1]["amount"] = 1.0
        self.assertEqual(validate_damage_events(d, e)["status"], "passed")

    def test_unknown_victim_rejected(self):
        d, e = self.fixture()
        e[0]["target"] = 99
        with self.assertRaisesRegex(ValueError, "unknown participant"):
            validate_damage_events(d, e)


if __name__ == "__main__":
    unittest.main()
