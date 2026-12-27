import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

import match_history.server as server
from match_history.storage.import_requests import ImportRequests
from match_history.storage.library import ReplayLibrary
from tests.test_library import write_replay


class IncrementalImportTests(unittest.TestCase):
    def setUp(self):
        state = Path(self.enterContext(tempfile.TemporaryDirectory())) / "state"
        self.enterContext(
            patch("match_history.storage.library.state_directory", return_value=state)
        )

    def test_local_old_files_are_not_imported_and_cached_history_is_retained(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            replays = root / "replays"
            write_replay(replays / "NA1-1.rofl")
            write_replay(replays / "NA1-2.rofl")
            library = ReplayLibrary(root / "app", [replays])
            library.refresh(match_ids={"NA1_2"})
            index = json.loads((root / "app/cache/index.json").read_text())
            self.assertEqual([m["matchId"] for m in index["matches"]], ["NA1_2"])
            library.refresh(match_ids=set())
            index = json.loads((root / "app/cache/index.json").read_text())
            self.assertEqual([m["matchId"] for m in index["matches"]], ["NA1_2"])

    def test_every_automatic_stage_is_limited_to_new_and_explicit_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "cache").mkdir()
            rows = [
                {"matchId": i, "graphReady": False, "summary": {"participants": []}}
                for i in ["NA1_1", "NA1_2", "NA1_3"]
            ]
            (root / "cache/index.json").write_text(json.dumps({"matches": rows}))
            client = Mock(state={"summonerId": 42, "syncMatchIds": ["NA1_2"]})
            client.refresh.return_value = {}
            library = Mock()
            library.refresh.return_value = {"errors": []}
            acquirer = Mock(state={"active": None, "matches": {}})
            acquirer.tick.return_value = {"status": "idle"}
            requests = Mock()
            requests.scheduled.side_effect = lambda rows: rows
            requests.ids.return_value = {"NA1_3"}
            with (
                patch.object(server, "HERE", root),
                patch.object(server, "import_batch", return_value={}) as batch,
                patch.object(
                    server, "import_current_damage", return_value={"imported": []}
                ) as damage,
            ):
                server.refresh(library, client, Mock(), acquirer, requests)
            self.assertEqual(library.refresh.call_args.kwargs["match_ids"], {"NA1_2", "NA1_3"})
            self.assertEqual(batch.call_args.kwargs["match_ids"], {"NA1_2", "NA1_3"})
            self.assertEqual(damage.call_args.kwargs["match_ids"], {"NA1_2", "NA1_3"})
            self.assertEqual(
                [r["matchId"] for r in acquirer.tick.call_args.args[0]], ["NA1_2", "NA1_3"]
            )
            self.assertTrue(acquirer.tick.call_args.kwargs["ordered"])

    def test_opening_cached_summary_serves_react_shell_and_json_without_generating_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            replays = root / "replays"
            write_replay(replays / "Named local replay.rofl")
            write_replay(replays / "NA1-2.rofl")
            library = ReplayLibrary(root, [replays])
            library.refresh()
            rows = json.loads((root / "cache/index.json").read_text(encoding="utf-8"))["matches"]
            row = next(item for item in rows if item["matchId"].startswith("LOCAL_"))
            self.assertFalse(row["graphReady"])
            self.assertEqual(row["href"], f"matches/{row['matchId']}.html")
            (root / "renderer").mkdir(exist_ok=True)
            (root / "renderer/index.html").write_text(
                "<div id=" + chr(34) + "root" + chr(34) + "></div>"
            )
            http = ThreadingHTTPServer(
                ("127.0.0.1", 0), partial(server.Handler, directory=str(root))
            )
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                with (
                    patch.object(server, "HERE", root),
                    patch.dict(server.os.environ, {"MATCH_HISTORY_PACKAGED": "1"}),
                ):
                    url = f"http://127.0.0.1:{http.server_port}"
                    with urllib.request.urlopen(f"{url}/{row['href']}") as response:
                        self.assertIn(b'id="root"', response.read())
                    with urllib.request.urlopen(f"{url}/api/matches/{row['matchId']}") as response:
                        self.assertEqual(json.load(response)["matchId"], row["matchId"])
                    self.assertEqual(
                        [path.name for path in (root / "matches").glob("*.html")],
                        [],
                    )
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(f"{url}/matches/NA1_3.html")
                    self.assertEqual(error.exception.code, 404)
                    error.exception.close()
            finally:
                http.shutdown()
                http.server_close()
                thread.join()

    def test_public_runtime_rejects_research_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            http = ThreadingHTTPServer(("127.0.0.1", 0), partial(server.Handler, directory=folder))
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{http.server_port}/api/decoder-lab"
                for path, body in [
                    (url, None),
                    (url + "/latest", None),
                    (url, b'{"action":"scan"}'),
                ]:
                    with self.assertRaises(urllib.error.HTTPError) as failure:
                        urllib.request.urlopen(path, data=body, timeout=3)
                    self.assertEqual(failure.exception.code, 404)
                    failure.exception.close()
            finally:
                http.shutdown()
                http.server_close()
                thread.join()

    def test_manual_button_endpoint_is_durable_and_rejects_unknown_matches(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "cache").mkdir()
            (root / "cache/index.json").write_text(json.dumps({"matches": [{"matchId": "NA1_1"}]}))
            imports = ImportRequests(root / "cache/manual.json")
            http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            http.imports = imports
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(server, "HERE", root):
                    url = f"http://127.0.0.1:{http.server_port}/api/matches/"
                    for _ in range(2):
                        with urllib.request.urlopen(
                            urllib.request.Request(url + "NA1_1/analyze", method="POST")
                        ) as response:
                            self.assertEqual(response.status, 202)
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(
                            urllib.request.Request(url + "NA1_999/analyze", method="POST")
                        )
                    self.assertEqual(error.exception.code, 404)
                    error.exception.close()
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(
                            urllib.request.Request(
                                url + "NA1_1/analyze",
                                method="POST",
                                headers={"Origin": "https://unrelated.example"},
                            )
                        )
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
                self.assertEqual(ImportRequests(root / "cache/manual.json").ids(), {"NA1_1"})
            finally:
                http.shutdown()
                http.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
