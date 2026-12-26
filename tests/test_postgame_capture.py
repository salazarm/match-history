import copy
import json
import tempfile
import unittest
from pathlib import Path

from match_history.league.postgame_capture import PostgameCapture


class Client:
    def __init__(self):
        self.state = {"syncMatchIds": ["NA1_42"], "initializedAt": 1000}
        self.phase = "EndOfGame"
        self.session = {"gameData": {"gameId": 42}, "phase": "EndOfGame"}
        self.calls = []
        self.blocks = {
            "/lol-end-of-game/v1/eog-stats-block": {
                "gameId": 42,
                "endOfGameTimestamp": 2000000,
                "multiUserChatPassword": "private",
                "teams": [
                    {
                        "teamId": 100,
                        "players": [
                            {
                                "championId": 103,
                                "gameId": 42,
                                "summonerId": 123,
                                "puuid": "private",
                                "riotIdGameName": "private",
                                "stats": {
                                    "PLAYER_AUGMENT_1": 3176,
                                    "PLAYER_AUGMENT_1_VAR1": 125,
                                    "SOME_COUNTER": 0,
                                    "accessToken": "private",
                                    "nested": {
                                        "PUUID": "private",
                                        "playerName": "123456",
                                        "statName": "AUGMENT_DAMAGE",
                                        "value": 125,
                                    },
                                },
                                "items": [0, 1001],
                            }
                        ],
                    }
                ],
            },
            "/lol-end-of-game/v1/gameclient-eog-stats-block": {
                "gameId": 42,
                "statsBlock": {
                    "participants": [
                        {
                            "championId": 103,
                            "teamId": 100,
                            "PLAYER_AUGMENT_1": 3176,
                            "augmentCounter": 125,
                            "puuid": "private",
                            "token": "private",
                        }
                    ]
                },
            },
        }

    def request(self, endpoint):
        self.calls.append(endpoint)
        if endpoint == "/lol-gameflow/v1/gameflow-phase":
            return self.phase
        if endpoint == "/lol-gameflow/v1/session":
            return copy.deepcopy(self.session)
        value = self.blocks[endpoint]
        if isinstance(value, Exception):
            raise value
        return copy.deepcopy(value)


class PostgameCaptureTests(unittest.TestCase):
    def test_captures_complete_sanitized_stats_without_claiming_counter_semantics(self):
        with tempfile.TemporaryDirectory() as folder:
            client = Client()
            capture = PostgameCapture(folder, client)
            self.assertEqual(capture.tick(), {"status": "captured", "matchId": "NA1_42"})
            path = Path(folder) / "cache/postgame/NA1_42.json"
            raw = path.read_text()
            document = json.loads(raw)
            self.assertNotIn("private", raw)
            self.assertNotIn("PUUID", raw)
            self.assertNotIn("accessToken", raw)
            self.assertNotIn("123456", raw)
            player = document["sources"]["eog"]["data"]["teams"][0]["players"][0]
            self.assertEqual(player["augmentSlots"], [{"slot": 1, "id": 3176}])
            self.assertEqual(player["stats"]["PLAYER_AUGMENT_1_VAR1"], 125)
            self.assertEqual(player["stats"]["SOME_COUNTER"], 0)
            self.assertEqual(document["counterSemantics"], "unverified")
            client.calls.clear()
            self.assertEqual(capture.tick()["status"], "idle")
            self.assertNotIn("/lol-end-of-game/v1/eog-stats-block", client.calls)
            restarted = PostgameCapture(folder, client)
            self.assertEqual(restarted.tick()["status"], "idle")

    def test_in_progress_does_not_query_stats_or_capture_historical_games(self):
        with tempfile.TemporaryDirectory() as folder:
            client = Client()
            client.phase = "InProgress"
            capture = PostgameCapture(folder, client)
            self.assertEqual(capture.tick()["status"], "idle")
            self.assertEqual(
                client.calls, ["/lol-gameflow/v1/gameflow-phase", "/lol-gameflow/v1/session"]
            )
            live = Path(folder) / "state/live-mayhem.json"
            self.assertFalse(live.exists())
            client.session["gameData"].update(queue={"id": 2400}, platformId="NA1")
            capture.tick()
            self.assertEqual(json.loads(live.read_text())["matchId"], "NA1_42")
            self.assertFalse((Path(folder) / "cache/postgame/NA1_42.json").exists())

    def test_waits_for_verified_platform_and_rejects_stale_block(self):
        with tempfile.TemporaryDirectory() as folder:
            client = Client()
            client.state["syncMatchIds"] = []
            capture = PostgameCapture(folder, client)
            self.assertEqual(capture.tick()["status"], "waiting")
            self.assertFalse(any("end-of-game" in endpoint for endpoint in client.calls))
            client.state["syncMatchIds"] = ["NA1_42"]
            client.blocks["/lol-end-of-game/v1/eog-stats-block"]["gameId"] = 41
            client.blocks["/lol-end-of-game/v1/gameclient-eog-stats-block"]["gameId"] = 41
            self.assertEqual(capture.tick()["status"], "waiting")
            self.assertFalse((Path(folder) / "cache/postgame/NA1_42.json").exists())

    def test_partial_source_retries_and_lobby_can_finish_pending_capture(self):
        with tempfile.TemporaryDirectory() as folder:
            client = Client()
            endpoint = "/lol-end-of-game/v1/gameclient-eog-stats-block"
            block = client.blocks[endpoint]
            client.blocks[endpoint] = OSError("Not ready")
            capture = PostgameCapture(folder, client)
            self.assertEqual(capture.tick()["status"], "captured")
            client.phase = "Lobby"
            client.blocks[endpoint] = block
            capture.next_probe = 0
            self.assertEqual(capture.tick()["status"], "captured")
            document = json.loads((Path(folder) / "cache/postgame/NA1_42.json").read_text())
            self.assertEqual(set(document["sources"]), {"eog", "gameclient"})
            self.assertEqual(capture.tick()["status"], "idle")

    def test_baseline_skips_old_match_when_not_incrementally_allowed(self):
        with tempfile.TemporaryDirectory() as folder:
            client = Client()
            client.state["syncMatchIds"] = []
            client.session["gameData"]["platformId"] = "NA1"
            client.state["initializedAt"] = 3000000
            capture = PostgameCapture(folder, client)
            self.assertEqual(capture.tick()["status"], "waiting")
            self.assertFalse((Path(folder) / "cache/postgame/NA1_42.json").exists())

    def test_oversized_or_nonfinite_counters_are_not_retained(self):
        with tempfile.TemporaryDirectory() as folder:
            client = Client()
            player = client.blocks["/lol-end-of-game/v1/eog-stats-block"]["teams"][0]["players"][0]
            player["stats"]["notFinite"] = float("nan")
            player["stats"]["tooDeep"] = {str(i): i for i in range(2049)}
            client.blocks["/lol-end-of-game/v1/gameclient-eog-stats-block"] = OSError("Not ready")
            capture = PostgameCapture(folder, client)
            self.assertEqual(capture.tick()["status"], "waiting")
            self.assertFalse((Path(folder) / "cache/postgame/NA1_42.json").exists())


if __name__ == "__main__":
    unittest.main()
