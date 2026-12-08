import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from match_history.league.match_details import normalize_details
from match_history.storage.skin_art import artwork_path


class SkinArtworkTests(unittest.TestCase):
    def test_unknown_recorded_skin_uses_cached_base_without_changing_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            (root / "assets/champions.json").write_text(
                json.dumps({"version": "16.23.1", "data": {"Rumble": {}}})
            )
            metadata = json.dumps(
                {"data": {"Rumble": {"skins": [{"id": "68000", "num": 0}]}}}
            ).encode()
            jpeg = b"\xff\xd8\xffexample\xff\xd9"
            with patch(
                "match_history.storage.skin_art._download", side_effect=[metadata, jpeg]
            ) as download:
                result = artwork_path(root, "Rumble", 34)
                self.assertEqual(result.read_bytes(), jpeg)
                self.assertTrue(download.call_args.args[0].endswith("/Rumble_0.jpg"))
                self.assertEqual(artwork_path(root, "Rumble", 34), result)
                self.assertEqual(download.call_count, 2)
            source = json.loads(result.with_suffix(".source.json").read_text())
            self.assertEqual(source["recordedSkinId"], 34)
            self.assertEqual(source["resolvedSkinNumber"], 0)
            self.assertEqual(source["fallbackReason"], "recorded-skin-absent-from-catalog")

    def test_download_is_cached_and_chroma_uses_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            (root / "assets/champions.json").write_text(
                json.dumps({"version": "16.23.1", "data": {"Ahri": {}}})
            )
            metadata = json.dumps(
                {"data": {"Ahri": {"skins": [{"id": "103099", "num": 99, "parentSkin": 2}]}}}
            ).encode()
            jpeg = b"\xff\xd8\xffexample\xff\xd9"
            with patch(
                "match_history.storage.skin_art._download", side_effect=[metadata, jpeg]
            ) as download:
                first = artwork_path(root, "Ahri", 103099)
                self.assertEqual(first.read_bytes(), jpeg)
                self.assertEqual(artwork_path(root, "Ahri", 103099), first)
                self.assertEqual(download.call_count, 2)
                self.assertTrue(download.call_args.args[0].endswith("/Ahri_2.jpg"))
            with self.assertRaises(ValueError):
                artwork_path(root, "../Ahri", 0)

    def test_unavailable_artwork_leaves_no_partial_image(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            (root / "assets/champions.json").write_text(
                json.dumps({"version": "16.23.1", "data": {"Ahri": {}}})
            )
            with patch(
                "match_history.storage.skin_art._download", return_value=b"not an image"
            ) as download:
                with self.assertRaises(ValueError):
                    artwork_path(root, "Ahri", 0)
                with self.assertRaises(ValueError):
                    artwork_path(root, "Ahri", 0)
                self.assertEqual(download.call_count, 1)
                self.assertFalse(list((root / "cache/artwork").glob("*.jpg")))

    def test_unknown_skin_is_distinct_from_recorded_default_skin(self):
        result = normalize_details(
            {"participants": [{"participantId": 1, "skinId": 0}, {"participantId": 2}]}
        )
        self.assertEqual(result["players"][0]["skinId"], 0)
        self.assertNotIn("skinId", result["players"][1])
