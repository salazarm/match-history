import copy
import unittest
import urllib.request

from match_history.storage.backend import SafeRedirect, normalize_timeline


def fixture():
    people = [
        {
            "id": 1,
            "champion": "Anivia",
            "summonerName": "One",
            "team": 100,
            "kills": 1,
            "deaths": 0,
            "assists": 0,
            "championDamage": 500,
            "win": True,
        },
        {
            "id": 2,
            "champion": "Kayn",
            "summonerName": "Two",
            "team": 200,
            "kills": 0,
            "deaths": 1,
            "assists": 0,
            "championDamage": 200,
            "win": False,
        },
    ]
    doc = {
        "schema": "league-match/v1",
        "matchId": "NA1_123",
        "source": {},
        "summary": {"durationSeconds": 60, "participants": people},
        "damage": {"status": "unavailable", "events": []},
        "eliminations": {"status": "unavailable", "events": []},
        "progression": {"status": "unavailable", "events": []},
    }
    frames = []
    for at, a, b in [(0, 0, 0), (60300, 500, 200)]:
        frames.append(
            {
                "timestamp": at,
                "participantFrames": {
                    "1": {"damageStats": {"totalDamageDoneToChampions": a}, "level": 3},
                    "2": {"damageStats": {"totalDamageDoneToChampions": b}, "level": 3},
                },
                "events": [],
            }
        )
    frames[1]["events"] = [
        {
            "type": "CHAMPION_KILL",
            "timestamp": 30000,
            "killerId": 1,
            "victimId": 2,
            "assistingParticipantIds": [],
        }
    ]
    timeline = {
        "gameId": 123,
        "participants": [{"participantId": 1}, {"participantId": 2}],
        "frameInterval": 60000,
        "frames": frames,
    }
    return doc, timeline


class BackendTests(unittest.TestCase):
    def test_timeline_enrichment_preserves_recorded_augment_counters(self):
        doc, timeline = fixture()
        recorded = {
            "schema": "league-augment-trackers/v1",
            "players": [
                {
                    "participantId": 1,
                    "augments": [{"augmentId": 1048, "metrics": [{"value": 12388}]}],
                }
            ],
        }
        doc["analysis"] = {"augmentTrackers": copy.deepcopy(recorded)}
        self.assertEqual(normalize_timeline(doc, timeline)["analysis"]["augmentTrackers"], recorded)

    def test_kill_positions_match_exact_events_and_reject_invalid_coordinates(self):
        doc, timeline = fixture()
        event = timeline["frames"][1]["events"][0]
        event["position"] = {"x": 5500, "y": 6200}
        result = normalize_timeline(doc, timeline)
        self.assertEqual(result["eliminations"]["events"][0]["position"], {"x": 5500, "y": 6200})
        event["position"]["x"] = float("nan")
        result = normalize_timeline(doc, timeline)
        self.assertNotIn("position", result["eliminations"]["events"][0])

    def test_samples_are_not_invented_damage_events(self):
        doc, timeline = fixture()
        result = normalize_timeline(doc, timeline)
        self.assertEqual(result["damage"]["events"], [])
        self.assertEqual(result["damage"]["representation"], "samples")
        self.assertEqual(len(result["damage"]["samples"]), 4)
        self.assertEqual(result["summary"]["durationSeconds"], 60.3)
        self.assertEqual(
            {
                k: result["eliminations"]["events"][0][k]
                for k in ["time", "killer", "victim", "assists"]
            },
            {"time": 30, "killer": 1, "victim": 2, "assists": []},
        )
        self.assertEqual(doc["damage"]["status"], "unavailable")

    def test_preserves_victim_damage_without_claiming_lifetime_coverage(self):
        doc, timeline = fixture()
        entry = {"participantId": 1, "physicalDamage": 120, "magicDamage": 30, "trueDamage": 0}
        timeline["frames"][1]["events"][0]["victimDamageReceived"] = [entry]
        result = normalize_timeline(doc, timeline)
        kill = result["eliminations"]["events"][0]
        self.assertEqual(kill["damageReceived"], [entry])
        self.assertEqual(kill["damageContributionScope"], "death-recap")
        entry["physicalDamage"] = 999
        self.assertEqual(kill["damageReceived"][0]["physicalDamage"], 120)

    def test_wrong_damage_total_is_rejected(self):
        doc, timeline = fixture()
        timeline["frames"][1]["participantFrames"]["1"]["damageStats"][
            "totalDamageDoneToChampions"
        ] = 501
        with self.assertRaisesRegex(ValueError, "damage totals differ"):
            normalize_timeline(doc, timeline)

    def test_kda_discrepancy_keeps_verified_damage_and_flags_eliminations(self):
        doc, timeline = fixture()
        timeline["frames"][1]["events"][0]["assistingParticipantIds"] = [2]
        result = normalize_timeline(doc, timeline)
        self.assertEqual(result["damage"]["status"], "available")
        self.assertEqual(result["eliminations"]["status"], "partial")
        self.assertFalse(result["eliminations"]["validation"]["kdaVerified"])
        self.assertEqual(
            result["eliminations"]["validation"]["participants"][1]["observed"], [0, 1, 1]
        )

    def test_verified_event_data_keeps_its_resolution(self):
        doc, timeline = fixture()
        doc["damage"] = {
            "status": "available",
            "events": [{"time": 20, "source": 1, "target": 2, "amount": 500, "kind": 0}],
        }
        result = normalize_timeline(doc, timeline)
        self.assertEqual(result["damage"]["events"], doc["damage"]["events"])
        self.assertNotEqual(result["damage"].get("representation"), "samples")

    def test_cross_host_redirect_removes_bearer(self):
        request = urllib.request.Request(
            "https://usw.pp.riotgames.com/match",
            headers={"Authorization": "Bearer test-only", "User-Agent": "test"},
        )
        follow = SafeRedirect().redirect_request(
            request,
            None,
            302,
            "Found",
            {},
            "https://s3.us-west-2.amazonaws.com/lol-match/file?signature=test",
        )
        self.assertIsNone(follow.get_header("Authorization"))
        self.assertEqual(follow.get_header("User-agent"), "test")


if __name__ == "__main__":
    unittest.main()
