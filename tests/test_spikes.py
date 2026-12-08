import copy
import unittest

from match_history.analysis.spikes import analyze_spikes


def match(events, *, damage_status="available"):
    return {
        "schema": "league-match/v1",
        "summary": {
            "durationSeconds": 240,
            "participants": [{"id": 1, "team": 100}, {"id": 2, "team": 200}],
        },
        "damage": {
            "status": damage_status,
            "events": [
                {"time": time, "source": 1, "target": 2, "amount": amount, "kind": None}
                for time, amount in events
            ],
        },
        "eliminations": {"status": "available", "events": []},
        "progression": {"status": "unavailable", "events": []},
    }


class SpikeBehaviorTests(unittest.TestCase):
    def test_self_and_allied_damage_do_not_create_opponent_power_spikes(self):
        document = match([(100, 800), (101, 800)])
        document["summary"]["participants"].append({"id": 3, "team": 100})
        for target in (1, 3):
            document["damage"]["events"].extend(
                [
                    {"time": 180, "source": 1, "target": target, "amount": 9000},
                    {"time": 181, "source": 1, "target": target, "amount": 9000},
                ]
            )
        findings = analyze_spikes(document)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["damage"], 1600)
        self.assertEqual(findings[0]["shareOfPlayerDamage"], 1)

    def test_decoded_damage_retains_prior_purchases_for_spike_context(self):
        document = match([(100, 800), (101, 800)])
        purchase = {"participantId": 1, "time": 80, "itemId": 3006}
        document["progression"]["purchases"] = [
            purchase,
            {"participantId": 2, "time": 80, "itemId": 1001},
            {"participantId": 1, "time": 100, "itemId": 1001},
        ]
        self.assertEqual(analyze_spikes(document)[0]["recentPurchases"], [purchase])

    def test_isolated_burst_is_one_finding_with_real_damage_and_kills(self):
        document = match([(t, 10) for t in range(1, 85)] + [(100, 600), (101, 700), (102, 800)])
        document["eliminations"]["events"] = [{"time": 102, "killer": 1, "victim": 2}]
        original = copy.deepcopy(document)
        findings = analyze_spikes(document)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual((finding["participantId"], finding["damage"]), (1, 2100))
        self.assertEqual(finding["dps"], 140)
        self.assertEqual(finding["eliminations"], 1)
        self.assertEqual(finding["eliminationEvents"], document["eliminations"]["events"])
        self.assertGreater(finding["ratio"], 10)
        self.assertEqual(document, original)

    def test_flat_damage_is_not_a_spike(self):
        document = match([(t, 100) for t in range(1, 241)])
        self.assertEqual(analyze_spikes(document), [])

    def test_unavailable_progression_is_explicit(self):
        findings = analyze_spikes(match([(100, 800), (101, 800)]))
        self.assertEqual(len(findings), 1)
        self.assertIsNone(findings[0]["ratio"])
        self.assertEqual(
            findings[0]["progression"],
            {
                "status": "unavailable",
                "level": None,
                "levelObservedAt": None,
                "items": None,
                "itemsObservedAt": None,
            },
        )

    def test_context_uses_latest_prior_observations_for_each_field(self):
        document = match([(100, 800), (101, 800)])
        document["progression"] = {
            "status": "partial",
            "events": [
                {"time": 40, "participantId": 1, "level": 5, "items": [1001]},
                {"time": 80, "participantId": 1, "level": 7},
                {"time": 85, "participantId": 2, "level": 10, "items": [3006]},
                {"time": 95, "participantId": 1, "level": 8, "items": [3006]},
            ],
        }
        finding = analyze_spikes(document)[0]
        self.assertEqual(finding["start"], 86)
        self.assertEqual(
            finding["progression"],
            {
                "status": "observed",
                "level": 7,
                "levelObservedAt": 80,
                "items": [1001],
                "itemsObservedAt": 40,
            },
        )

    def test_sparse_or_unavailable_damage_does_not_make_findings(self):
        self.assertEqual(analyze_spikes(match([(100, 2000)])), [])
        self.assertEqual(analyze_spikes(match([(100, 20), (101, 20)])), [])
        self.assertEqual(
            analyze_spikes(match([(100, 800), (101, 800)], damage_status="unavailable")), []
        )
        self.assertEqual(analyze_spikes(match([])), [])

    def test_missing_elimination_data_is_not_reported_as_zero_kills(self):
        document = match([(100, 800), (101, 800)], damage_status="partial")
        document["eliminations"] = {"status": "unavailable", "events": []}
        finding = analyze_spikes(document)[0]
        self.assertIsNone(finding["eliminations"])
        self.assertEqual(finding["eliminationStatus"], "unavailable")
        self.assertEqual(finding["damageStatus"], "partial")

    def test_window_and_output_limits_are_configurable(self):
        document = match([(100, 800), (101, 800), (180, 1500), (181, 1500)])
        finding = analyze_spikes(document, window_seconds=10, max_findings=1)[0]
        self.assertEqual((finding["start"], finding["end"], finding["damage"]), (171, 181, 3000))
        self.assertEqual(finding["dps"], 300)


if __name__ == "__main__":
    unittest.main()
