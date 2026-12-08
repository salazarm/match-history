import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import match_history.analysis.match_data as match_data
import match_history.server as server
from match_history.storage.library import _write_json


def document():
    return {
        "schema": "league-match/v1",
        "matchId": "NA1_123",
        "source": {"build": "16.23.841.8428"},
        "summary": {
            "durationSeconds": 120,
            "participants": [
                {
                    "id": 1,
                    "champion": "Lux",
                    "summonerName": "Public",
                    "team": 100,
                    "kills": 0,
                    "deaths": 0,
                    "assists": 0,
                    "championDamage": 0,
                    "win": True,
                }
            ],
        },
        "damage": {"status": "unavailable", "events": [], "validation": {}},
        "eliminations": {"status": "unavailable", "events": []},
        "progression": {"status": "unavailable", "events": [], "purchases": []},
    }


class MatchSnapshotTests(unittest.TestCase):
    def request_during_publication(self, publish):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "cache/matches/NA1_123.json"
            _write_json(path, document())
            original = server.match_data
            calls = 0

            def project(value, runtime_root):
                nonlocal calls
                calls += 1
                publish(path, value, calls)
                return original(value, runtime_root)

            with (
                patch.object(server, "HERE", root),
                patch.object(server, "match_data", side_effect=project),
                patch.object(match_data, "cache_champion_portrait", return_value=None),
            ):
                service = server.ReplayHTTPServer(("127.0.0.1", 0), server.Handler)
                worker = threading.Thread(target=service.serve_forever, daemon=True)
                worker.start()
                try:
                    try:
                        response = urllib.request.urlopen(
                            f"http://127.0.0.1:{service.server_port}/api/matches/NA1_123"
                        )
                    except urllib.error.HTTPError as error:
                        response = error
                    with response:
                        return (
                            response.status,
                            json.load(response),
                            calls,
                            match_data.match_revision("NA1_123", root),
                        )
                finally:
                    service.shutdown()
                    service.server_close()
                    worker.join()

    def test_publication_between_read_and_projection_retries_to_a_consistent_snapshot(self):
        def publish(path, value, calls):
            if calls != 1:
                return
            ready = copy.deepcopy(value)
            ready["damage"]["status"] = "available"
            ready["damage"]["events"] = [{"time": 30, "source": 1, "target": 1, "amount": 50}]
            _write_json(path, ready)

        status, payload, calls, revision = self.request_during_publication(publish)
        self.assertEqual(status, 200)
        self.assertEqual(calls, 2)
        self.assertTrue(payload["analysisReady"])
        self.assertEqual(len(payload["events"]), 1)
        self.assertEqual(payload["revision"], revision)

    def test_continuous_publications_return_a_bounded_retryable_response(self):
        def publish(path, value, calls):
            changed = copy.deepcopy(value)
            changed["testPublication"] = "x" * calls
            _write_json(path, changed)

        status, payload, calls, _ = self.request_during_publication(publish)
        self.assertEqual(status, 503)
        self.assertEqual(calls, 3)
        self.assertIn("updating", payload["error"])


if __name__ == "__main__":
    unittest.main()
