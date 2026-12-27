import unittest
from unittest.mock import patch

from match_history.analysis.augment_damage import analyze_augment_damage
from match_history.maintenance.verify_patch_stats import DOMAINS, coverage, failures
from match_history.replay import replay_augment_trackers as augments
from match_history.replay import replay_item_trackers as items
from match_history.replay.packets import tracker_records_16_24 as records


def block(t, op, data, entity=records.BASE, kind=1):
    return kind, 1, t, op, entity, bytes.fromhex(data)


ROSTER = [block(0, op, "", e, kind=2) for op in (83, 967) for e in (records.BASE, records.BASE + 1)]
PEOPLE = [{"id": 1, "augments": [1319], "items": [0, 6653]}, {"id": 2, "augments": [], "items": []}]
ADD = "00000000000068013c8ae06fbef3e39a0000000000"
UPDATE = "dd6c813b4d1816b5e7e7b9606c"


class TrackerTests(unittest.TestCase):
    def extract(self, blocks, build="16.24.846.9498"):
        with patch.object(augments, "_footer_identity_order", return_value=[1, 2]):
            return augments.extract_replay_augment_trackers("test", build, PEOPLE, blocks=blocks)

    def test_counter_belongs_to_owner_slot_and_live_interval(self):
        for build in ("16.24.845.1217", "16.24.846.9498"):
            result = self.extract(
                [
                    *ROSTER,
                    block(0, 292, UPDATE),
                    block(1, 311, ADD),
                    block(2, 292, UPDATE),
                    block(2, 292, UPDATE),
                    block(3, 292, "dd6c813b4d38b9d26c"),
                    block(4, 292, "dd6c813b4d38ad606c"),
                    block(5, 1127, "070000000000e0"),
                    block(6, 292, "dd6c813b4d38b9606c"),
                ],
                build,
            )
            self.assertEqual(
                result["provenance"]["augmentAcquisitions"],
                [{"participantId": 1, "augmentId": 1319, "firstObservedAt": 1}],
            )
            metric = result["players"][0]["augments"][0]["metrics"][0]
            self.assertEqual(
                (metric["label"], metric["value"], metric["lastObservedAt"]),
                ("Gold Earned", 123.5, 2),
            )
            self.assertEqual(metric["history"][0]["samples"], [{"time": 2, "value": 123.5}])

    def test_bad_roster_owner_unknown_build_and_malformed_batches(self):
        with self.assertRaises(ValueError):
            self.extract(ROSTER[:-1])
        self.assertEqual(self.extract(ROSTER, "16.25.0.0")["status"], "unsupported")
        a = self.extract(
            [*ROSTER, block(1, 311, ADD.replace("e06f", "e0e4")), block(2, 292, UPDATE)]
        )
        self.assertFalse(a["provenance"]["augmentAcquisitions"])
        for invalid in (
            UPDATE[:-2],
            UPDATE + "00",
            UPDATE.replace("dd6c", "dd56"),
            UPDATE.replace("b960", "b9ff"),
        ):
            self.assertEqual(records.tooltips(bytes.fromhex(invalid)), [])
        self.assertEqual(
            records.tooltips(bytes.fromhex("dd6c813b4d38b9606c"))[0]["values"], ((0, 0),)
        )

    def test_item_moves_with_inventory_and_uses_only_mode_three(self):
        blocks = [
            *ROSTER,
            block(1, 1288, "e000000000505f803879aaaa0000"),
            block(2, 252, "ff"),
            block(3, 292, "dd6c833b4d1916b5e7e760b9"),
            block(4, 292, "dd6c8b3b4d3960b9"),
        ]
        with patch.object(items, "_footer_identity_order", return_value=[1, 2]):
            for removed in (False, True):
                result = items.extract_replay_item_trackers(
                    "test",
                    "16.24.846.9498",
                    PEOPLE,
                    blocks=blocks + ([block(5, 225, "822c00000000")] if removed else []),
                )
                row = result["players"][0]["items"][0]
                self.assertEqual(row["inventorySlot"], 1)
                self.assertEqual(row["metrics"][0]["value"], None if removed else 123.5)

    def test_damage_needs_acquisition_and_stops_at_pandora(self):
        ticks = [
            {"participantId": 1, "augmentId": a, "firstObservedAt": t}
            for a, t in [(3163, 5), (317, 9)]
        ]
        doc = {
            "source": {"build": "16.24.845.1217"},
            "summary": {
                "participants": [
                    {"id": 1, "team": 100, "champion": "Swain"},
                    {"id": 2, "team": 200, "champion": "Nasus"},
                ],
                "details": {"players": [{"id": 1, "augments": [3163, 317]}]},
            },
            "analysis": {"augmentTrackers": {"provenance": {"augmentAcquisitions": ticks}}},
            "damage": {
                "status": "available",
                "validation": {"status": "passed"},
                "events": [
                    {"source": 1, "target": 2, "effectHash": 0xE311555, "time": t, "amount": 45}
                    for t in (4, 6, 9)
                ],
            },
        }
        result = analyze_augment_damage(doc, include_events=True)
        self.assertEqual(result["eventAttributions"], [{"eventIndex": 1, "augmentId": 3163}])
        doc["damage"].update(
            status="partial",
            validation={
                "status": "failed",
                "participants": [{"participantId": 2, "matches": True}],
            },
        )
        self.assertFalse(analyze_augment_damage(doc, include_events=True).get("eventAttributions"))


