import json
import unittest
from pathlib import Path

from match_history.replay.replay_quests import (
    PROFILE,
    decode_delta,
    decode_snapshot,
    observe_quests,
)

QUEST = 0xE4164C81
BUILD = "16.23.841.8428"


def encode(value, table):
    inverse = {number: index for index, number in enumerate(table)}
    result = bytearray()
    while True:
        part = value & 127
        value >>= 7
        result.append(inverse[part | (128 if value else 0)])
        if not value:
            return bytes(result)


def snapshot(value, owner=3, quest=QUEST):
    maps = PROFILE["snapshotReaders"]
    who = PROFILE["ownerBytes"].index(owner)
    return (
        b"\x01"
        + encode(1, maps["rootCount"])
        + b"\x01"
        + encode(1, maps["groupCount"])
        + bytes([2 | 16 | 32])
        + encode(value, maps["progress"])
        + encode(quest, maps["questId"])
        + bytes([who])
    )


def delta(value, owner=3, quest=QUEST):
    return (
        b"\x01"
        + encode(value, PROFILE["deltaReaders"]["0"])
        + encode(quest, PROFILE["deltaQuestBytes"])
        + bytes([PROFILE["ownerBytes"].index(owner)])
    )


class QuestTests(unittest.TestCase):
    def observe(self, packets):
        return observe_quests(packets, build=BUILD, additive_quests={QUEST})

    def test_native_verified_anonymous_packets_and_bounded_framing(self):
        fixture = json.loads(
            (Path(__file__).parent / "fixtures/quest-progress-packets-16.23.json").read_text(
                encoding="utf8"
            )
        )
        for key, expected, parser in [
            ("snapshot", "expected", decode_snapshot),
            ("delta", "expectedDelta", decode_delta),
        ]:
            payload = bytes.fromhex(fixture[key])
            self.assertEqual(parser(payload), fixture[expected])
            for length in range(len(payload)):
                with self.assertRaises(ValueError):
                    parser(payload[:length])
            with self.assertRaises(ValueError):
                parser(payload + b"\x00")

    def test_identical_deltas_in_one_frame_both_count_and_snapshot_is_not_added(self):
        rows = [
            (0, 0, 2, 1175, snapshot(0)),
            (10, 1, 1, 304, delta(10)),
            (10, 2, 1, 304, delta(10)),
            (60, 3, 2, 1175, snapshot(20)),
        ]
        observations, _ = self.observe(rows)
        result = observations[(3, QUEST)]
        self.assertEqual(result["value"], 20)
        self.assertEqual(result["deltaCount"], 2)
        self.assertEqual(result["time"], 60)

    def test_native_keyframe_clock_skew_validates_without_double_counting(self):
        rows = [
            (0, 0, 2, 1175, snapshot(0)),
            (50, 1, 1, 304, delta(10)),
            (60.00038, 2, 1, 304, delta(11)),
            (60, 3, 2, 1175, snapshot(21)),
            (65, 4, 1, 304, delta(12)),
        ]
        observations, _ = self.observe(rows)
        self.assertEqual(observations[(3, QUEST)]["value"], 33)
        self.assertEqual(observations[(3, QUEST)]["time"], 65)
        self.assertEqual(observations[(3, QUEST)]["packetIndex"], 4)

    def test_reset_or_malformed_stream_retains_real_snapshot_not_old_peak(self):
        rows = [(10, 0, 1, 304, delta(100)), (60, 1, 2, 1175, snapshot(0))]
        observed, _ = self.observe(rows)
        self.assertEqual(observed[(3, QUEST)]["value"], 0)
        rows.append((65, 2, 1, 304, b""))
        observed, diagnostics = self.observe(rows)
        self.assertEqual(observed[(3, QUEST)]["value"], 0)
        self.assertEqual(diagnostics["status"], "partial")

    def test_history_keeps_validated_late_deltas_and_falls_back_to_observed_snapshots(self):
        rows = [
            (0, 0, 2, 1175, snapshot(0)),
            (10, 1, 1, 304, delta(20)),
            (60, 2, 2, 1175, snapshot(20)),
            (65, 3, 1, 304, delta(15)),
        ]
        options = {"build": BUILD, "additive_quests": {QUEST}, "history_quests": {QUEST}}
        observations, _ = observe_quests(rows, **options)
        self.assertEqual(observations[(3, QUEST)]["history"], [(10, 20), (65, 35)])
        observations, _ = observe_quests([*rows, (66, 4, 1, 304, b"")], **options)
        self.assertEqual(observations[(3, QUEST)]["history"], [(0, 0), (60, 20)])

    def test_owner_quest_and_build_boundaries_and_unanchored_stream(self):
        observations, _ = self.observe([(10, 0, 1, 304, delta(100))])
        self.assertEqual(observations, {})
        rows = [(60, 0, 2, 1175, snapshot(10, owner=4))]
        observations, _ = self.observe(rows)
        self.assertNotIn((3, QUEST), observations)
        self.assertEqual(observations[(4, QUEST)]["value"], 10)
        self.assertEqual(observe_quests(rows, build="unverified")[0], {})

    def test_bad_clock_diagnostic_cannot_poison_json_payload(self):
        _, diagnostics = self.observe([(float("nan"), 0, 1, 304, delta(100))])
        self.assertIsNone(diagnostics["failures"][0]["time"])
        json.dumps(diagnostics, allow_nan=False)

    def test_native_uint32_addition_preserves_negative_one_delta(self):
        rows = [
            (10, 0, 1, 304, delta(100)),
            (11, 1, 1, 304, delta(0xFFFFFFFF)),
            (60, 2, 2, 1175, snapshot(99)),
        ]
        observed, _ = self.observe(rows)
        self.assertEqual(observed[(3, QUEST)]["value"], 99)
