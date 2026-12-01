import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import augment_damage


def document(build="16.23.841.8428"):
    return {
        "source": {"build": build},
        "summary": {
            "participants": [
                {"id": 1, "champion": "Ahri", "team": 100},
                {"id": 2, "champion": "Lux", "team": 100},
                {"id": 3, "champion": "Garen", "team": 200},
            ],
            "details": {
                "players": [
                    {"id": 1, "augments": [10, 20]},
                    {"id": 2, "augments": []},
                    {"id": 3, "augments": []},
                ]
            },
        },
        "damage": {"status": "available", "validation": {"status": "passed"}, "events": []},
    }


def profile():
    return {
        "schema": "league-augment-effect-map/v1",
        "builds": ["16.23.841.8428"],
        "mappingMethod": "Explicit test association",
        "metricMeaning": "Associated hits, not incremental damage",
        "effects": {
            "101": [
                {"augmentId": 10, "name": "Augment_Example", "metric": "associated"},
                {"augmentId": 10, "name": "Augment_Example", "metric": "associated"},
            ],
            "202": [
                {"augmentId": 10, "name": "Augment_Shared"},
                {"augmentId": 20, "name": "Augment_Shared"},
            ],
        },
        "blockedChampionHashes": {},
    }


class AugmentDamageTests(unittest.TestCase):
    def analyze(self, data, effect_profile=None):
        with patch.object(augment_damage, "PROFILE", effect_profile or profile()):
            return augment_damage.analyze_augment_damage(data)

    def test_reference_duplicates_do_not_double_count_but_real_duplicate_hits_remain(self):
        data = document()
        event = {"source": 1, "target": 3, "time": 2, "effectHash": 101, "amount": 12.5}
        data["damage"]["events"] = [event, copy.deepcopy(event)]
        result = self.analyze(data)
        row = result["players"][0]["augments"][0]
        self.assertEqual(row["damage"], 25)
        self.assertEqual(row["instances"], 2)
        self.assertEqual(row["metric"], "associated")
        self.assertEqual(row["method"], "reconstructed")
        self.assertEqual(result["scope"], "enemy-champions")
        self.assertEqual(result["status"], "partial")

    def test_unmapped_unobserved_and_unsupported_are_not_claimed_zero(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"].append(30)
        result = self.analyze(data)
        self.assertEqual(
            [row["status"] for row in result["players"][0]["augments"]],
            ["not-observed", "not-observed", "unmapped"],
        )
        self.assertTrue(all(row["damage"] is None for row in result["players"][0]["augments"]))
        result = self.analyze(document("16.24.1.1"))
        self.assertEqual(result["status"], "unavailable")
        self.assertTrue(
            all(
                row["status"] == "unsupported-build" and row["damage"] is None
                for row in result["players"][0]["augments"]
            )
        )

    def test_friendly_unselected_ambiguous_and_champion_hash_collisions_are_excluded(self):
        data = document()
        data["damage"]["events"] = [
            {"source": 1, "target": 2, "effectHash": 101, "amount": 100},
            {"source": 2, "target": 3, "effectHash": 101, "amount": 100},
            {"source": 1, "target": 3, "effectHash": 202, "amount": 100},
            {"source": 1, "target": 3, "effectHash": 303, "amount": 100},
        ]
        effects = profile()
        effects["effects"]["303"] = [{"augmentId": 10, "name": "Augment_Collision"}]
        effects["blockedChampionHashes"]["303"] = ["Ahri"]
        result = self.analyze(data, effects)
        self.assertTrue(
            all(
                row["damage"] is None and row["instances"] == 0
                for player in result["players"]
                for row in player["augments"]
            )
        )

    def test_shared_item_aura_is_not_attributed_to_icathias_fall(self):
        data = document()
        data["summary"]["details"]["players"][0]["augments"] = [1361]
        data["damage"]["events"] = [
            {"source": 1, "target": 3, "effectHash": 76827873, "amount": 100}
        ]
        result = augment_damage.analyze_augment_damage(data)
        row = result["players"][0]["augments"][0]
        self.assertIsNone(row["damage"])
        self.assertNotIn("76827873", augment_damage.PROFILE["effects"])
        self.assertTrue(
            any(row["name"] == "Item3068Aura" for row in augment_damage.PROFILE["rejectedEffects"])
        )

    def test_unverified_event_stream_does_not_publish_associations(self):
        data = document()
        data["damage"]["validation"]["status"] = "failed"
        data["damage"]["events"] = [{"source": 1, "target": 3, "effectHash": 101, "amount": 100}]
        result = self.analyze(data)
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["players"][0]["augments"][0]["damage"])

    def test_real_cache_event_audit_uses_only_existing_enemy_hits(self):
        root = Path(os.environ.get("MATCH_HISTORY_AUDIT_ROOT", Path(__file__).parent))
        index_path = root / "cache/index.json"
        if not index_path.exists():
            self.skipTest("No personal cache is bundled in source releases")
        index = json.loads(index_path.read_text(encoding="utf-8"))
        match = next(
            (
                row
                for row in index["matches"]
                if row.get("build") in augment_damage.PROFILE["builds"]
                and row.get("damageInstancesReady")
            ),
            None,
        )
        if not match:
            self.skipTest("No supported decoded match in this cache")
        raw = json.loads((root / match["documentHref"]).read_text(encoding="utf-8"))
        result = augment_damage.analyze_augment_damage(raw)
        people = {person["id"]: person for person in raw["summary"]["participants"]}
        for player in result["players"]:
            for row in player["augments"]:
                if row["damage"] is None:
                    continue
                hashes = set(row["effectHashes"])
                hits = [
                    event
                    for event in raw["damage"]["events"]
                    if event["source"] == player["participantId"]
                    and event.get("effectHash") in hashes
                    and event["amount"] > 0
                    and people[event["source"]]["team"] != people[event["target"]]["team"]
                ]
                self.assertEqual(row["instances"], len(hits))
                self.assertAlmostEqual(
                    row["damage"], sum(event["amount"] for event in hits), places=6
                )
                self.assertEqual(row["metric"], "associated")
