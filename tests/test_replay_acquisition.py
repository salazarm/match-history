import tempfile
import unittest
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path

from match_history.league.replay_acquisition import ReplayAcquirer

NOW = datetime(2026, 11, 28, 1, tzinfo=UTC)


def match(gid, at="2026-11-27T01:00:00Z", build="16.23.841.8428"):
    return {
        "matchId": "NA1_" + str(gid),
        "build": build,
        "summary": {"playedAt": at, "queueId": 450},
    }


class Client:
    def __init__(self, folder):
        self.folder = folder
        self.metadata = {}
        self.posts = []
        self.mode = "downloading"
        self.gets = []
        self.http_error = None

    def request(self, endpoint, method="GET", body=None):
        if self.http_error:
            raise urllib.error.HTTPError(endpoint, self.http_error, "transient", {}, None)
        if method == "POST":
            self.posts.append(endpoint)
            if "/create/" in endpoint:
                gid = endpoint.split("/")[4]
                self.metadata[gid] = {"state": "download"}
                return None
            gid = endpoint.split("/")[4]
            self.metadata[gid] = {"state": self.mode, "downloadProgress": 0}
            return None
        self.gets.append(endpoint)
        if endpoint.endswith("/configuration"):
            return {"isLoggedIn": True, "isReplaysEnabled": True, "gameVersion": "16.23.841.8428"}
        if endpoint.endswith("/rofls/path"):
            return str(self.folder)
        gid = endpoint.split("/")[-1]
        if gid not in self.metadata:
            raise urllib.error.HTTPError(endpoint, 404, "missing", {}, None)
        return self.metadata[gid]


