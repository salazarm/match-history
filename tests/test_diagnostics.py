import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from match_history.storage.diagnostics import append_event


class DiagnosticsTests(unittest.TestCase):
    def test_records_error_context_and_omits_unexpected_payload(self):
        with tempfile.TemporaryDirectory() as root:
            append_event(
                root,
                {
                    "kind": "javascript",
                    "message": "Failed to render",
                    "stack": "stack trace",
                    "page": "/matches/NA1_1.html?secret=no",
                    "view": "STATS",
                    "dataset": {"private": "not logged"},
                    "asset": "data:image/png;base64,anything",
                },
            )
            event = json.loads((Path(root) / "logs/frontend.jsonl").read_text())
            self.assertEqual(event["page"], "/matches/NA1_1.html")
            self.assertEqual(event["view"], "STATS")
            self.assertEqual(event["asset"], "data:")
            self.assertNotIn("dataset", event)

    def test_rotates_and_retains_bounded_history(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch("match_history.storage.diagnostics._LIMIT", 1),
        ):
            for i in range(8):
                append_event(root, {"message": str(i)})
            self.assertEqual(len(list((Path(root) / "logs").glob("frontend*"))), 3)
            self.assertEqual(
                json.loads((Path(root) / "logs/frontend.jsonl").read_text())["message"], "7"
            )
