import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import match_history.replay.replay_augment_trackers as trackers


class ReplayAugmentTrackerTests(unittest.TestCase):
    person = {"id": 1, "champion": "Lux", "team": 100, "summonerName": "Public"}
    entity = 0x40000001

    def extract(self, sequence, selected=(1048,), *, unsupported=False):
        packets = [(2, 1, 0, packet, self.entity, b"") for packet in (973, 1214)]
        maps = {631: {}, 817: {}, 838: {}, 304: {}, 1175: {}}
        for index, (time, packet, entry, kind) in enumerate(sequence):
            payload = entry if packet in (304, 1175) else str(index).encode()
            maps[packet][payload] = entry
            packets.append((kind, 1, time, packet, 0 if packet == 817 else self.entity, payload))
        with (
            patch("match_history.replay.adapters.iter_blocks", return_value=iter(packets)),
            patch.object(trackers, "_footer_identity_order", return_value=[1]),
            patch.object(
                trackers, "decode_buff_add", side_effect=lambda payload, **kw: maps[631][payload]
            ),
            patch.object(
                trackers, "decode_buff_remove", side_effect=lambda payload: maps[838][payload]
            ),
            patch.object(
                trackers,
                "decode_tooltip_updates",
                side_effect=lambda payload, **kw: [maps[817][payload]],
            ),
        ):
            return trackers.extract_replay_augment_trackers(
                "unused",
                "99.1.1.1" if unsupported else "16.23.841.8428",
                [self.person],
                selected_augments={1: list(selected)},
            )

    def add(self, hash=239445684, slot=19):
        return {"hash": hash, "source": self.entity, "slot": slot}

    def value(self, number, slot=19, index=1):
        return {
            "owner": self.entity,
            "mode": 1,
            "slot": slot,
            "hideMask": 0,
            "values": [[index, number]],
        }

    def metric(self, result):
        return result["players"][0]["augments"][0]["metrics"][0]

    def test_records_pandoras_prismatic_grants_missing_from_final_slots(self):
        result = self.extract(
            [
                (286.36, 631, self.add(79738904), 1),
                (286.96, 631, self.add(28577841, 20), 1),
                (286.96, 631, self.add(218383262, 21), 1),
                (287, 817, self.value(12, 21, index=0), 1),
                (300, 631, self.add(239445684, 22), 1),
            ],
            selected=(12317, 1048),
        )

        self.assertEqual(
            result["provenance"]["pandoraGrants"],
            [
                {
                    "participantId": 1,
                    "pandoraId": 12317,
                    "augmentId": augment_id,
                    "firstObservedAt": 286.96,
                }
                for augment_id in (2141, 2099)
            ],
        )
        granted_tracker = next(
            row for row in result["players"][0]["augments"] if row["augmentId"] == 2099
        )
        self.assertEqual(
            [
                (metric["label"], metric["value"])
                for metric in granted_tracker["metrics"]
                if metric["value"] is not None
            ],
            [("Healing", 12)],
        )

    def test_records_the_original_augment_only_for_a_same_slot_replacement(self):
        echo = trackers.ECHO_CAST_REPLAY_HASH
        result = self.extract(
            [
                (38.65, 631, self.add(echo, 18), 1),
                (286.36, 631, self.add(79738904, 87), 1),
                (286.96, 631, self.add(28577841, 88), 1),
                (286.96, 631, self.add(218383262, 18), 1),
                (286.96, 838, self.add(echo, 18), 1),
            ],
            selected=(12317, 2062),
        )
        self.assertEqual(
            result["provenance"]["augmentReplacements"],
            [{"participantId": 1, "augmentId": 2062, "replacementAugmentId": 2099, "time": 286.96}],
        )

    def test_native_attribute_failure_preserves_buff_counter(self):
        with patch.object(
            trackers, "analyze_attributes", side_effect=ValueError("unsupported attribute frame")
        ):
            result = self.extract([(10, 631, self.add(), 1), (11, 817, self.value(100), 1)])
        self.assertEqual(self.metric(result)["value"], 100)
        self.assertEqual(result["nativeAttributes"]["status"], "unavailable")

    def test_transmute_ties_grant_to_the_same_tick_and_rejects_ambiguous_results(self):
        def root(augment_id):
            return trackers.METADATA["augments"][str(augment_id)]["rootSpellHash"]

        sequence = [
            (40, 631, self.add(root(2032), 19), 1),
            (40, 631, self.add(root(1237), 20), 1),
            (41, 631, self.add(root(1129), 21), 1),
        ]
        result = self.extract(sequence, selected=(1237,))
        self.assertEqual(
            result["provenance"]["transmuteGrants"],
            [
                {
                    "participantId": 1,
                    "grantingAugmentId": 1237,
                    "augmentId": 2032,
                    "firstObservedAt": 40,
                }
            ],
        )
        sequence[2] = (40, 631, self.add(root(1129), 21), 1)
        ambiguous = self.extract(sequence, selected=(1237,))
        self.assertEqual(ambiguous["provenance"]["transmuteGrants"], [])

        chaos = [(40, 631, self.add(root(1243), 20), 1), sequence[0], sequence[2]]
        rewards = self.extract(chaos, selected=(1243,))["provenance"]["transmuteGrants"]
        self.assertEqual([grant["augmentId"] for grant in rewards], [1129, 2032])
        chaos.append(sequence[1])
        nested = self.extract(chaos, selected=(1243, 1237))
        self.assertEqual(nested["provenance"]["transmuteGrants"], [])

    def test_quest_progress_has_real_source_and_owner_binding(self):
        from match_history.replay.replay_quests import PROFILE

        fixture = json.loads(
            (Path(__file__).parent / "fixtures/quest-progress-packets-16.23.json").read_text(
                encoding="utf8"
            )
        )
        original = bytes.fromhex(fixture["snapshot"])
        payload = original[:-1] + bytes([PROFILE["ownerBytes"].index(1)])
        result = self.extract(
            [(10, 631, self.add(hash=11395282), 1), (11, 1175, payload, 2)], selected=(2102,)
        )
        metric = self.metric(result)
        self.assertEqual(metric["value"], 100)
        self.assertEqual(metric["source"], "recorded-quest-progress")
        self.assertEqual(metric["sourceQuestId"], 0xE4164C81)
        self.assertNotIn("variableIndex", metric)
        result = self.extract(
            [(10, 631, self.add(hash=11395282), 1), (11, 1175, original, 2)], selected=(2102,)
        )
        self.assertIsNone(self.metric(result)["value"])

    def test_malformed_quest_packet_preserves_unrelated_buff_counter(self):
        result = self.extract(
            [(10, 631, self.add(), 1), (11, 817, self.value(100), 1), (12, 304, b"", 1)]
        )
        self.assertEqual(self.metric(result)["value"], 100)
        self.assertEqual(result["provenance"]["questProgress"]["status"], "partial")

    def test_explicit_conversion_stat_peaks_do_not_reset_with_buff(self):
        identity = trackers.METADATA["augments"]["2018"]["rootSpellHash"]
        high = {**self.value(0), "values": [[0, 100]]}
        zero = {**self.value(0), "values": [[0, 0]]}
        result = self.extract(
            [
                (10, 631, self.add(hash=identity), 1),
                (11, 817, high, 1),
                (12, 817, zero, 1),
                (13, 631, self.add(hash=identity), 1),
                (14, 817, zero, 1),
            ],
            selected=(2018,),
        )
        metric = self.metric(result)
        self.assertEqual(metric["value"], 100)
        self.assertEqual(metric["lastObservedAt"], 11)
        self.assertEqual(metric["aggregation"], "max-observed")
        self.assertTrue(metric["label"].startswith("Peak Observed"))
        self.assertEqual(metric["observationScope"], "previous-instance")

    def test_ambiguous_removal_discards_conversion_peak(self):
        identity = trackers.METADATA["augments"]["2018"]["rootSpellHash"]
        result = self.extract(
            [
                (10, 631, self.add(hash=identity), 1),
                (10, 817, {**self.value(0), "values": [[0, 100]]}, 1),
                (10, 838, {"hash": identity, "slot": 19}, 1),
            ],
            selected=(2018,),
        )
        self.assertIsNone(self.metric(result)["value"])

    def test_acquisition_observation_exists_without_declared_counter(self):
        result = self.extract(
            [(75, 631, self.add(hash=120207409), 1), (120, 631, self.add(hash=120207409), 2)],
            selected=(1030,),
        )
        self.assertEqual(
            result["provenance"]["augmentAcquisitions"],
            [{"participantId": 1, "augmentId": 1030, "firstObservedAt": 75}],
        )
        self.assertEqual(result["players"][0]["augments"][0]["metrics"], [])

    def test_real_anonymous_wire_decoders_and_truncations(self):
        fixture = json.loads(
            (Path(__file__).parent / "fixtures/augment-tracker-packets-16.23.json").read_text()
        )
        tooltip = bytes.fromhex(fixture["tooltip"])
        self.assertEqual(trackers.decode_tooltip_updates(tooltip), [self.value(100)])
        for build in trackers.PROTOCOL["builds"]:
            with self.subTest(build=build):
                self.assertEqual(
                    trackers.decode_tooltip_updates(tooltip, build=build), [self.value(100)]
                )
        buff = bytes.fromhex(fixture["buffAddPrefix"])
        self.assertEqual(trackers.decode_buff_add(buff), {**self.add(), "prefixBytes": len(buff)})
        metadata_buff = bytes.fromhex(fixture["buffAddMetadataPrefix"])
        self.assertEqual(
            trackers.decode_buff_add(metadata_buff),
            {**self.add(), "prefixBytes": len(metadata_buff)},
        )
        self.assertEqual(
            trackers.decode_buff_remove(bytes.fromhex(fixture["buffRemove"])),
            {"hash": 239445684, "slot": 19},
        )
        for payload, decoder in (
            (tooltip, trackers.decode_tooltip_updates),
            (buff, trackers.decode_buff_add),
            (metadata_buff, trackers.decode_buff_add),
            (bytes.fromhex(fixture["buffRemove"]), trackers.decode_buff_remove),
        ):
            for end in range(len(payload)):
                with self.subTest(end=end, decoder=decoder.__name__), self.assertRaises(ValueError):
                    decoder(payload[:end])

    def test_records_zero_and_preserves_riot_label_scope_and_time(self):
        result = self.extract([(10, 631, self.add(), 1), (11, 817, self.value(0), 1)])
        metric = self.metric(result)
        self.assertEqual((metric["value"], metric["lastObservedAt"]), (0, 11))
        self.assertEqual(
            (metric["label"], metric["scope"]), ("Damage Dealt to Champions", "champions")
        )
        self.assertEqual(result["status"], "available")

    def test_reuse_cannot_import_previous_augment_counter(self):
        result = self.extract([(9, 817, self.value(999), 1), (10, 631, self.add(), 1)])
        self.assertIsNone(self.metric(result)["value"])
        self.assertEqual(result["status"], "partial")

    def test_remove_requires_matching_hash_and_ends_lifetime(self):
        result = self.extract(
            [
                (10, 631, self.add(), 1),
                (11, 838, self.add(hash=123), 1),
                (12, 817, self.value(20), 1),
                (13, 838, self.add(), 1),
                (14, 817, self.value(999), 1),
            ]
        )
        self.assertEqual(self.metric(result)["value"], 20)
        self.assertEqual(self.metric(result)["lastObservedAt"], 12)

    def test_slot_replacement_and_new_instance_preserve_only_verified_history(self):
        for replacement in (self.add(hash=123), self.add()):
            result = self.extract(
                [
                    (10, 631, self.add(), 1),
                    (11, 817, self.value(100), 1),
                    (12, 631, replacement, 1),
                    (13, 817, self.value(200), 1),
                ]
            )
            self.assertEqual(
                self.metric(result)["value"], 100 if replacement["hash"] == 123 else 200
            )
        reset = self.extract(
            [(10, 631, self.add(), 1), (11, 817, self.value(100), 1), (12, 631, self.add(), 1)]
        )
        self.assertEqual(self.metric(reset)["value"], 100)
        self.assertEqual(self.metric(reset)["lastObservedAt"], 11)
        self.assertEqual(self.metric(reset)["observationScope"], "previous-instance")

    def test_new_instance_recorded_zero_overrides_earlier_nonzero(self):
        result = self.extract(
            [
                (10, 631, self.add(), 1),
                (11, 817, self.value(100), 1),
                (12, 631, self.add(), 1),
                (13, 817, self.value(0), 1),
            ]
        )
        self.assertEqual(self.metric(result)["value"], 0)
        self.assertEqual(self.metric(result)["lastObservedAt"], 13)
        self.assertEqual(self.metric(result)["observationScope"], "current-instance")

    def test_same_timestamp_new_instance_zero_follows_wire_order(self):
        result = self.extract(
            [
                (10, 631, self.add(), 1),
                (11, 817, self.value(100), 1),
                (11, 631, self.add(), 1),
                (11, 817, self.value(0), 1),
            ]
        )
        self.assertEqual(self.metric(result)["value"], 0)
        self.assertEqual(self.metric(result)["lastObservedAt"], 11)
        self.assertEqual(self.metric(result)["observationScope"], "current-instance")

    def test_same_timestamp_semantic_duplicate_uses_later_wire_reading(self):
        root_values = {**self.value(0, slot=19), "values": [[0, 0]]}
        child_values = {**self.value(0, slot=50), "values": [[0, 100]]}
        result = self.extract(
            [
                (10, 631, self.add(hash=209406908, slot=19), 1),
                (11, 817, root_values, 1),
                (11, 631, self.add(hash=52532450, slot=50), 1),
                (11, 817, child_values, 1),
            ],
            selected=(1390,),
        )
        metric = next(
            metric
            for metric in result["players"][0]["augments"][0]["metrics"]
            if metric["label"] == "Ability Power Gained"
        )
        self.assertEqual(metric["value"], 100)
        self.assertEqual(metric["sourceSpellHash"], 52532450)

    def test_instance_rows_do_not_mix_sparse_variables(self):
        import copy

        metadata = copy.deepcopy(trackers.METADATA["augments"]["1048"])
        metadata["counters"].append(
            {**metadata["counters"][0], "index": 0, "variable": "f1", "label": "Other counter"}
        )
        first = {**self.value(100), "values": [[0, 7], [1, 100]]}
        with patch.dict(trackers.METADATA["augments"], {"1048": metadata}):
            result = self.extract(
                [
                    (10, 631, self.add(), 1),
                    (11, 817, first, 1),
                    (12, 631, self.add(), 1),
                    (13, 817, self.value(0), 1),
                ]
            )
        metrics = result["players"][0]["augments"][0]["metrics"]
        self.assertEqual([metric["value"] for metric in metrics], [0, None])

    def test_soul_eater_binds_only_explicit_counter_buff(self):
        values = {**self.value(0, slot=50), "values": [[0, 62], [1, 1860]]}
        root_only = self.extract(
            [(10, 631, self.add(hash=135877266, slot=50), 1), (11, 817, values, 1)],
            selected=(1375,),
        )
        self.assertTrue(
            all(
                metric["value"] is None
                for metric in root_only["players"][0]["augments"][0]["metrics"]
            )
        )
        child = self.extract(
            [(10, 631, self.add(hash=20642434, slot=50), 1), (11, 817, values, 1)], selected=(1375,)
        )
        metrics = child["players"][0]["augments"][0]["metrics"]
        self.assertEqual(
            [(metric["label"], metric["value"]) for metric in metrics],
            [("Souls Collected", 62), ("Bonus Health Gained", 1860)],
        )

    def test_root_and_child_variable_indices_keep_their_own_semantics(self):
        root_values = {**self.value(0, slot=19), "values": [[0, 1200]]}
        child_values = {**self.value(0, slot=50), "values": [[0, 10], [1, 90], [2, 1.2]]}
        result = self.extract(
            [
                (10, 631, self.add(hash=228629829, slot=19), 1),
                (11, 817, root_values, 1),
                (12, 631, self.add(hash=183964210, slot=50), 1),
                (13, 817, child_values, 1),
            ],
            selected=(1353,),
        )
        metrics = {
            metric["label"]: metric["value"]
            for metric in result["players"][0]["augments"][0]["metrics"]
        }
        self.assertEqual(metrics["Total Health Gained"], 1200)
        self.assertEqual(metrics["Stacks"], 10)
        self.assertEqual(metrics["Current Size (units)"], 90)
        self.assertEqual(metrics["Current Size (Teemos)"], 1.2)

    def test_snapshot_of_same_lifetime_preserves_sparse_observation(self):
        result = self.extract(
            [(10, 631, self.add(), 1), (11, 817, self.value(100), 1), (12, 631, self.add(), 2)]
        )
        self.assertEqual(
            (self.metric(result)["value"], self.metric(result)["lastObservedAt"]), (100, 11)
        )

    def test_timeline_order_overrides_file_order_and_same_time_keeps_wire_order(self):
        result = self.extract(
            [(30, 817, self.value(200), 1), (10, 631, self.add(), 1), (20, 817, self.value(100), 2)]
        )
        self.assertEqual(self.metric(result)["value"], 200)
        ambiguous = self.extract(
            [(10, 631, self.add(), 1), (10, 817, self.value(100), 1), (10, 838, self.add(), 1)]
        )
        self.assertIsNone(self.metric(ambiguous)["value"])

    def test_missing_declaration_and_unsupported_build_explain_every_selection(self):
        unsupported = self.extract([], unsupported=True)
        self.assertEqual(unsupported["players"][0]["augments"][0]["status"], "unsupported")
        no_tracker = self.extract([], selected=(999999,))
        self.assertEqual(no_tracker["players"][0]["augments"][0]["status"], "metadata-unavailable")

    def test_unique_champion_roster_fallback_for_lossy_footer_name(self):
        footer = json.dumps(
            {"statsJson": [{"TEAM": "100", "SKIN": "Lux", "RIOT_ID_GAME_NAME": "PlÃ¯Â¿Â½yer"}]}
        ).encode()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "public.rofl"
            path.write_bytes(footer + struct.pack("<I", len(footer)))
            self.assertEqual(
                trackers._footer_identity_order(
                    path, [{**self.person, "id": 42, "summonerName": "PlÃƒÂ¤yer"}]
                ),
                [42],
            )
            with self.assertRaises(ValueError):
                trackers._footer_identity_order(
                    path,
                    [
                        {**self.person, "id": 42, "summonerName": "A"},
                        {**self.person, "id": 43, "summonerName": "B"},
                    ],
                )

    def test_supported_build_claim_must_match_actual_replay_header(self):
        footer = json.dumps(
            {"statsJson": [{"TEAM": "100", "SKIN": "Lux", "RIOT_ID_GAME_NAME": "Public"}]}
        ).encode()
        build = b"16.23.841.8428"
        header = b"RIOT\x02\x00" + bytes(8) + bytes([len(build)]) + build
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "public.rofl"
            path.write_bytes(header + bytes(256) + footer + struct.pack("<I", len(footer)))
            self.assertEqual(
                trackers._footer_identity_order(path, [self.person], expected_build=build.decode()),
                [1],
            )
            with self.assertRaisesRegex(ValueError, "does not match"):
                trackers._footer_identity_order(
                    path, [self.person], expected_build="16.23.841.3489"
                )


if __name__ == "__main__":
    unittest.main()
