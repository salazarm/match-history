"""Exercise real footer enrichment with anonymous native-verified roster records."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

import match_history.replay.replay_appearance as replay_appearance
from match_history.league.match_details import remap_details
from match_history.storage.library import read_replay_footer


class AppearanceIntegrationTests(unittest.TestCase):
    def write_replay(self, path, *, build="16.23.841.8428", corrupt=False, compressed=False):
        records = json.loads(
            (Path(__file__).parent / "fixtures/appearance-records-16.23.json").read_text()
        )["records"]
        profile = replay_appearance._profile()
        count_byte = profile["vectorCountBytes"].index(len(records) + 1)
        # Each record and the empty final record were independently deserialized
        # natively. The irrelevant startup prefix is omitted in this test packet.
        payload = bytes([2, count_byte]) + b"".join(
            bytes.fromhex(record["payload"]) for record in records
        )
        payload += bytes.fromhex("7fafc845af1e13f644f1256a5f0005")
        if corrupt:
            payload = payload[:-1]
        block = struct.pack("<IBfIHI", 1, 0, 0, len(payload), 1022, 0) + payload
        packed = b"not a zstd frame" if compressed else block
        chunk = (
            struct.pack("<IIBII", 0, 0, 3, len(block), len(packed) if compressed else 0)
            + b"\0"
            + packed
        )
        players = [
            {
                "SKIN": record["champion"],
                "TEAM": "100" if index < 2 else "200",
                "RIOT_ID_GAME_NAME": f"Anonymous {index}",
                "WIN": "Win" if index < 2 else "Fail",
                "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": str(index * 100),
            }
            for index, record in enumerate(records)
        ]
        footer = json.dumps({"gameLength": 120000, "statsJson": json.dumps(players)}).encode()
        encoded = build.encode()
        header = b"RIOT" + struct.pack("<H", 2) + bytes(8) + bytes([len(encoded)]) + encoded
        path.write_bytes(header + chunk + bytes(256) + footer + struct.pack("<I", len(footer)))

    def summary(self, **kwargs):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "anonymous.rofl"
            self.write_replay(path, **kwargs)
            return read_replay_footer(path)[1]

    def test_skins_follow_champions_when_backend_roster_is_reordered(self):
        summary = self.summary()
        target = [
            {**player, "id": 100 + index}
            for index, player in enumerate(reversed(summary["participants"]))
        ]
        mapped = remap_details(summary["details"], summary["participants"], target)
        skins = {player["id"]: player.get("skinId") for player in mapped["players"]}
        by_champion = {player["champion"]: skins[player["id"]] for player in target}
        self.assertEqual(by_champion, {"Lux": None, "Senna": 12, "Vladimir": 0, "Pantheon": 8})
        self.assertNotIn(
            "skinId", next(player for player in mapped["players"] if player["id"] == 100)
        )
        self.assertEqual(mapped["appearance"]["status"], "available")

    def test_older_build_does_not_invent_skins(self):
        summary = self.summary(build="16.22.1.1")
        self.assertTrue(all("skinId" not in player for player in summary["details"]["players"]))
        self.assertNotIn("appearance", summary["details"])

    def test_malformed_optional_roster_keeps_match_summary(self):
        summary = self.summary(corrupt=True)
        self.assertEqual(len(summary["participants"]), 4)
        self.assertEqual(summary["details"]["appearance"]["status"], "unavailable")

    def test_corrupt_optional_compressed_chunk_keeps_match_summary(self):
        summary = self.summary(compressed=True)
        self.assertEqual(len(summary["participants"]), 4)
        self.assertEqual(summary["details"]["appearance"]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
