import json
import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from match_history.replay.replay_attributes import (
    P,
    _bonus_records,
    analyze_attributes,
    combat_observations,
    decode_attribute_packet,
)


class NativeAttributesTests(unittest.TestCase):
    def test_max_health_reads_the_second_field_and_invalidates_conflicting_snapshots(self):
        full_health_group = struct.pack("<BIIBff", 32, 0x11223344, 3, 8, 835, 2500)
        sparse_health_group = struct.pack("<BIIBf", 32, 0x11223344, 2, 4, 2750)
        with patch(
            "match_history.replay.replay_attributes.decode_attribute_packet",
            side_effect=lambda value: value,
        ):
            result = combat_observations(
                [
                    (10, full_health_group),
                    (20, sparse_health_group),
                    (20, full_health_group),
                    (30, sparse_health_group),
                    (40, full_health_group[:-1]),
                ],
                {0x11223344: 7},
            )
        self.assertEqual(result[7, "maxHealth"], [(10, 2500), (20, None), (30, 2750), (40, None)])

    @classmethod
    def setUpClass(cls):
        cls.records = json.loads(
            (Path(__file__).parent / "fixtures/native-attributes-16.23.json").read_text()
        )["records"]

    def test_native_verified_anonymous_records(self):
        for fixture in self.records:
            with self.subTest(fixture=fixture["name"]):
                raw = decode_attribute_packet(bytes.fromhex(fixture["payload"]))
                self.assertEqual(raw.hex(), fixture["replicationBuffer"])
                self.assertEqual(
                    _bonus_records(raw, {0x11223344: 7}),
                    [{"participantId": 7, **fixture["expected"]}],
                )
                self.assertEqual(_bonus_records(raw, {0x55667788: 1}), [])

    def test_all_truncated_prefixes_and_trailing_bytes_rejected(self):
        for fixture in self.records:
            payload = bytes.fromhex(fixture["payload"])
            for end in range(len(payload)):
                with self.assertRaises(ValueError):
                    decode_attribute_packet(payload[:end])
            with self.assertRaises(ValueError):
                decode_attribute_packet(payload + b"\0")

    def test_declared_group_bounds_are_enforced(self):
        raw = bytes.fromhex(self.records[0]["replicationBuffer"])
        with self.assertRaises(ValueError):
            _bonus_records(raw[:-1], {0x11223344: 7})
        broken = bytearray(raw)
        struct.pack_into("<f", broken, 10, float("nan"))
        with self.assertRaises(ValueError):
            _bonus_records(bytes(broken), {0x11223344: 7})

    def test_sparse_zero_preserves_the_other_observed_defense(self):
        packets = [
            (1, 1, 10.0, 309, 0, bytes.fromhex(self.records[0]["payload"])),
            (1, 1, 12.0, 309, 0, bytes.fromhex(self.records[1]["payload"])),
        ]
        with patch("match_history.replay.adapters.iter_blocks", return_value=iter(packets)):
            result = analyze_attributes("unused", P["builds"][-1], entities={0x11223344: 7})
        self.assertEqual(
            result["provenance"]["packetCounts"], {"packets": 2, "decoded": 2, "failed": 0}
        )
        self.assertEqual(
            result["observations"][1]["values"],
            {"bonusArmor": 0.0, "bonusMagicResistance": 123.5},
        )

    def test_failed_packet_invalidates_the_pair_until_both_fields_are_reobserved(self):
        packets = [
            (1, 1, 10.0, 309, 0, bytes.fromhex(self.records[0]["payload"])),
            (1, 1, 11.0, 309, 0, b"\0"),
            (1, 1, 12.0, 309, 0, bytes.fromhex(self.records[1]["payload"])),
            (1, 1, 13.0, 309, 0, bytes.fromhex(self.records[2]["payload"])),
        ]
        with patch("match_history.replay.adapters.iter_blocks", return_value=iter(packets)):
            result = analyze_attributes("unused", P["builds"][-1], entities={0x11223344: 7})
        self.assertEqual([row["time"] for row in result["observations"]], [10.0, 13.0])
        self.assertEqual(
            result["observations"][-1]["values"],
            {"bonusArmor": 0.0, "bonusMagicResistance": 75.0},
        )

    def test_multiple_records_in_one_packet_emit_one_atomic_pair(self):
        raw = bytes.fromhex(self.records[1]["replicationBuffer"]) + bytes.fromhex(
            self.records[2]["replicationBuffer"]
        )
        with (
            patch(
                "match_history.replay.adapters.iter_blocks",
                return_value=iter([(1, 1, 10.0, 309, 0, b"unused")]),
            ),
            patch(
                "match_history.replay.replay_attributes.decode_attribute_packet", return_value=raw
            ),
        ):
            result = analyze_attributes("unused", P["builds"][-1], entities={0x11223344: 7})
        self.assertEqual(len(result["observations"]), 1)
        self.assertEqual(
            result["observations"][0]["values"],
            {"bonusArmor": 0.0, "bonusMagicResistance": 75.0},
        )

    def test_late_stored_keyframes_are_applied_in_match_time_order(self):
        packets = [
            (1, 1, 12.0, 309, 0, bytes.fromhex(self.records[1]["payload"])),
            (2, 2, 10.0, 309, 0, bytes.fromhex(self.records[0]["payload"])),
        ]
        with patch("match_history.replay.adapters.iter_blocks", return_value=iter(packets)):
            result = analyze_attributes("unused", P["builds"][-1], entities={0x11223344: 7})
        self.assertEqual([row["time"] for row in result["observations"]], [10.0, 12.0])
        self.assertEqual(result["observations"][-1]["values"]["bonusArmor"], 0.0)

    def test_a_single_observed_defense_does_not_create_a_pair(self):
        packets = [(1, 1, 12.0, 309, 0, bytes.fromhex(self.records[1]["payload"]))]
        with patch("match_history.replay.adapters.iter_blocks", return_value=iter(packets)):
            result = analyze_attributes("unused", P["builds"][-1], entities={0x11223344: 7})
        self.assertEqual(result["observations"], [])

    def test_unsupported_build_does_not_read_replay(self):
        with patch(
            "match_history.replay.adapters.iter_blocks", side_effect=AssertionError("must not read")
        ):
            result = analyze_attributes("unused", "16.24.0.0", entities={0x11223344: 7})
        self.assertEqual(result["observations"], [])
        self.assertFalse(result["provenance"]["supported"])


if __name__ == "__main__":
    unittest.main()
