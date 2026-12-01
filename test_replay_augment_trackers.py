import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import replay_augment_trackers as trackers


class ReplayAugmentTrackerTests(unittest.TestCase):
    person = {'id': 1, 'champion': 'Lux', 'team': 100, 'summonerName': 'Public'}
    entity = 0x40000001

    def extract(self, sequence, selected=(1048,), *, unsupported=False):
        packets = [(2, 1, 0, packet, self.entity, b'') for packet in (973, 1214)]
        maps = {631: {}, 817: {}, 838: {}}
        for index, (time, packet, entry, kind) in enumerate(sequence):
            payload = str(index).encode()
            maps[packet][payload] = entry
            packets.append((kind, 1, time, packet, 0 if packet == 817 else self.entity, payload))
        with patch('adapters.iter_blocks', return_value=iter(packets)), \
             patch.object(trackers, '_footer_identity_order', return_value=[1]), \
             patch.object(trackers, 'decode_buff_add', side_effect=lambda payload, **kw: maps[631][payload]), \
             patch.object(trackers, 'decode_buff_remove', side_effect=lambda payload: maps[838][payload]), \
             patch.object(trackers, 'decode_tooltip_updates', side_effect=lambda payload, **kw: [maps[817][payload]]):
            return trackers.extract_replay_augment_trackers('unused', '99.1.1.1' if unsupported else '16.23.841.8428',
                                                          [self.person], selected_augments={1: list(selected)})

    def add(self, hash=239445684, slot=19):
        return {'hash': hash, 'source': self.entity, 'slot': slot}

    def value(self, number, slot=19):
        return {'owner': self.entity, 'mode': 1, 'slot': slot, 'hideMask': 0, 'values': [[1, number]]}

    def metric(self, result):
        return result['players'][0]['augments'][0]['metrics'][0]

    def test_real_anonymous_wire_decoders_and_truncations(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/augment-tracker-packets-16.23.json').read_text())
        tooltip = bytes.fromhex(fixture['tooltip'])
        self.assertEqual(trackers.decode_tooltip_updates(tooltip), [self.value(100)])
        for build in trackers.PROTOCOL['builds']:
            with self.subTest(build=build):
                self.assertEqual(trackers.decode_tooltip_updates(tooltip, build=build), [self.value(100)])
        buff = bytes.fromhex(fixture['buffAddPrefix'])
        self.assertEqual(trackers.decode_buff_add(buff), {**self.add(), 'prefixBytes': len(buff)})
        metadata_buff = bytes.fromhex(fixture['buffAddMetadataPrefix'])
        self.assertEqual(trackers.decode_buff_add(metadata_buff), {**self.add(), 'prefixBytes': len(metadata_buff)})
        self.assertEqual(trackers.decode_buff_remove(bytes.fromhex(fixture['buffRemove'])), {'hash': 239445684, 'slot': 19})
        for payload, decoder in ((tooltip, trackers.decode_tooltip_updates), (buff, trackers.decode_buff_add),
                                 (metadata_buff, trackers.decode_buff_add),
                                 (bytes.fromhex(fixture['buffRemove']), trackers.decode_buff_remove)):
            for end in range(len(payload)):
                with self.subTest(end=end, decoder=decoder.__name__), self.assertRaises(ValueError):
                    decoder(payload[:end])

    def test_records_zero_and_preserves_riot_label_scope_and_time(self):
        result = self.extract([(10, 631, self.add(), 1), (11, 817, self.value(0), 1)])
        metric = self.metric(result)
        self.assertEqual((metric['value'], metric['lastObservedAt']), (0, 11))
        self.assertEqual((metric['label'], metric['scope']), ('Damage Dealt to Champions', 'champions'))
        self.assertEqual(result['status'], 'available')

    def test_reuse_cannot_import_previous_augment_counter(self):
        result = self.extract([(9, 817, self.value(999), 1), (10, 631, self.add(), 1)])
        self.assertIsNone(self.metric(result)['value'])
        self.assertEqual(result['status'], 'partial')

    def test_remove_requires_matching_hash_and_ends_lifetime(self):
        result = self.extract([(10, 631, self.add(), 1), (11, 838, self.add(hash=123), 1),
                               (12, 817, self.value(20), 1), (13, 838, self.add(), 1),
                               (14, 817, self.value(999), 1)])
        self.assertEqual(self.metric(result)['value'], 20)
        self.assertEqual(self.metric(result)['lastObservedAt'], 12)

    def test_different_hash_add_replaces_slot_and_same_hash_new_add_resets(self):
        for replacement in (self.add(hash=123), self.add()):
            result = self.extract([(10, 631, self.add(), 1), (11, 817, self.value(100), 1),
                                   (12, 631, replacement, 1), (13, 817, self.value(200), 1)])
            self.assertEqual(self.metric(result)['value'], 100 if replacement['hash'] == 123 else 200)
        reset = self.extract([(10, 631, self.add(), 1), (11, 817, self.value(100), 1),
                              (12, 631, self.add(), 1)])
        self.assertIsNone(self.metric(reset)['value'])

    def test_snapshot_of_same_lifetime_preserves_sparse_observation(self):
        result = self.extract([(10, 631, self.add(), 1), (11, 817, self.value(100), 1),
                               (12, 631, self.add(), 2)])
        self.assertEqual((self.metric(result)['value'], self.metric(result)['lastObservedAt']), (100, 11))

    def test_timeline_order_overrides_file_order_and_same_time_keeps_wire_order(self):
        result = self.extract([(30, 817, self.value(200), 1), (10, 631, self.add(), 1),
                               (20, 817, self.value(100), 2)])
        self.assertEqual(self.metric(result)['value'], 200)
        ambiguous = self.extract([(10, 631, self.add(), 1), (10, 817, self.value(100), 1),
                                  (10, 838, self.add(), 1)])
        self.assertIsNone(self.metric(ambiguous)['value'])

    def test_missing_declaration_and_unsupported_build_explain_every_selection(self):
        unsupported = self.extract([], unsupported=True)
        self.assertEqual(unsupported['players'][0]['augments'][0]['status'], 'unsupported')
        no_tracker = self.extract([], selected=(999999,))
        self.assertEqual(no_tracker['players'][0]['augments'][0]['status'], 'metadata-unavailable')

    def test_unique_champion_roster_fallback_for_lossy_footer_name(self):
        footer = json.dumps({'statsJson': [{'TEAM': '100', 'SKIN': 'Lux', 'RIOT_ID_GAME_NAME': 'Pl�yer'}]}).encode()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'public.rofl'
            path.write_bytes(footer + struct.pack('<I', len(footer)))
            self.assertEqual(trackers._footer_identity_order(path, [{**self.person, 'id': 42, 'summonerName': 'Pläyer'}]), [42])
            with self.assertRaises(ValueError):
                trackers._footer_identity_order(path, [{**self.person, 'id': 42, 'summonerName': 'A'},
                                                       {**self.person, 'id': 43, 'summonerName': 'B'}])

    def test_supported_build_claim_must_match_actual_replay_header(self):
        footer = json.dumps({'statsJson': [{'TEAM': '100', 'SKIN': 'Lux', 'RIOT_ID_GAME_NAME': 'Public'}]}).encode()
        build = b'16.23.841.8428'
        header = b'RIOT\x02\x00' + bytes(8) + bytes([len(build)]) + build
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'public.rofl'
            path.write_bytes(header + bytes(256) + footer + struct.pack('<I', len(footer)))
            self.assertEqual(trackers._footer_identity_order(path, [self.person], expected_build=build.decode()), [1])
            with self.assertRaisesRegex(ValueError, 'does not match'):
                trackers._footer_identity_order(path, [self.person], expected_build='16.23.841.3489')


if __name__ == '__main__':
    unittest.main()
