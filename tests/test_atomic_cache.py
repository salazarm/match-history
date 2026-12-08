import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from match_history.storage.library import _atomic_json


class AtomicCacheTests(unittest.TestCase):
    def test_concurrent_publications_never_mix_payloads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "index.json"
            payloads = [{"writer": i, "values": [i] * 5000} for i in range(24)]
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda value: _atomic_json(path, value), payloads))
            result = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn(result, payloads)
            self.assertEqual(list(Path(directory).glob("*.part")), [])


if __name__ == "__main__":
    unittest.main()