class PatchGateTests(unittest.TestCase):
    def test_damage_graph_alone_does_not_pass(self):
        report = coverage({"events": [[0, 1, 2, 50]]})
        self.assertIn("No evidence for augmentCounters", failures(report))
        self.assertIn("No evidence for itemCounters", failures(report))
        self.assertIn("No evidence for acquisitions", failures(report))

    def test_gate_compares_eligible_picks_and_ignores_missing_observations(self):
        data = {
            "matchDetails": {"players": PEOPLE},
            "augmentTrackers": {
                "players": [
                    {
                        "participantId": 1,
                        "augments": [
                            {
                                "augmentId": 1319,
                                "metrics": [{"value": 0, "lastObservedAt": 12}, {"value": None}],
                            }
                        ],
                    }
                ]
            },
        }
        self.assertEqual(coverage(data)["augmentCounters"], 1)
        baseline = dict.fromkeys(DOMAINS, 10)
        baseline.update(
            matches=5,
            picks=10,
            timedPicks=10,
            eligiblePicks=10,
            trackedPicks=10,
            eligibleItems=10,
            trackedItems=10,
        )
        self.assertEqual(failures(baseline), [])
        self.assertTrue(failures(dict(baseline, eligibleQuests=3, questCounters=0)))
        self.assertTrue(failures(dict(baseline, trackedPicks=8), baseline))
        self.assertTrue(
            failures(dict(baseline, snapshots=2, eligibleConversions=1, derivedStats=0))
        )


class QuestProgressTests(unittest.TestCase):
    def test_short_snapshot_uses_footer_owner_and_latest_absolute_count(self):
        from match_history.replay.replay_quests import observe_quests

        first = bytes.fromhex("e21870b45ebca133322f112a")
        last = bytes.fromhex("e21870b453bca133322f00202a")
        packets = [(120, 1, 2, 26, first), (180, 2, 2, 26, last), (240, 3, 2, 26, last[:-1])]
        observed, _ = observe_quests(packets, build="16.24.846.9498", history_quests={737583260})
        self.assertEqual(set(observed), {(3, 737583260)})
        self.assertEqual(observed[3, 737583260]["history"], [(120, 3), (180, 18)])
        self.assertEqual(observed[3, 737583260]["value"], 18)
        self.assertFalse(observe_quests(packets, build="16.25.0.0")[0])
