import json
import tempfile
import unittest
from pathlib import Path

from match_history.analysis.augment_choices import confirmed_choices


class OfferTests(unittest.TestCase):
    def test_only_unique_confirmed_picks_for_the_correct_player(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "cache/offers/NA1_42.json"
            path.parent.mkdir(parents=True)
            players = [{"id": 1, "augments": [3018]}, {"id": 2, "augments": [1337, 1041]}]
            doc = {"matchId": "NA1_42", "summary": {"details": {"players": players}}}
            row = {"cards": ["Big Shot", "King Me", "Goliath"], "rerolled": ["Growth Spurt"]}
            path.write_text(json.dumps([row]))
            self.assertEqual(
                confirmed_choices(root, doc, 1),
                [{"picked": 3018, "passed": [1337, 1041], "rerolled": [1401]}],
            )
            self.assertEqual(confirmed_choices(root, doc, 2), [])
            path.write_text(json.dumps([row, row]))
            self.assertEqual(confirmed_choices(root, doc, 1), [])
            path.write_text("invalid")
            self.assertEqual(confirmed_choices(root, doc, 1), [])