class AcquisitionTests(unittest.TestCase):
    def test_explicit_order_beats_newer_match(self):
        self.a.tick([match(1), match(2, "2026-11-27T10:00:00Z")], now=NOW, ordered=True)
        self.assertIn("1", self.client.metadata)

    def test_prioritizes_eligible_manual_request(self):
        self.a.tick([match(1), match(2, "2026-11-27T10:00:00Z")], now=NOW, preferred_ids={"NA1_1"})
        self.assertIn("1", self.client.metadata)

    def test_parked_request_does_not_block_new_match(self):
        self.a.state["matches"]["NA1_1"] = {"retryAt": (NOW + timedelta(hours=1)).isoformat()}
        self.a.tick([match(1), match(2)], now=NOW, preferred_ids={"NA1_1"})
        self.assertIn("2", self.client.metadata)

    def test_expired_backoff_retries_instead_of_rearming_from_stale_metadata(self):
        self.a.state["quotaUntil"] = "2026-11-28T00:00:00+00:00"
        self.client.metadata["1"] = {"state": "maxLimitReached"}
        self.client.mode = "downloading"
        result = self.a.tick([match(1)], now=NOW)
        self.assertEqual(result["status"], "downloading")
        self.assertIsNone(self.a.state["quotaUntil"])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "replays"
        self.folder.mkdir()
        self.path = Path(self.tmp.name) / "state.json"
        self.client = Client(self.folder)
        self.a = ReplayAcquirer(self.client, self.path)

    def test_newest_current_missing_first(self):
        (self.folder / "NA1-3.rofl").write_bytes(b"complete")
        r = self.a.tick(
            [
                match(1),
                match(2, "2026-11-28T00:00:00Z"),
                match(3, "2026-11-28T00:30:00Z"),
                match(4, build="16.22.834.8910"),
            ],
            now=NOW,
        )
        self.assertEqual(r["matchId"], "NA1_2")
        self.assertEqual(r["status"], "downloading")
        self.assertEqual(len(self.client.posts), 2)

    def test_partial_resume_does_not_post_again(self):
        self.a.tick([match(1)], now=NOW)
        (self.folder / "NA1-1.rofl").write_bytes(b"partial")
        resumed = ReplayAcquirer(self.client, self.path)
        r = resumed.tick([match(1)], now=NOW + timedelta(seconds=6))
        self.assertEqual(r["status"], "downloading")
        self.assertEqual(len(self.client.posts), 2)
        self.client.metadata["1"]["state"] = "watch"
        r = resumed.tick([match(1)], now=NOW + timedelta(seconds=12))
        self.assertEqual(r["status"], "downloaded")
        self.assertIsNone(resumed.state["active"])
        self.assertEqual(len(self.client.posts), 2)

    def test_explicit_quota_is_persisted_until_next_utc_date(self):
        self.client.mode = "maxLimitReached"
        r = self.a.tick([match(1)], now=NOW)
        self.assertEqual(r["status"], "quota")
        self.assertEqual(r["retryAt"], "2026-11-29T00:00:00+00:00")
        n = len(self.client.gets)
        resumed = ReplayAcquirer(self.client, self.path)
        r = resumed.tick([match(1)], now=NOW + timedelta(hours=22))
        self.assertEqual(r["status"], "quota")
        self.assertEqual(len(self.client.gets), n)
        self.client.mode = "downloading"
        self.client.metadata["1"]["state"] = "download"
        r = resumed.tick([match(1)], now=NOW + timedelta(days=1))
        self.assertEqual(r["status"], "downloading")

    def test_incompatible_is_a_per_match_noop(self):
        self.client.metadata["2"] = {"state": "incompatible"}
        matches = [match(2, "2026-11-28"), match(1)]
        self.assertEqual(self.a.tick(matches, now=NOW)["status"], "incompatible")
        resumed = ReplayAcquirer(self.client, self.path)
        self.assertEqual(resumed.tick(matches, now=NOW + timedelta(seconds=6))["matchId"], "NA1_1")
        self.assertFalse(any("/2/" in p for p in self.client.posts))

    def test_http_429_is_not_assumed_daily_quota(self):
        self.client.http_error = 429
        r = self.a.tick([match(1)], now=NOW)
        self.assertEqual(r["status"], "retryable_error")
        self.assertIsNone(self.a.state["quotaUntil"])
        self.assertEqual(self.a.state["retryAfter"], (NOW + timedelta(seconds=60)).isoformat())

    def test_existing_other_root_and_poll_only(self):
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        (other / "NA1-1.rofl").write_bytes(b"complete")
        a = ReplayAcquirer(self.client, self.path, [other])
        self.assertEqual(a.tick([match(1)], now=NOW)["status"], "idle")
        self.assertEqual(a.tick([match(2)], now=NOW, max_starts=0)["status"], "idle")
        self.assertEqual(self.client.posts, [])

    def test_poll_interval_limits_calls(self):
        self.a.tick([match(1)], now=NOW)
        before = len(self.client.gets)
        self.a.tick([match(1)], now=NOW + timedelta(seconds=1))
        self.assertEqual(len(self.client.gets), before)

    def test_downloaded_file_can_be_reacquired_if_removed(self):
        self.a.tick([match(1)], now=NOW)
        (self.folder / "NA1-1.rofl").write_bytes(b"complete")
        self.client.metadata["1"]["state"] = "watch"
        self.a.tick([match(1)], now=NOW + timedelta(seconds=6))
        (self.folder / "NA1-1.rofl").unlink()
        self.a.tick([match(1)], now=NOW + timedelta(seconds=12))
        self.assertEqual(len(self.client.posts), 3)

    def test_unknown_remote_state_does_not_create_quota(self):
        self.client.metadata["1"] = {"state": "permissionDenied"}
        r = self.a.tick([match(1)], now=NOW)
        self.assertEqual(r["status"], "retryable_state")
        self.assertEqual(r["remoteState"], "permissionDenied")
        self.assertIsNone(self.a.state["quotaUntil"])
        self.assertEqual(self.client.posts, [])

    def test_naive_time_is_rejected(self):
        with self.assertRaises(ValueError):
            self.a.tick([match(1)], now=datetime(2026, 11, 28))

    def test_persisted_metadata_intent_resumes_create(self):
        self.a.state["active"] = {
            "matchId": "NA1_1",
            "gameId": "1",
            "build": "16.23.841.8428",
            "queueId": 450,
            "phase": "metadata",
            "startedAt": NOW.isoformat(),
        }
        self.a._save(NOW)
        resumed = ReplayAcquirer(self.client, self.path)
        self.assertEqual(resumed.tick([match(1)], now=NOW)["status"], "downloading")
        self.assertEqual(len(self.client.posts), 2)

    def test_older_game_preserves_actual_build_and_declares_current_metadata(self):
        old = match(1, build="16.22.834.8910")
        self.a.tick([old], now=NOW)
        self.assertEqual(self.a.state["active"]["build"], "16.22.834.8910")
        self.assertEqual(self.a.state["active"]["metadataBuild"], "16.23.841.8428")
        self.assertIn("/gameVersion/16.23.841.8428/", self.client.posts[0])
        (self.folder / "NA1-1.rofl").write_bytes(b"raw-header-must-be-verified-elsewhere")
        self.client.metadata["1"]["state"] = "watch"
        self.a.tick([old], now=NOW + timedelta(seconds=6))
        self.assertEqual(self.a.state["matches"]["NA1_1"]["build"], "16.22.834.8910")
        self.assertEqual(self.a.state["matches"]["NA1_1"]["metadataBuild"], "16.23.841.8428")

    def test_existing_older_incompatible_gets_one_metadata_recreation(self):
        self.client.metadata["1"] = {"state": "incompatible"}
        self.a.tick([match(1, build="16.22.834.8910")], now=NOW)
        self.assertEqual(len([p for p in self.client.posts if "/create/" in p]), 1)
        self.assertTrue(self.a.state["active"]["compatibilityMetadataRetried"])
        self.a.tick([], now=NOW + timedelta(seconds=6))
        self.assertEqual(len([p for p in self.client.posts if "/create/" in p]), 1)

    def test_persistent_incompatibility_does_not_loop_metadata_recreation(self):
        self.client.metadata["1"] = {"state": "incompatible"}
        request = self.client.request

        def incompatible(endpoint, method="GET", body=None):
            response = request(endpoint, method, body)
            if method == "POST" and "/create/" in endpoint:
                self.client.metadata["1"] = {"state": "incompatible"}
            return response

        self.client.request = incompatible
        old = match(1, build="16.22.834.8910")
        self.assertEqual(self.a.tick([old], now=NOW)["status"], "incompatible")
        self.a.tick([old], now=NOW + timedelta(seconds=6))
        self.assertEqual(len(self.client.posts), 1)

    def test_quota_prevents_even_older_metadata_post(self):
        self.a.state["quotaUntil"] = "2026-11-29T00:00:00+00:00"
        self.a._save(NOW)
        resumed = ReplayAcquirer(self.client, self.path)
        self.assertEqual(
            resumed.tick([match(1, build="16.22.834.8910")], now=NOW)["status"], "quota"
        )
        self.assertEqual(self.client.posts, [])
        self.assertEqual(self.client.gets, [])

    def test_explicit_missing_or_expired_skips_one_game_and_continues(self):
        self.client.metadata["2"] = {"state": "missingOrExpired"}
        games = [match(2, "2026-11-28"), match(1)]
        self.assertEqual(self.a.tick(games, now=NOW)["status"], "unavailable")
        self.assertEqual(self.a.state["matches"]["NA1_2"]["remoteState"], "missingOrExpired")
        self.assertEqual(self.a.tick(games, now=NOW + timedelta(seconds=6))["matchId"], "NA1_1")

    def test_unknown_state_does_not_block_later_games(self):
        self.client.metadata["2"] = {"state": "futureNativeState"}
        games = [match(2, "2026-11-28"), match(1)]
        self.assertEqual(self.a.tick(games, now=NOW)["status"], "retryable_state")
        self.assertEqual(self.a.tick(games, now=NOW + timedelta(seconds=6))["matchId"], "NA1_1")
        self.assertIsNone(self.a.state["quotaUntil"])

    def test_delayed_quota_survives_restart_and_resumes_without_losing_queue(self):
        games = [match(1), match(2, "2026-11-28")]
        self.a.tick(games, now=NOW)
        self.client.metadata["2"] = {"state": "maxLimitReached"}
        self.client.posts.clear()
        resumed = ReplayAcquirer(self.client, self.path)
        result = resumed.tick(games, now=NOW + timedelta(minutes=90))
        self.assertEqual(result["status"], "quota")
        self.assertIsNone(resumed.state["active"])
        resumed = ReplayAcquirer(self.client, self.path)
        self.assertEqual(resumed.tick(games, now=NOW + timedelta(hours=2))["status"], "quota")
        self.assertEqual(self.client.posts, [])
        result = resumed.tick(games, now=datetime.fromisoformat(result["retryAt"]))
        self.assertEqual(result["matchId"], "NA1_2")
        self.assertEqual(result["status"], "downloading")
        self.assertEqual(len(self.client.posts), 1)

    def test_repeated_start_state_yields_to_next_replay(self):
        self.client.mode = "retryDownload"
        games = [match(1), match(2, "2026-11-28")]
        self.a.tick(games, now=NOW)
        self.client.posts.clear()
        self.assertEqual(
            self.a.tick(games, now=NOW + timedelta(seconds=6))["status"], "retryable_state"
        )
        self.assertEqual(self.client.posts, [])
        self.assertEqual(self.a.tick(games, now=NOW + timedelta(seconds=8))["matchId"], "NA1_1")

    def test_stalled_poll_is_parked(self):
        self.a.tick([match(1)], now=NOW)
        self.assertEqual(
            self.a.tick([match(1)], now=NOW + timedelta(seconds=181))["status"], "retryable_state"
        )
        self.assertIsNone(self.a.state["active"])

    def test_current_games_naturally_precede_older_games(self):
        self.a.tick(
            [match(1, "2026-11-01", build="16.22.834.8910"), match(2, "2026-11-28")], now=NOW
        )
        self.assertEqual(self.a.state["active"]["matchId"], "NA1_2")


if __name__ == "__main__":
    unittest.main()
