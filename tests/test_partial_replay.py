import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from match_history.analysis.decoder_lab import artifact, report
from match_history.maintenance import import_current_damage as importer
from match_history.replay.damage_current import _publish_damage

BUILD = "16.24.846.9498"


def publish(amount, other=1572):
    doc = {
        "matchId": "NA1_1",
        "source": {"build": BUILD},
        "analysis": {},
        "damage": {},
        "summary": {
            "durationSeconds": 120,
            "selfParticipantId": 1,
            "details": {"players": [{"id": 1, "items": [6653]}]},
            "participants": [
                {"id": 1, "champion": "Swain", "championDamage": 1572},
                {"id": 2, "champion": "Karthus", "championDamage": 44400},
            ],
        },
    }
    events = [
        {"time": 20, "source": 1, "target": 2, "amount": other, "relation": "enemy"},
        {"time": 21, "source": 2, "target": 1, "amount": amount, "relation": "enemy"},
    ]
    with (
        patch("match_history.analysis.spikes.analyze_spikes", return_value=[]),
        patch("match_history.analysis.ks.analyze_ks", return_value={}),
    ):
        return _publish_damage(doc, events, "one", BUILD)


class PartialReplayTests(unittest.TestCase):
    def test_small_gap_keeps_events_without_certifying_partial_total(self):
        doc = publish(44183.1, 1572.18)
        damage = doc["damage"]
        self.assertEqual(damage["status"], "partial")
        self.assertEqual(damage["validation"]["status"], "failed")
        self.assertEqual(damage["validation"]["partialParticipants"], [2])
        self.assertEqual(len(damage["events"]), 2)
        result = report([artifact(doc, {})], {"answers": {"NA1_1/1/burn-6653": 1572}})
        self.assertIn("unclassified", result["questions"][0]["check"])
        self.assertEqual(result["items"], [])
        self.assertEqual(publish(44400)["damage"]["status"], "available")

    def test_large_excess_multiple_or_invalid_gaps_still_rejected(self):
        for amount, other in [(43956, 1572), (44401, 1572), (44183, 1571), (-1, 1572)]:
            with self.assertRaises(ValueError):
                publish(amount, other)

    def test_unchanged_failure_yields_worker_slot_until_explicit_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "cache").mkdir()
            games = []
            for i in [2, 1]:
                mid = f"NA1_{i}"
                games.append(
                    {
                        "matchId": mid,
                        "documentHref": mid + ".json",
                        "build": BUILD,
                        "summary": {"playedAt": str(i)},
                    }
                )
                (root / (mid + ".json")).write_text('{"source":{}}')
                (root / f"NA1-{i}.rofl").write_bytes(b"test")
            (root / "cache/index.json").write_text(json.dumps({"matches": games}))
            with (
                patch.object(importer, "HERE", root),
                patch.object(importer, "decode_damage", side_effect=ValueError("failed")),
            ):

                def run(retry=0):
                    return importer.run(
                        limit=1,
                        verbose=False,
                        replay_dirs=[root],
                        requested_at=lambda mid: retry if mid == "NA1_2" else 0,
                    )

                self.assertEqual(len(run()["unverified"]), 1)
                self.assertEqual(len(run()["unverified"]), 2)
                with (
                    patch.object(importer, "decode_damage", return_value={}),
                    patch.object(importer, "publish_match"),
                ):
                    self.assertEqual(run()["imported"], [])
                    self.assertEqual(run(10)["imported"], ["NA1_2"])
