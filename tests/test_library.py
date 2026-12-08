import json
import os
import shutil
import struct
import tempfile
import time
import unittest
from pathlib import Path

from match_history.storage.library import ReplayLibrary, read_replay_footer


def write_replay(path, *, kills=3, build="16.23.841.8428", truncated=False, loadout=False):
    players = [
        {
            "SKIN": "Anivia",
            "TEAM": "100",
            "RIOT_ID_GAME_NAME": "First Player",
            "WIN": "Win",
            "CHAMPIONS_KILLED": str(kills),
            "NUM_DEATHS": "1",
            "ASSISTS": "5",
            "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": "12500",
        },
        {
            "SKIN": "Kayn",
            "TEAM": "200",
            "RIOT_ID_GAME_NAME": "Second Player",
            "WIN": "Fail",
            "CHAMPIONS_KILLED": "1",
            "NUM_DEATHS": str(kills),
            "ASSISTS": "2",
            "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": "8700",
        },
    ]
    if loadout:
        players[0].update(ITEM0="1037", ITEM1="0", SUMMONER_SPELL_1="4", SUMMONER_SPELL_2="32")
    footer = json.dumps({"gameLength": 1234567, "statsJson": json.dumps(players)}).encode()
    encoded = build.encode()
    header = b"RIOT" + struct.pack("<H", 2) + bytes(8) + bytes([len(encoded)]) + encoded
    path.parent.mkdir(parents=True, exist_ok=True)
    content = header + bytes(256) + footer + struct.pack("<I", len(footer))
    path.write_bytes(content[:-10] if truncated else content)
    timestamp = time.time() - 10
    os.utime(path, (timestamp, timestamp))


