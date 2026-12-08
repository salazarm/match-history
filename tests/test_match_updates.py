import tempfile
import unittest
from pathlib import Path
from queue import Empty

from match_history.storage.match_updates import published, subscribe


class PublicationTests(unittest.TestCase):
    def test_targets_subscribers_and_coalesces_pending_updates(self):
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / "one.json"
            second = Path(folder) / "two.json"
            with subscribe(first) as a, subscribe(first) as b, subscribe(second) as other:
                published(first)
                published(first)
                self.assertTrue(a.get_nowait())
                self.assertTrue(b.get_nowait())
                with self.assertRaises(Empty):
                    a.get_nowait()
                with self.assertRaises(Empty):
                    other.get_nowait()
            published(first)
            with subscribe(first) as fresh:
                with self.assertRaises(Empty):
                    fresh.get_nowait()


if __name__ == "__main__":
    unittest.main()
