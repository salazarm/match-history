"""Behavior checks for replay identity, counter caching, and offline backfill."""

import copy
import hashlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import match_history.analysis.augment_trackers as augment_trackers
import match_history.maintenance.backfill_augment_trackers as backfill


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "cache/matches").mkdir(parents=True)
        (self.root / "replays").mkdir()
        self.raw = self.root / "replays/NA1-1.rofl"
        self.raw.write_bytes(b"actual replay fixture")
        digest = hashlib.sha256(self.raw.read_bytes()).hexdigest()
        self.doc = {
            "matchId": "NA1_1",
            "source": {
                "build": "verified-build",
                "replaySha256": digest,
                "archiveSha256": digest,
                "archivePath": "replays/NA1-1.rofl",
            },
            "summary": {
                "participants": [{"id": 1, "champion": "Ezreal", "team": 100}],
                "details": {"players": [{"id": 1, "augments": [1048, 1048, 0]}]},
            },
        }
        self.calls = []

        def extract(path, build, participants, *, selected_augments, levels):
            self.calls.append(selected_augments)
            return {
                "schema": augment_trackers.SCHEMA,
                "status": "partial",
                "players": [
                    {
                        "participantId": 1,
                        "augments": [
                            {"augmentId": 1048, "metrics": [{"value": 0, "unit": "damage"}]}
                        ],
                    }
                ],
            }

        self.native = types.SimpleNamespace(
            REVISION="rev1", extract_replay_augment_trackers=extract
        )
        patcher = patch.dict(
            sys.modules, {"match_history.replay.replay_augment_trackers": self.native}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_cache_preserves_zero_and_invalidates_inputs_and_revision(self):
        first = augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertIs(augment_trackers.attach_recorded_trackers(self.doc, self.raw), first)
        self.assertEqual(self.calls, [{1: [1048]}])
        self.assertEqual(first["players"][0]["augments"][0]["metrics"][0]["value"], 0)
        self.doc["summary"]["details"]["players"][0]["augments"] = [1133]
        changed = augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertNotEqual(changed["inputFingerprint"], first["inputFingerprint"])
        self.assertEqual(len(self.calls), 2)
        self.native.REVISION = "rev2"
        augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertEqual(len(self.calls), 3)

    def test_native_attribute_payload_is_separate_and_invalid_source_clears_it(self):
        original = self.native.extract_replay_augment_trackers
        attributes = {"schema": "league-native-attributes/v1", "observations": []}

        def extract(*args, **kwargs):
            return {**original(*args, **kwargs), "nativeAttributes": attributes}

        self.native.extract_replay_augment_trackers = extract
        result = augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertNotIn("nativeAttributes", result)
        self.assertIs(self.doc["analysis"]["nativeAttributes"], attributes)
        self.raw.write_bytes(b"wrong replay")
        augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertNotIn("nativeAttributes", self.doc["analysis"])

    def test_wrong_raw_cannot_use_cached_values(self):
        augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.raw.write_bytes(b"wrong replay")
        result = augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("checksum", result["reason"])
        self.assertEqual(len(self.calls), 1)
        self.assertTrue((self.root / "logs/frontend.jsonl").is_file())

    def test_failed_forced_refresh_preserves_same_verified_known_values(self):
        prior = augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.native.extract_replay_augment_trackers = lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("failed")
        )
        self.assertIs(
            augment_trackers.attach_recorded_trackers(self.doc, self.raw, force=True), prior
        )

    def test_decoder_failure_is_bounded_and_missing_is_not_zero(self):
        def fail(*args, **kwargs):
            raise RuntimeError("private raw packet payload")

        self.native.extract_replay_augment_trackers = fail
        result = augment_trackers.attach_recorded_trackers(self.doc, self.raw)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["players"][0]["augments"][0]["metrics"], [])
        self.assertNotIn("private raw packet", json.dumps(result))
        self.assertNotIn("private raw packet", (self.root / "logs/frontend.jsonl").read_text())

    def test_path_escape_and_live_root_are_rejected(self):
        self.assertEqual(backfill.archived_replay(self.root, self.doc), self.raw.resolve())
        escaped = copy.deepcopy(self.doc)
        escaped["source"]["archivePath"] = "../elsewhere.rofl"
        self.assertIsNone(backfill.archived_replay(self.root, escaped))
        with patch.object(
            backfill.urllib.request,
            "urlopen",
            side_effect=lambda *a, **k: io.BytesIO(json.dumps({"root": str(self.root)}).encode()),
        ):
            for candidate in (self.root, self.root / "replays" / ".."):
                with self.assertRaisesRegex(RuntimeError, "Close Match History"):
                    backfill.require_offline(candidate)

    def test_only_archived_candidates_publish_and_progress_is_saved(self):
        path = self.root / "cache/matches/NA1_1.json"
        path.write_text(json.dumps(self.doc))
        missing = copy.deepcopy(self.doc)
        missing["matchId"] = "NA1_2"
        missing["source"]["archivePath"] = "replays/missing.rofl"
        (path.parent / "NA1_2.json").write_text(json.dumps(missing))
        calls = []

        def publish(path, doc, *, replay_path):
            calls.append(path)
            augment_trackers.attach_recorded_trackers(doc, replay_path)

        with (
            patch.object(backfill, "require_offline"),
            patch.object(backfill, "publish_match", side_effect=publish),
        ):
            report = backfill.backfill(self.root)
        self.assertEqual(len(calls), 1)
        self.assertEqual(report["skipped"], {"no-archive": 1})
        self.assertEqual(report["counts"]["metrics-zero"], 1)
        saved = json.loads((self.root / "state/augment-trackers-backfill.json").read_text())
        self.assertEqual(saved["status"], "complete")
        self.assertEqual(saved["completed"], 1)


if __name__ == "__main__":
    unittest.main()
