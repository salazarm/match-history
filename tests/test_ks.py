import unittest

from match_history.analysis.ks import analyze_ks


def fixture():
    return {
        "summary": {
            "participants": [
                {"id": 1, "team": 100, "deaths": 0},
                {"id": 2, "team": 100, "deaths": 0},
                {"id": 3, "team": 200, "deaths": 2},
            ]
        },
        "damage": {
            "status": "available",
            "validation": {"status": "passed"},
            "events": [
                {"time": 10, "source": 1, "target": 3, "amount": 900},
                {"time": 20, "source": 2, "target": 3, "amount": 100},
                {"time": 30, "source": 2, "target": 3, "amount": 1000},
            ],
        },
        "eliminations": {
            "status": "available",
            "events": [
                {"time": 20, "killer": 2, "victim": 3},
                {"time": 30, "killer": 2, "victim": 3},
            ],
        },
    }


class KsTests(unittest.TestCase):
    def test_verified_zero_elimination_game_has_known_zero_without_damage_attribution(self):
        d = fixture()
        d["damage"] = {"status": "available", "representation": "samples", "events": []}
        d["eliminations"] = {
            "status": "available",
            "events": [],
            "validation": {"status": "passed"},
        }
        for p in d["summary"]["participants"]:
            p.update(kills=0, deaths=0)
        r = analyze_ks(d)
        self.assertEqual(r["status"], "available")
        self.assertEqual(r["evidence"], "no-eliminations")
        self.assertTrue(all(p["ks"] == 0 and p["assessedKills"] == 0 for p in r["players"]))

    def test_missing_death_boundaries_cannot_merge_victim_lives(self):
        d = fixture()
        d["eliminations"]["events"].pop(0)
        r = analyze_ks(d)
        self.assertEqual(r["status"], "unavailable")
        self.assertEqual(r["events"], [])

    def test_partial_elimination_timeline_cannot_claim_complete_ks(self):
        d = fixture()
        d["eliminations"]["status"] = "partial"
        r = analyze_ks(d)
        self.assertEqual(r["status"], "unavailable")

    def test_life_resets_and_threshold_includes_boundary(self):
        r = analyze_ks(fixture())
        self.assertEqual([e["classification"] for e in r["events"]], ["ks", "not-ks"])
        self.assertEqual(r["events"][0]["killerShare"], 0.1)
        self.assertEqual(r["players"][1]["ks"], 1)

    def test_submillisecond_fatal_damage_belongs_to_dying_life(self):
        d = fixture()
        d["damage"]["events"][1]["time"] = 20.0008
        r = analyze_ks(d)
        self.assertEqual(r["events"][0]["killerDamage"], 100)
        self.assertEqual(r["events"][1]["killerDamage"], 1000)

    def test_environmental_execution_is_not_missing_ks_evidence(self):
        d = fixture()
        d["eliminations"]["events"][0]["killer"] = None
        r = analyze_ks(d)
        self.assertEqual(r["events"][0]["classification"], "not-applicable")
        self.assertEqual(r["status"], "available")

    def test_self_damage_does_not_change_opposing_contribution(self):
        d = fixture()
        d["damage"]["events"].append({"time": 19, "source": 3, "target": 3, "amount": 9000})
        r = analyze_ks(d)
        self.assertEqual(r["events"][0]["killerShare"], 0.1)

    def test_zero_amount_notifications_are_not_contributions(self):
        d = fixture()
        d["damage"]["events"] = [{"time": 19, "source": 1, "target": 3, "amount": 0}]
        r = analyze_ks(d)
        self.assertEqual(r["events"][0]["contributions"], [])
        self.assertEqual(r["events"][0]["classification"], "not-applicable")

    def test_zero_damage_credited_killer_has_zero_share(self):
        d = fixture()
        d["damage"]["events"] = d["damage"]["events"][:1]
        r = analyze_ks(d)
        self.assertEqual(r["events"][0]["classification"], "ks")
        self.assertEqual(r["events"][0]["killerShare"], 0)

    def test_minute_totals_are_unavailable_not_zero(self):
        d = fixture()
        d["damage"]["representation"] = "samples"
        r = analyze_ks(d)
        self.assertEqual(r["status"], "unavailable")
        self.assertEqual(r["players"], [])

    def test_threshold_changes_classification(self):
        self.assertEqual(analyze_ks(fixture(), 0.09)["events"][0]["classification"], "not-ks")

    def test_solo_kill_is_not_ks(self):
        d = fixture()
        d["damage"]["events"] = [d["damage"]["events"][1]]
        self.assertEqual(analyze_ks(d)["events"][0]["classification"], "not-ks")


if __name__ == "__main__":
    unittest.main()
