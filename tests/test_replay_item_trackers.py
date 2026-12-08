import json
import unittest
from pathlib import Path
from unittest.mock import patch

import match_history.replay.replay_item_trackers as trackers
from match_history.replay.replay_augment_trackers import decode_tooltip_updates


class ReplayItemTrackerTests(unittest.TestCase):
    person = {"id": 1, "team": 100, "champion": "Lux", "summonerName": "Public"}
    entity = 0x40000001

    def extract(self, sequence, items=(3508,), build="16.23.841.8428"):
        packets = [(2, 1, 0, packet, self.entity, b"") for packet in (973, 1214)]
        maps = {840: {}, 797: {}, 226: {}, 817: {}}
        for index, (time, packet, value) in enumerate(sequence):
            payload = str(index).encode()
            maps[packet][payload] = value
            packets.append((1, 1, time, packet, 0 if packet == 817 else self.entity, payload))
        with (
            patch("match_history.replay.adapters.iter_blocks", return_value=iter(packets)),
            patch.object(trackers, "_footer_identity_order", return_value=[1]),
            patch.object(
                trackers, "decode_item_add", side_effect=lambda payload: maps[840][payload]
            ),
            patch.object(
                trackers, "decode_item_remove", side_effect=lambda payload: maps[797][payload]
            ),
            patch.object(
                trackers, "decode_item_swap", side_effect=lambda payload: maps[226][payload]
            ),
            patch.object(
                trackers,
                "decode_tooltip_updates",
                side_effect=lambda payload, **kw: [maps[817][payload]],
            ),
        ):
            return trackers.extract_replay_item_trackers(
                "unused", build, [self.person], selected_items={1: list(items)}
            )

    def add(self, item_id=3508, slot=0):
        return {"itemId": item_id, "slot": slot, "prefixBytes": 1}

    def values(self, damage=100, secondary=50, slot=0):
        return {
            "owner": self.entity,
            "mode": 3,
            "slot": slot,
            "hideMask": 0,
            "values": [[0, damage], [1, secondary]],
        }

    def item(self, result):
        return result["players"][0]["items"][0]

    def test_anonymous_wire_parsers_and_truncation(self):
        fixture = json.loads(
            (Path(__file__).parent / "fixtures/item-tracker-packets-16.23.json").read_text()
        )
        buy = bytes.fromhex(fixture["add840Prefix"])
        self.assertEqual(trackers.decode_item_add(buy), {**self.add(), "prefixBytes": len(buy)})
        self.assertEqual(trackers.decode_item_remove(bytes.fromhex(fixture["remove797"])), 0)
        self.assertEqual(trackers.decode_item_swap(bytes.fromhex(fixture["swap226"])), [0, 1])
        self.assertEqual(
            decode_tooltip_updates(bytes.fromhex(fixture["tooltip817"])), [self.values()]
        )
        for name, decoder in (
            ("add840Prefix", trackers.decode_item_add),
            ("remove797", trackers.decode_item_remove),
            ("swap226", trackers.decode_item_swap),
            ("tooltip817", decode_tooltip_updates),
        ):
            payload = bytes.fromhex(fixture[name])
            for end in range(len(payload)):
                with self.subTest(name=name, end=end), self.assertRaises(ValueError):
                    decoder(payload[:end])

    def test_inventory_identity_is_required_and_zero_is_recorded(self):
        result = self.extract(
            [(9, 817, self.values(999)), (10, 840, self.add()), (11, 817, self.values(0, 0))]
        )
        self.assertEqual([metric["value"] for metric in self.item(result)["metrics"]], [0, 0])
        self.assertEqual(result["status"], "available")
        missing = self.extract([(9, 817, self.values(999)), (10, 840, self.add())])
        self.assertEqual(
            [metric["value"] for metric in self.item(missing)["metrics"]], [None, None]
        )

    def test_selling_and_rebuying_never_reuses_old_item_counters(self):
        result = self.extract(
            [
                (10, 840, self.add()),
                (11, 817, self.values()),
                (12, 797, 0),
                (13, 817, self.values(999)),
                (14, 840, self.add()),
            ]
        )
        self.assertIsNone(self.item(result)["metrics"][0]["value"])

    def test_heartsteel_reads_stacked_health_from_the_owned_item(self):
        result = self.extract(
            [(10, 840, self.add(3084)), (11, 817, self.values(0)), (14, 817, self.values(55))],
            items=(3084,),
        )
        metric = self.item(result)["metrics"][0]
        self.assertEqual(metric["value"], 55)
        self.assertEqual(
            metric["history"],
            [{"start": 10, "samples": [{"time": 11, "value": 0}, {"time": 14, "value": 55}]}],
        )

    def test_swapping_moves_counters_with_item_identity(self):
        result = self.extract(
            [
                (10, 840, self.add()),
                (11, 817, self.values()),
                (12, 226, [0, 1]),
                (13, 817, self.values(200, 75, slot=1)),
            ],
            items=(0, 3508),
        )
        self.assertEqual(self.item(result)["inventorySlot"], 1)
        self.assertEqual(self.item(result)["metrics"][0]["value"], 200)

    def test_footer_identity_mismatch_cannot_attach_another_items_counter(self):
        result = self.extract([(10, 840, self.add()), (11, 817, self.values())], items=(6610,))
        self.assertIsNone(self.item(result)["metrics"][0]["value"])

    def test_healing_uses_riot_label_and_reported_float(self):
        result = self.extract(
            [(10, 840, self.add(6610)), (11, 817, self.values(0, 60.5))], items=(6610,)
        )
        metric = self.item(result)["metrics"][0]
        self.assertEqual(
            (metric["unit"], metric["value"], metric["variableIndex"]), ("healing", 60.5, 1)
        )
        self.assertEqual(metric["label"].casefold(), "healing done")

    def test_unsupported_build_explains_every_item(self):
        result = self.extract([], build="16.22.1.1")
        self.assertEqual(self.item(result)["status"], "unsupported")
        self.assertEqual(self.item(result)["metrics"], [])


if __name__ == "__main__":
    unittest.main()