class ReplayLibraryTests(unittest.TestCase):
    def test_archived_rows_reuse_unchanged_summaries_and_notice_file_changes(self):
        from unittest.mock import patch

        import match_history.storage.library as module

        write_replay(self.replays / "NA1-1.rofl")
        library = self.library()
        library.refresh(match_ids={"NA1_1"})
        library.refresh(match_ids=set())
        cached = library.matches_dir / "NA1_1.json"
        with patch.object(module, "_read_json", wraps=module._read_json) as read:
            library.refresh(match_ids=set())
            self.assertNotIn(cached, [call.args[0] for call in read.call_args_list])

        document = json.loads(cached.read_text(encoding="utf-8"))
        document["summary"]["participants"][0]["kills"] = 7
        module.publish_match(cached, document)
        library.refresh(match_ids=set())
        self.assertEqual(self.index()["matches"][0]["summary"]["participants"][0]["kills"], 7)

        cached.unlink()
        library.refresh(match_ids=set())
        self.assertEqual(self.index()["matches"], [])

    def test_local_loadout_backfill_preserves_replay_and_does_not_decode(self):
        from unittest.mock import Mock

        from match_history.storage.library import publish_match

        original = self.replays / "NA1-1.rofl"
        write_replay(original, loadout=True)
        library = self.library()
        library.refresh()
        cached = library.matches_dir / "NA1_1.json"
        document = json.loads(cached.read_text(encoding="utf8"))
        document["summary"].pop("details")
        publish_match(cached, document)
        library.decoder = Mock(side_effect=AssertionError("Backfill must not decode packets"))
        report = library.backfill_details()
        self.assertEqual(report["updated"], 1)
        self.assertEqual(report["errors"], [])
        restored = json.loads(cached.read_text(encoding="utf8"))
        self.assertEqual(restored["summary"]["details"]["players"][0]["items"][:2], [1037, 0])
        archive = library.output_dir / restored["source"]["archivePath"]
        self.assertEqual(archive.read_bytes(), original.read_bytes())
        original.unlink()
        self.assertTrue(archive.exists())
        self.assertEqual(library.backfill_details()["updated"], 0)
        library.decoder.assert_not_called()

    def test_fast_summary_publication_survives_an_older_full_refresh(self):
        import copy
        from unittest.mock import patch

        import match_history.storage.library as module

        write_replay(self.replays / "NA1-1.rofl")
        library = self.library()
        library.refresh(match_ids={"NA1_1"})
        doc = json.loads((self.output / "cache/matches/NA1_1.json").read_text(encoding="utf8"))
        original = module._history_row
        injected = False

        def concurrent_summary(document, metadata, ready):
            nonlocal injected
            if not injected:
                injected = True
                new = copy.deepcopy(doc)
                new["matchId"] = "NA1_2"
                new["summary"]["playedAt"] = "2026-11-29T23:00:00Z"
                module.publish_match(self.output / "cache/matches/NA1_2.json", new)
                library.refresh_index(["NA1_2"])
                self.assertIn("NA1_2", {r["matchId"] for r in self.index()["matches"]})
            return original(document, metadata, ready)

        with patch.object(module, "_history_row", side_effect=concurrent_summary):
            library.refresh(match_ids=set())
        self.assertEqual({r["matchId"] for r in self.index()["matches"]}, {"NA1_1", "NA1_2"})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.output = self.root / "outputs" / "replay-app"
        self.replays = self.root / "replays"
        self.other = self.root / "onedrive"
        self.replays.mkdir()
        self.other.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def library(self, **kwargs):
        return ReplayLibrary(self.output, [self.replays, self.other], **kwargs)

    def index(self):
        return json.loads((self.output / "cache/index.json").read_text(encoding="utf-8"))

    def test_import_deduplicates_and_restart_reuses_cache(self):
        source = self.replays / "NA1-123.rofl"
        write_replay(source)
        shutil.copy2(source, self.other / source.name)
        original = source.read_bytes()
        first = self.library().refresh()
        self.assertEqual((first["matches"], first["duplicates"]), (1, 1))
        row = self.index()["matches"][0]
        self.assertEqual(row["matchId"], "NA1_123")
        self.assertIsNone(row["summary"]["selfParticipantId"])
        self.assertIsNone(row["summary"]["playedAt"])
        self.assertFalse(row["graphReady"])
        document_path = self.output / "cache/matches/NA1_123.json"
        before = document_path.stat().st_mtime_ns
        second = self.library().refresh()
        self.assertEqual((second["imported"], second["reused"]), (0, 1))
        self.assertEqual(document_path.stat().st_mtime_ns, before)
        self.assertEqual(source.read_bytes(), original)
        public_json = json.dumps(self.index()) + document_path.read_text(encoding="utf-8")
        self.assertNotIn(str(self.replays), public_json)
        self.assertNotIn("PUUID", public_json)

    def test_unchanged_history_does_not_trigger_file_watchers(self):
        write_replay(self.replays / "NA1-123.rofl")
        library = self.library()
        library.refresh()
        library.refresh()
        path = self.output / "cache/index.json"
        prior_bytes = path.read_bytes()
        prior_time = path.stat().st_mtime_ns
        library.refresh()
        self.assertEqual(path.read_bytes(), prior_bytes)
        self.assertEqual(path.stat().st_mtime_ns, prior_time)

    def test_changed_replay_is_reimported_without_new_history_row(self):
        source = self.replays / "NA1-123.rofl"
        write_replay(source, kills=3)
        self.library().refresh()
        previous = json.loads(
            (self.output / "cache/matches/NA1_123.json").read_text(encoding="utf-8")
        )
        write_replay(source, kills=7)
        report = self.library().refresh()
        current = json.loads(
            (self.output / "cache/matches/NA1_123.json").read_text(encoding="utf-8")
        )
        self.assertEqual(report["matches"], 1)
        self.assertEqual(current["summary"]["participants"][0]["kills"], 7)
        self.assertNotEqual(current["source"]["replaySha256"], previous["source"]["replaySha256"])

    def test_new_adapter_preserves_enriched_match_metadata(self):
        write_replay(self.replays / "NA1-123.rofl")

        def decoder(path, document):
            document["source"].update(adapterId="profile", adapterRevision=decoder.adapter_revision)
            return document

        decoder.adapter_id = "profile"
        decoder.adapter_revision = "1"
        self.library(decoder=decoder).refresh()
        path = self.output / "cache/matches/NA1_123.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["summary"].update(
            playedAt="2026-11-27T12:00:00Z", queueId=450, mapId=12, selfParticipantId=1
        )
        path.write_text(json.dumps(document), encoding="utf-8")
        decoder.adapter_revision = "2"
        self.library(decoder=decoder).refresh()
        summary = json.loads(path.read_text(encoding="utf-8"))["summary"]
        self.assertEqual(summary["playedAt"], "2026-11-27T12:00:00Z")
        self.assertEqual(summary["selfParticipantId"], 1)
        self.assertEqual((summary["queueId"], summary["mapId"]), (450, 12))

    def test_new_local_replay_preserves_verified_backend_timeline(self):
        write_replay(self.replays / "NA1-123.rofl")
        self.library().refresh()
        path = self.output / "cache/matches/NA1_123.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["source"].pop("replaySha256")
        document["source"].update(timelineProvider="riot-match-timeline/v1", adapterId="backend")
        document["summary"]["participants"][0]["champion"] = "ANIVIA"
        document["damage"] = {
            "status": "available",
            "representation": "samples",
            "events": [],
            "samples": [{"participantId": 1, "time": 60, "cumulativeDamage": 500}],
            "validation": {"status": "passed"},
        }
        document["eliminations"] = {
            "status": "available",
            "events": [{"time": 20, "killer": 1, "victim": 2, "assists": []}],
            "validation": {"status": "passed", "kdaVerified": True},
        }
        document["progression"] = {
            "status": "partial",
            "events": [{"time": 20, "participantId": 1, "level": 3}],
            "purchases": [{"time": 15, "participantId": 1, "itemId": 1001}],
            "source": "riot-match-timeline",
        }
        path.write_text(json.dumps(document), encoding="utf-8")

        def decoder(source, candidate):
            candidate["source"].update(adapterId="death-framing", adapterRevision="1")
            candidate["eliminations"] = {
                "status": "partial",
                "events": [{"time": 20, "killer": None, "victim": 2}],
            }
            return candidate

        decoder.adapter_id = "death-framing"
        decoder.adapter_revision = "1"

        self.library(decoder=decoder).refresh()
        current = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(current["damage"], document["damage"])
        self.assertEqual(current["eliminations"], document["eliminations"])
        self.assertEqual(current["progression"], document["progression"])
        self.assertTrue(self.index()["matches"][0]["graphReady"])
        self.assertEqual(current["source"]["timelineProvider"], "riot-match-timeline/v1")
        self.assertTrue(current["source"]["replaySha256"])

    def test_unstable_and_corrupt_files_do_not_hide_good_games(self):
        write_replay(self.replays / "NA1-123.rofl")
        write_replay(self.replays / "NA1-124.rofl", truncated=True)
        fresh = self.replays / "NA1-125.rofl"
        write_replay(fresh)
        os.utime(fresh, None)
        report = self.library().refresh()
        self.assertEqual(report["matches"], 1)
        self.assertEqual(report["pending"], 1)
        self.assertEqual(len(report["errors"]), 1)
        self.assertEqual(report["errors"][0]["file"], "NA1-124.rofl")

    def test_same_numeric_id_in_two_regions_stays_separate(self):
        write_replay(self.replays / "NA1-123.rofl")
        write_replay(self.replays / "EUW1-123.rofl")
        report = self.library().refresh()
        self.assertEqual(report["matches"], 2)
        self.assertEqual({r["matchId"] for r in self.index()["matches"]}, {"NA1_123", "EUW1_123"})

    def test_conflicting_duplicate_does_not_overwrite_first_source(self):
        write_replay(self.replays / "NA1-123.rofl", kills=3)
        write_replay(self.other / "NA1-123.rofl", kills=8)
        report = self.library().refresh()
        self.assertEqual(report["matches"], 1)
        self.assertEqual(report["errors"][0]["stage"], "conflict")
        self.assertEqual(self.index()["matches"][0]["summary"]["participants"][0]["kills"], 3)

    def test_validated_timeline_is_reused_then_redecoded_on_adapter_revision(self):
        source = self.replays / "NA1-123.rofl"
        write_replay(source)
        calls = []

        def decoder(path, document):
            calls.append(path.name)
            document["source"].update(
                adapterId="test-adapter", adapterRevision=decoder.adapter_revision
            )
            document["damage"] = {
                "status": "partial",
                "events": [{"time": 20, "source": 1, "target": 2, "amount": 100, "kind": 0}],
                "validation": {"status": "partial"},
            }
            return document

        decoder.adapter_id = "test-adapter"
        decoder.adapter_revision = "1"

        library = self.library(decoder=decoder)
        library.refresh()
        self.assertTrue(self.index()["matches"][0]["graphReady"])
        self.assertEqual(self.index()["matches"][0]["href"], "matches/NA1_123.html")
        self.library(decoder=decoder).refresh()
        self.assertEqual(calls, ["NA1-123.rofl"])
        decoder.adapter_revision = "2"
        self.library(decoder=decoder).refresh()
        self.assertEqual(calls, ["NA1-123.rofl", "NA1-123.rofl"])

    def test_wrong_decoder_provenance_cannot_become_graph_ready(self):
        write_replay(self.replays / "NA1-123.rofl")

        def decoder(path, document):
            document["source"]["replaySha256"] = "wrong"
            document["damage"]["status"] = "available"
            return document

        report = self.library(decoder=decoder).refresh()
        self.assertEqual(report["errors"][0]["stage"], "decode")
        self.assertFalse(self.index()["matches"][0]["graphReady"])
        document = json.loads(
            (self.output / "cache/matches/NA1_123.json").read_text(encoding="utf-8")
        )
        self.assertEqual(document["damage"]["status"], "unavailable")

    def test_cached_match_survives_source_removal(self):
        source = self.replays / "NA1-123.rofl"
        write_replay(source)
        self.library().refresh()
        source.unlink()
        self.assertEqual(self.library().refresh()["matches"], 1)

    def test_actual_latest_replay_footer_and_import_in_isolated_copy(self):
        directory = Path.home() / "Documents/League of Legends/Replays"
        candidates = list(directory.glob("*.rofl"))
        if not candidates:
            self.skipTest("No saved local replay available")
        source = max(candidates, key=lambda p: p.stat().st_mtime_ns)
        before = (source.stat().st_size, source.stat().st_mtime_ns)
        build, expected = read_replay_footer(source)
        copied = self.replays / source.name
        shutil.copy2(source, copied)
        old = time.time() - 10
        os.utime(copied, (old, old))
        report = self.library().refresh()
        self.assertEqual(report["matches"], 1)
        actual = self.index()["matches"][0]
        self.assertEqual(actual["build"], build)
        self.assertEqual(actual["summary"]["participants"], expected["participants"])
        self.assertEqual((source.stat().st_size, source.stat().st_mtime_ns), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
