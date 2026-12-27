import errno
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import match_history.server as server
from match_history.storage.import_requests import ImportRequests
from match_history.storage.match_updates import subscribe


class QueueTransactionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "cache/manual-imports.json"
        self.lockfile = self.root / "lockfile"
        self.lockfile.touch()
        lockfile = patch(
            "match_history.storage.import_requests.league_lockfile", return_value=self.lockfile
        )
        lockfile.start()
        self.addCleanup(lockfile.stop)
        self.index = {
            "matches": [{"matchId": key, "summary": {}} for key in ("NA1_1", "NA1_2", "NA1_3")]
        }
        self.acquirer = SimpleNamespace(state={"matches": {}}, _existing=lambda identity: False)

    def reset_queue(self):
        self.path.unlink(missing_ok=True)
        self.requests = ImportRequests(self.path)
        self.requests.enqueue("NA1_1")
        self.requests.track_automatic(["NA1_2", "NA1_3"])
        self.requests.report(self.index, self.acquirer)

    def command(self, action, identity="NA1_2"):
        self.requests.manage(self.index, self.acquirer, {"action": action, "matchId": identity})

    def scheduled(self, requests=None):
        requests = requests if requests is not None else self.requests
        return [row["matchId"] for row in requests.scheduled(self.index["matches"])]

    def state(self, requests=None):
        requests = requests if requests is not None else self.requests
        return deepcopy((requests.matches, requests.paused, requests.priority))

    def test_failed_commands_leave_queue_unchanged_and_can_be_retried(self):
        cases = [
            ("pauseAll", [], []),
            ("resumeAll", ["pauseAll"], ["NA1_1", "NA1_2", "NA1_3"]),
            ("pause", [], ["NA1_1", "NA1_3"]),
            ("resume", ["pause"], ["NA1_1", "NA1_2", "NA1_3"]),
            ("first", [], ["NA1_2", "NA1_1", "NA1_3"]),
            ("up", ["down"], ["NA1_1", "NA1_2", "NA1_3"]),
            ("down", ["first"], ["NA1_1", "NA1_2", "NA1_3"]),
            ("cancel", [], ["NA1_1", "NA1_3"]),
            ("cancel", ["pause"], ["NA1_1", "NA1_3"]),
            ("undo", ["cancel"], ["NA1_1", "NA1_2", "NA1_3"]),
            ("undo", ["pause", "cancel"], ["NA1_1", "NA1_3"]),
        ]
        for action, setup, expected in cases:
            with self.subTest(action=action, setup=setup):
                self.reset_queue()
                for prior in setup:
                    self.command(prior)
                # Settle any stage changes so the fault hits the command's save.
                queue = self.requests.report(self.index, self.acquirer)["queue"]
                before = self.state()
                scheduled = self.scheduled()
                disk = self.path.read_bytes()
                with (
                    subscribe(self.path.parent / "matches/*") as updates,
                    patch.object(Path, "replace", side_effect=OSError(errno.ENOSPC, "disk full")),
                ):
                    with self.assertRaises(OSError):
                        self.command(action)
                    self.assertTrue(updates.empty())

                self.assertEqual(self.path.read_bytes(), disk)
                self.assertEqual(self.state(), before)
                self.assertEqual(self.scheduled(), scheduled)
                self.assertEqual(self.state(ImportRequests(self.path)), before)
                self.assertEqual(self.requests.report(self.index, self.acquirer)["queue"], queue)
                self.assertEqual(self.path.read_bytes(), disk)

                with subscribe(self.path.parent / "matches/*") as updates:
                    self.command(action)
                    self.assertTrue(updates.get_nowait())

                # A retry is applied once, survives restart and preserves the
                # precise previous control (including a canceled paused item).
                self.assertEqual(self.scheduled(), expected)
                restored = ImportRequests(self.path)
                self.assertEqual(self.state(restored), self.state())
                self.assertEqual(self.scheduled(restored), expected)
                if action == "cancel":
                    self.assertEqual(restored.matches["NA1_2"]["control"], "canceled")
                    self.assertEqual(
                        restored.matches["NA1_2"]["beforeCancel"], "paused" if setup else None
                    )
                if action == "undo":
                    self.assertNotIn("beforeCancel", restored.matches["NA1_2"])
                    self.assertEqual(
                        restored.matches["NA1_2"]["control"],
                        "paused" if "pause" in setup else None,
                    )

    def test_failed_command_does_not_revert_progress_saved_by_report(self):
        self.reset_queue()
        self.acquirer.state["active"] = {"matchId": "NA1_3"}
        replace = Path.replace

        def fail_command(source, target):
            if json.loads(source.read_text(encoding="utf-8"))["priority"]:
                raise OSError(errno.ENOSPC, "disk full")
            return replace(source, target)

        with patch.object(Path, "replace", autospec=True, side_effect=fail_command):
            with self.assertRaises(OSError):
                self.command("first")
        restored = ImportRequests(self.path)
        self.assertEqual(restored.matches["NA1_3"]["stage"], "downloading")
        self.assertEqual(self.state(), self.state(restored))
        self.assertEqual(self.requests.priority, [])

    def assert_failed_save(self, action, *, fsync=False):
        before = self.state()
        runtime = deepcopy(
            (self.requests.timings, self.requests._timed_stages, self.requests._seen_at)
        )
        disk = self.path.read_bytes()
        fault = (
            patch(
                "match_history.storage.library.os.fsync",
                side_effect=OSError(errno.ENOSPC, "disk full"),
            )
            if fsync
            else patch.object(Path, "replace", side_effect=OSError(errno.ENOSPC, "disk full"))
        )
        with subscribe(self.path.parent / "matches/*") as updates, fault:
            with self.assertRaises(OSError):
                action()
            self.assertTrue(updates.empty())
        self.assertEqual(self.path.read_bytes(), disk)
        self.assertEqual(self.state(), before)
        self.assertEqual(
            (self.requests.timings, self.requests._timed_stages, self.requests._seen_at),
            runtime,
        )
        self.assertEqual(list(self.path.parent.glob("*.part")), [])

    def test_failed_automatic_batch_preserves_manual_requests_and_can_retry(self):
        self.reset_queue()

        def track():
            self.requests.track_automatic(iter(["NA1_1", "NA1_4", "NA1_5", "NA1_4"]))

        self.assert_failed_save(track)
        with subscribe(self.path.parent / "matches/NA1_4.json") as updates:
            track()
            self.assertTrue(updates.get_nowait())
        self.assertEqual(self.requests.ids(), {"NA1_1"})
        self.assertEqual(set(self.requests.matches), {f"NA1_{i}" for i in range(1, 6)})
        self.assertEqual(self.state(ImportRequests(self.path)), self.state())
        with patch("match_history.storage.import_requests._atomic_json") as write:
            track()
            write.assert_not_called()

    def test_failed_enqueue_preserves_previous_request_and_timing(self):
        self.reset_queue()
        self.acquirer.state["active"] = {"matchId": "NA1_2"}
        self.requests.report(self.index, self.acquirer)
        self.requests.mark_errors([{"matchId": "NA1_2", "reason": "failed"}])
        self.assertIn("NA1_2", self.requests._timed_stages)

        def enqueue():
            self.requests.enqueue("NA1_2")

        self.assert_failed_save(enqueue)
        with subscribe(self.path.parent / "matches/NA1_2.json") as updates:
            enqueue()
            self.assertTrue(updates.get_nowait())
        self.assertIn("NA1_2", self.requests.ids())
        self.assertNotIn("NA1_2", self.requests._timed_stages)
        self.assertEqual(set(self.requests.matches["NA1_2"]), {"requestedAt"})
        self.assertEqual(self.state(ImportRequests(self.path)), self.state())

    def test_failed_new_request_does_not_enter_manual_queue(self):
        self.reset_queue()
        self.assert_failed_save(lambda: self.requests.enqueue("NA1_4"), fsync=True)
        self.requests.enqueue("NA1_4")
        self.assertIn("NA1_4", self.requests.ids())
        self.assertEqual(self.state(ImportRequests(self.path)), self.state())

    def test_failed_error_batch_does_not_mark_any_failed_or_lose_retry(self):
        self.reset_queue()
        errors = [
            {"matchId": "NA1_1", "reason": "first"},
            {"matchId": "NA1_2"},
            {"matchId": "unknown"},
            {"matchId": "NA1_1", "reason": "last"},
        ]

        def mark():
            self.requests.mark_errors(errors)

        self.assert_failed_save(mark)
        with subscribe(self.path.parent / "matches/NA1_1.json") as updates:
            mark()
            self.assertTrue(updates.get_nowait())
        self.assertEqual(self.requests.matches["NA1_1"]["error"], "last")
        self.assertEqual(self.requests.matches["NA1_2"]["error"], "Could not analyze this replay")
        self.assertNotIn("unknown", self.requests.matches)
        self.assertEqual(self.state(ImportRequests(self.path)), self.state())
        with patch("match_history.storage.import_requests._atomic_json") as write:
            self.requests.mark_errors(errors[1:])
            write.assert_not_called()

    def test_failed_progress_transition_preserves_timing_and_persists_once_on_retry(self):
        with patch("match_history.storage.import_requests.time.time", return_value=100):
            self.reset_queue()
        self.acquirer.state["active"] = {"matchId": "NA1_1"}
        self.index["matches"][0]["summary"]["durationSeconds"] = 1200

        def report_at(now):
            with patch("match_history.storage.import_requests.time.time", return_value=now):
                return self.requests.report(self.index, self.acquirer)

        self.assert_failed_save(lambda: report_at(110))
        self.assertEqual(report_at(110)["matches"]["NA1_1"]["status"], "downloading")
        self.assertEqual(self.requests._timed_stages["NA1_1"], ("downloading", 110))
        self.acquirer.state["active"] = None
        self.index["matches"][0]["damageInstancesReady"] = True
        self.index["matches"][1]["damageInstancesReady"] = True
        self.assert_failed_save(lambda: report_at(120), fsync=True)
        with subscribe(self.path.parent / "matches/NA1_1.json") as updates:
            report = report_at(121)
            self.assertTrue(updates.get_nowait())
        self.assertEqual(report["matches"]["NA1_1"]["status"], "ready")
        self.assertEqual(report["matches"]["NA1_2"]["status"], "ready")
        self.assertEqual(
            self.requests.timings["downloading"], [{"seconds": 11, "matchSeconds": 1200}]
        )
        self.assertNotIn("NA1_1", self.requests._timed_stages)
        restored = ImportRequests(self.path)
        self.assertEqual(self.state(restored), self.state())
        self.assertEqual(restored.timings, self.requests.timings)
        with (
            subscribe(self.path.parent / "matches/*") as updates,
            patch("match_history.storage.import_requests._atomic_json") as write,
        ):
            report_at(122)
            write.assert_not_called()
            self.assertTrue(updates.empty())
        self.assertEqual(self.requests._seen_at["NA1_1"], 122)

    def test_failed_report_inside_manage_does_not_apply_command_or_lose_stage_transition(self):
        self.reset_queue()
        self.acquirer.state["active"] = {"matchId": "NA1_3"}
        self.assert_failed_save(lambda: self.command("first"))
        self.assertEqual(self.requests.priority, [])
        self.command("first")
        self.assertEqual(self.requests.matches["NA1_3"]["stage"], "downloading")
        self.assertEqual(self.requests.priority, ["NA1_2", "NA1_1"])
        self.assertEqual(self.state(ImportRequests(self.path)), self.state())

    def test_http_failed_enqueue_and_status_return_503_and_retry(self):
        self.reset_queue()
        self.index["matches"].append({"matchId": "NA1_4", "summary": {}})
        (self.path.parent / "index.json").write_text(json.dumps(self.index), encoding="utf-8")
        with patch.object(server, "HERE", self.root):
            service = server.ReplayHTTPServer(("127.0.0.1", 0), server.Handler)
            service.imports = self.requests
            service.acquirer = self.acquirer
            service.client = SimpleNamespace(state={})
            thread = threading.Thread(target=service.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{service.server_port}"
                enqueue = urllib.request.Request(url + "/api/matches/NA1_4/analyze", data=b"")
                cases = [
                    (enqueue, "Could not save the import request.", 202),
                    (url + "/api/import-status", "Could not save import progress.", 200),
                ]
                for request, error, code in cases:
                    with self.subTest(error=error):
                        before = self.state()
                        disk = self.path.read_bytes()
                        with patch.object(
                            Path, "replace", side_effect=OSError(errno.ENOSPC, "disk full")
                        ):
                            with self.assertRaises(urllib.error.HTTPError) as raised:
                                urllib.request.urlopen(request, timeout=3)
                            with raised.exception as response:
                                self.assertEqual(response.code, 503)
                                self.assertEqual(json.load(response), {"error": error})
                        self.assertEqual(self.state(), before)
                        self.assertEqual(self.path.read_bytes(), disk)
                        with urllib.request.urlopen(request, timeout=3) as response:
                            self.assertEqual(response.status, code)
                            json.load(response)
                self.assertIn("NA1_4", self.requests.ids())
                self.assertEqual(self.requests.matches["NA1_4"]["stage"], "queued")
                self.assertEqual(self.state(ImportRequests(self.path)), self.state())
            finally:
                service.shutdown()
                service.server_close()
                thread.join()

    def test_http_503_does_not_pause_dispatch(self):
        self.reset_queue()
        (self.path.parent / "index.json").write_text(json.dumps(self.index), encoding="utf-8")
        with patch.object(server, "HERE", self.root):
            service = server.ReplayHTTPServer(("127.0.0.1", 0), server.Handler)
            service.imports = self.requests
            service.acquirer = self.acquirer
            thread = threading.Thread(target=service.serve_forever, daemon=True)
            thread.start()
            try:
                request = urllib.request.Request(
                    f"http://127.0.0.1:{service.server_port}/api/download-queue",
                    data=b'{"action":"pauseAll"}',
                    headers={"Content-Type": "application/json"},
                )
                with patch.object(Path, "replace", side_effect=OSError(errno.ENOSPC, "disk full")):
                    with self.assertRaises(urllib.error.HTTPError) as raised:
                        urllib.request.urlopen(request, timeout=3)
                    with raised.exception as response:
                        self.assertEqual(response.code, 503)
                        self.assertEqual(
                            json.load(response), {"error": "Could not save the download queue."}
                        )
                self.assertEqual(self.scheduled(), ["NA1_1", "NA1_2", "NA1_3"])
                self.assertFalse(ImportRequests(self.path).paused)
                client = SimpleNamespace(state={"syncMatchIds": ["NA1_2", "NA1_3"]})
                self.acquirer.tick = Mock(return_value={"status": "queued"})
                server.acquire_new(self.index, client, self.acquirer, self.requests)
                self.acquirer.tick.assert_called_once_with(self.index["matches"], ordered=True)
                self.acquirer.tick.reset_mock()
                with urllib.request.urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.load(response), {"saved": True})
                self.assertEqual(self.scheduled(), [])
                self.assertTrue(ImportRequests(self.path).paused)
                self.assertEqual(
                    server.acquire_new(self.index, client, self.acquirer, self.requests),
                    {"status": "idle"},
                )
                self.acquirer.tick.assert_not_called()
            finally:
                service.shutdown()
                service.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
