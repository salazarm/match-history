import json
import tempfile
import unittest
from pathlib import Path

import match_history.replay.replay_appearance as appearance


class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = json.loads(
            (Path(__file__).parent / "fixtures/appearance-records-16.23.json").read_text()
        )["records"]

    def test_anonymous_native_differential_records(self):
        for record in self.records:
            with self.subTest(champion=record["champion"]):
                payload = bytes.fromhex(record["payload"])
                result, consumed = appearance._record(
                    payload, 0, record["champion"], appearance._profile()
                )
                self.assertEqual(
                    result, {"champion": record["champion"], "skinId": record["skinId"]}
                )
                self.assertEqual(consumed, len(payload))

    def test_rejects_wrong_roster_and_every_truncation(self):
        for record in self.records:
            payload = bytes.fromhex(record["payload"])
            with self.assertRaises(ValueError):
                appearance._record(payload, 0, "Garen", appearance._profile())
            for end in range(len(payload)):
                with (
                    self.subTest(champion=record["champion"], end=end),
                    self.assertRaises(ValueError),
                ):
                    appearance._record(payload[:end], 0, record["champion"], appearance._profile())

    def test_unsupported_build_has_no_invented_default(self):
        build = b"99.1.2.3"
        header = bytearray(15)
        header[:6] = b"RIOT\x02\x00"
        header[14] = len(build)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "future.rofl"
            path.write_bytes(header + build + bytes(40))
            self.assertIsNone(appearance.decode_appearance(path, [{"id": 1, "champion": "Lux"}]))

    def test_scalar_rejects_overlong_and_overflow(self):
        mapping = list(range(256))
        for payload in (b"\x80" * 5, b"\xff\xff\xff\xff\x7f", b""):
            with self.assertRaises(ValueError):
                appearance._varuint(payload, 0, mapping)


if __name__ == "__main__":
    unittest.main()
