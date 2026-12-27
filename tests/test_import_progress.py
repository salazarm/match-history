import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from queue import Empty
from types import SimpleNamespace
from unittest.mock import patch

from match_history.replay.damage_current import SUPPORTED_BUILDS
from match_history.storage.import_requests import ImportRequests
from match_history.storage.match_updates import subscribe


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "cache/manual-imports.json"
        self.requests = ImportRequests(self.path)
        self.acquirer = SimpleNamespace(state={"matches": {}}, _existing=lambda identity: False)
        self.row = {
            "matchId": "NA1_1",
            "build": next(iter(SUPPORTED_BUILDS)),
            "summary": {"durationSeconds": 1200},
            "damageInstancesReady": False,
        }
        self.index = {"matches": [self.row]}
        with patch("match_history.storage.import_requests.time.time", return_value=100):
            self.requests.enqueue("NA1_1")

    def report(self, now):
        with patch("match_history.storage.import_requests.time.time", return_value=now):
            return self.requests.report(self.index, self.acquirer)["matches"]["NA1_1"]

    def test_automatic_progress_does_not_become_a_manual_request(self):
        self.row["matchId"] = "NA1_2"
        self.requests.track_automatic(["NA1_2"])
        self.acquirer.state["active"] = {"matchId": "NA1_2", "downloadProgress": 42}
        progress = self.requests.report(self.index, self.acquirer)["matches"]["NA1_2"]
        self.assertEqual(progress["downloadProgress"], 42)
        self.assertEqual(self.requests.ids(), {"NA1_1"})
        self.requests.mark_errors([{"matchId": "NA1_2", "reason": "validation failed"}])
        self.assertEqual(
            self.requests.report(self.index, self.acquirer)["matches"]["NA1_2"]["status"], "failed"
        )
        self.requests.enqueue("NA1_2")
        self.assertIn("NA1_2", self.requests.ids())

    def test_limit_shows_local_retry_time_and_keeps_local_analysis_running(self):
        self.acquirer.state["quotaUntil"] = "2099-01-01T00:00:00+00:00"
        result = self.report(120)
        self.assertEqual(result["status"], "waiting")
        self.assertIn("League replay limit reached. Retrying", result["message"])
        self.assertIn(
            datetime.fromisoformat(self.acquirer.state["quotaUntil"])
            .astimezone()
            .strftime("%H:%M"),
            result["message"],
        )
        self.acquirer._existing = lambda identity: True
        self.assertEqual(self.report(130)["status"], "analyzing")

    def test_measured_download_progress_gives_remaining_and_wait_does_not(self):
        self.acquirer.state["active"] = {
            "matchId": "NA1_1",
            "startedAt": datetime.fromtimestamp(100, UTC).isoformat(),
            "downloadProgress": 25,
        }
        value = self.report(110)
        self.assertEqual(value["elapsedSeconds"], 10)
        self.assertEqual(value["stageElapsedSeconds"], 10)
        self.assertEqual(value["estimatedRemainingSeconds"], 30)
        self.assertEqual(value["estimateSource"], "download-progress")
        self.acquirer.state["active"] = None
        with patch(
            "match_history.storage.import_requests.league_lockfile",
            return_value=Path(self.folder.name) / "missing",
        ):
            value = self.report(120)
        self.assertEqual(value["status"], "waiting")
        self.assertIsNone(value["estimatedRemainingSeconds"])
        self.assertEqual(value["elapsedSeconds"], 20)

    def test_queue_survives_sync_restart_and_quota(self):
        self.index["matches"].extend([{**self.row, "matchId": key} for key in ["NA1_2", "NA1_3"]])
        self.requests.track_automatic(["NA1_2", "NA1_3"])
        self.acquirer.state["quotaUntil"] = "2099-01-01T00:00:00+00:00"

        def change(action, key="NA1_3"):
            self.requests.manage(self.index, self.acquirer, {"action": action, "matchId": key})

        def pending():
            return [row["matchId"] for row in self.requests.scheduled(self.index["matches"])]

        change("first")
        self.assertEqual(pending(), ["NA1_3", "NA1_1", "NA1_2"])
        change("down")
        self.assertEqual(pending(), ["NA1_1", "NA1_3", "NA1_2"])
        change("up")
        change("pause", "NA1_1")
        change("cancel", "NA1_2")
        change("pauseAll")
        self.requests = ImportRequests(self.path)
        self.requests.track_automatic(["NA1_2", "NA1_3"])
        self.assertEqual(pending(), [])
        change("resumeAll")
        self.assertEqual(pending(), ["NA1_3"])
        report = self.requests.report(self.index, self.acquirer)
        self.assertEqual(report["queue"]["held"], ["NA1_1"])
        self.assertEqual(report["queue"]["ids"], ["NA1_3", "NA1_1"])
        self.assertTrue(report["replayAllowance"]["limited"])
        change("undo", "NA1_2")
        change("resume", "NA1_1")
        self.assertEqual(pending(), ["NA1_3", "NA1_1", "NA1_2"])
        change("cancel", "NA1_2")
        self.requests.enqueue("NA1_2")
        self.assertIn("NA1_2", pending())
        self.acquirer.state["active"] = {"matchId": "NA1_3"}
        with self.assertRaises(ValueError):
            change("cancel")

    def test_daily_allowance_counts_only_completed_downloads_today(self):
        self.acquirer.state["matches"] = {
            "a": {"status": "downloaded", "observedAt": datetime.now(UTC).isoformat()},
            "b": {"status": "downloaded", "observedAt": "2020-01-01T00:00:00+00:00"},
            "c": {"status": "unavailable", "observedAt": datetime.now(UTC).isoformat()},
        }

        def allowance():
            return self.requests.report(self.index, self.acquirer)["replayAllowance"]

        self.assertEqual(allowance(), {"remaining": 49, "limited": False})
        self.acquirer.state["quotaUntil"] = "2099-01-01T00:00:00+00:00"
        self.assertEqual(allowance(), {"remaining": 0, "limited": True})

    def test_analysis_median_survives_restart_and_unchanged_report_does_not_write(self):
        self.acquirer._existing = lambda identity: True
        value = self.report(100)
        self.assertEqual(value["status"], "analyzing")
        self.assertIsNone(value["estimatedRemainingSeconds"])
        self.report(110)
        self.row["damageInstancesReady"] = True
        value = self.report(120)
        self.assertEqual(value["elapsedSeconds"], 20)
        self.assertEqual(self.requests.timings["analyzing"][0]["seconds"], 20)
        self.assertEqual(self.report(130)["elapsedSeconds"], 20)
        restored = ImportRequests(self.path)
        self.assertEqual(restored.timings, self.requests.timings)
        self.row["damageInstancesReady"] = False
        with patch("match_history.storage.import_requests.time.time", return_value=140):
            self.requests.enqueue("NA1_1")
        self.report(140)
        with patch("match_history.storage.import_requests._atomic_json") as write:
            value = self.report(145)
            write.assert_not_called()
        self.assertEqual(value["estimatedRemainingSeconds"], 15)
        value = self.report(165)
        self.assertIsNone(value["estimatedRemainingSeconds"])
        self.assertEqual(value["estimateLabel"], "Taking longer than usual")

    def test_stage_notifications_only_on_change_and_bounded_timing_history(self):
        self.acquirer._existing = lambda identity: True
        key = self.path.parent / "matches/NA1_1.json"
        with subscribe(key) as updates:
            self.report(100)
            self.assertTrue(updates.get_nowait())
            self.report(101)
            with self.assertRaises(Empty):
                updates.get_nowait()
        self.requests.timings["analyzing"] = [{"seconds": 10}] * 30
        self.row["damageInstancesReady"] = True
        self.report(110)
        self.assertEqual(len(self.requests.timings["analyzing"]), 30)

    def test_restart_gap_does_not_become_a_duration_sample(self):
        self.acquirer._existing = lambda identity: True
        self.report(100)
        self.row["damageInstancesReady"] = True
        self.report(10000)
        self.assertEqual(self.requests.timings, {})

    def test_published_analysis_is_ready_before_history_index_catches_up(self):
        self.acquirer._existing = lambda identity: True
        self.assertEqual(self.report(100)["status"], "analyzing")
        cache = self.path.parent / "matches/NA1_1.json"
        cache.parent.mkdir()
        cache.write_text(
            json.dumps(
                {
                    "schema": "league-match/v1",
                    "matchId": "NA1_1",
                    "damage": {"status": "available", "events": [[1, 1, 2, 5]]},
                }
            )
        )
        self.assertFalse(self.row["damageInstancesReady"])
        with subscribe(cache) as updates:
            value = self.report(110)
            self.assertEqual(value["status"], "ready")
            self.assertTrue(updates.get_nowait())
            self.assertEqual(self.requests.timings["analyzing"][0]["seconds"], 10)
        with patch(
            "match_history.storage.import_requests._read_json",
            side_effect=AssertionError("Unchanged cache must not be decoded again"),
        ):
            self.assertEqual(self.report(115)["status"], "ready")

    def test_summary_cache_does_not_claim_analysis_ready(self):
        self.acquirer._existing = lambda identity: True
        cache = self.path.parent / "matches/NA1_1.json"
        cache.parent.mkdir()
        cache.write_text(
            json.dumps(
                {
                    "schema": "league-match/v1",
                    "matchId": "NA1_1",
                    "damage": {"status": "unavailable", "events": []},
                }
            )
        )
        self.assertEqual(self.report(100)["status"], "analyzing")
        cache.write_text(
            json.dumps(
                {
                    "schema": "league-match/v1",
                    "matchId": "NA1_1",
                    "damage": {"status": "partial", "events": [[2, 1, 2, 8]]},
                }
            )
        )
        self.assertEqual(self.report(110)["status"], "ready")


if __name__ == "__main__":
    unittest.main()
