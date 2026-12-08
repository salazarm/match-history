import json
import pathlib
import tempfile
import unittest
from unittest.mock import Mock, patch

import match_history.league.client_history as client_history


class ClientHistoryTests(unittest.TestCase):
    def test_fresh_desktop_profile_imports_only_current_patch_as_summaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            state = root / "state.json"
            client = client_history.ClientHistory(state_path=state, bind_account=True)
            current = {"summonerId": 42, "puuid": "local-test"}
            game = {
                "platformId": "NA1",
                "gameId": 1,
                "gameVersion": "16.23.123.456",
                "gameCreation": 800000,
                "gameDuration": 100,
                "participantIdentities": [],
                "participants": [],
            }
            older = {**game, "gameId": 2, "gameVersion": "16.22.999.1"}
            history = {"games": {"games": [game, older]}}
            client.session_game = Mock(return_value=(None, None))
            with (
                patch.object(client_history.time, "time", return_value=1000),
                patch.object(client_history, "HERE", root),
                patch.object(client, "request") as request,
            ):
                self.assertEqual(client.refresh()["status"], "baseline_recorded")
                request.side_effect = OSError("offline")
                self.assertEqual(client.refresh()["status"], "client_offline")
                request.side_effect = [current, {"gameVersion": "16.23.888.1"}, history]
                self.assertEqual(client.refresh()["changedIds"], ["NA1_1"])
            document = json.loads((root / "cache/matches/NA1_1.json").read_text())
            self.assertEqual(document["damage"]["validation"]["status"], "not_run")
            self.assertFalse((root / "cache/matches/NA1_2.json").exists())
            reopened = client_history.ClientHistory(state_path=state, bind_account=True)
            self.assertEqual(reopened.state["syncMatchIds"], [])
            self.assertEqual(reopened.state["summaryOnlyMatchIds"], ["NA1_1"])
            with (
                patch.object(reopened, "session_game", return_value=(None, None)),
                patch.object(reopened, "request", side_effect=[current, history]) as request,
            ):
                self.assertEqual(reopened.refresh(force=True)["imported"], 0)
                self.assertEqual(request.call_count, 2)

    def test_second_profile_connects_explicitly_and_rejects_a_different_account(self):
        with tempfile.TemporaryDirectory() as directory:
            state = pathlib.Path(directory) / "state.json"
            client = client_history.ClientHistory(
                state_path=state, bind_account=True, require_account_link=True
            )
            self.assertEqual(client.refresh()["status"], "baseline_recorded")
            with patch.object(client, "request") as request:
                self.assertEqual(client.refresh(force=True)["status"], "account_unbound")
                request.assert_not_called()
                request.return_value = {"summonerId": 42, "puuid": "first-account"}
                client.connect_account()
            before = state.read_bytes()
            reopened = client_history.ClientHistory(
                state_path=state, bind_account=True, require_account_link=True
            )
            with patch.object(
                reopened, "request", return_value={"summonerId": 99, "puuid": "other-account"}
            ) as request:
                self.assertEqual(reopened.refresh(force=True)["status"], "account_mismatch")
                request.assert_called_once_with("/lol-summoner/v1/current-summoner")
            self.assertEqual(state.read_bytes(), before)

    def test_stale_history_list_still_imports_direct_session_result(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            with patch.object(client_history.time, "time", return_value=1000):
                client.refresh()
            game = {"platformId": "NA1", "gameId": 99, "gameCreation": 1000000, "gameDuration": 50}
            client.session_game.return_value = (game, None)
            responses = [{"summonerId": 42, "puuid": "local-test"}, {"games": {"games": []}}]
            with (
                patch.object(client_history.time, "time", return_value=1100),
                patch.object(client, "request", side_effect=responses),
                patch.object(client, "merge", return_value=True),
            ):
                result = client.refresh(force=True)
            self.assertEqual(result["addedIds"], ["NA1_99"])
            self.assertEqual(result["changedIds"], ["NA1_99"])
            self.assertEqual(self.client(directory).state["lastSync"], result)

    def test_direct_lookup_and_pending_result_are_independent_of_cached_list(self):
        client = client_history.ClientHistory()
        session = {"phase": "Lobby", "gameData": {"gameId": 99}}
        game = {"gameId": 99}
        with patch.object(client, "request", side_effect=[session, game]) as request:
            self.assertEqual(client.session_game(set()), (game, None))
            self.assertEqual(request.call_args.args[0], "/lol-match-history/v1/games/99")
        with patch.object(client, "request", side_effect=[session, OSError("not published")]):
            self.assertEqual(client.session_game(set()), (None, 99))
        with patch.object(client, "request", return_value=session) as request:
            self.assertEqual(client.session_game({"NA1_99"}), (None, None))
            self.assertEqual(request.call_count, 1)

    def test_replay_post_accepts_empty_success_response(self):
        client = client_history.ClientHistory()
        with (
            patch.object(
                client_history.pathlib.Path,
                "read_text",
                return_value="client:1:1234:test-token:https",
            ),
            patch.object(client_history.urllib.request, "urlopen") as opened,
        ):
            opened.return_value.__enter__.return_value.read.return_value = b""
            self.assertIsNone(
                client.request("/lol-replays/v1/rofls/123/download", method="POST", body={})
            )
            request = opened.call_args.args[0]
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.data, b"{}")

    def client(self, directory):
        client = client_history.ClientHistory(state_path=pathlib.Path(directory) / "state.json")
        client.session_game = Mock(return_value=(None, None))
        return client

    def test_first_open_migrates_old_cursor_without_fetching_history(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            client.state = {"cursor": 500, "summonerId": 42}
            with (
                patch.object(client_history.time, "time", return_value=1000),
                patch.object(client, "request") as request,
            ):
                self.assertEqual(client.refresh()["status"], "baseline_recorded")
                request.assert_not_called()
            reopened = self.client(directory)
            self.assertEqual(reopened.state["syncSince"], 1000)
            self.assertEqual(reopened.state["syncMatchIds"], [])

    def test_restart_imports_only_games_completed_after_watermark(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            with patch.object(client_history.time, "time", return_value=1000):
                client.refresh()
            client = self.client(directory)
            older = {"platformId": "NA1", "gameId": 1, "gameCreation": 800000, "gameDuration": 100}
            newer = {"platformId": "NA1", "gameId": 2, "gameCreation": 950000, "gameDuration": 100}
            responses = [
                {"summonerId": 42, "puuid": "local-test"},
                {"games": {"gameIndexBegin": 0, "games": [newer, older]}},
            ]
            with (
                patch.object(client_history.time, "time", return_value=1100),
                patch.object(client, "request", side_effect=responses),
                patch.object(client, "merge", return_value=True) as merge,
            ):
                self.assertEqual(client.refresh()["imported"], 1)
                merge.assert_called_once_with(newer, responses[0])
            self.assertEqual(self.client(directory).state["syncMatchIds"], ["NA1_2"])
            self.assertEqual(self.client(directory).state["syncSince"], 1100)

    def test_failed_sync_keeps_watermark_for_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            with patch.object(client_history.time, "time", return_value=1000):
                client.refresh()
            with (
                patch.object(client_history.time, "time", return_value=1100),
                patch.object(client, "request", side_effect=OSError("offline")),
            ):
                self.assertEqual(client.refresh()["status"], "client_offline")
            self.assertEqual(self.client(directory).state["syncSince"], 1000)

    def test_delayed_results_reconcile_once_and_force_bypasses_throttle(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            with patch.object(client_history.time, "time", return_value=1000):
                client.refresh()
            client.state.update(syncSince=1200, lastRecent=1200, summonerId=42)
            delayed = {
                "platformId": "NA1",
                "gameId": 2,
                "gameCreation": 1000000,
                "gameDuration": 100,
            }
            old = {"platformId": "NA1", "gameId": 1, "gameCreation": 800000, "gameDuration": 100}
            responses = [
                {"summonerId": 42, "puuid": "local-test"},
                {"games": {"gameIndexBegin": 0, "games": [delayed, old]}},
            ]
            with (
                patch.object(client_history.time, "time", return_value=1201),
                patch.object(client, "request", side_effect=responses),
                patch.object(client, "merge", return_value=True) as merge,
            ):
                self.assertEqual(client.refresh(force=True)["imported"], 1)
                merge.assert_called_once_with(delayed, responses[0])
            with (
                patch.object(client_history.time, "time", return_value=1202),
                patch.object(client, "request", side_effect=responses),
                patch.object(client, "merge") as merge,
            ):
                self.assertEqual(client.refresh(force=True)["imported"], 0)
                merge.assert_not_called()

    def test_pagination_fetches_new_games_then_stops_at_cutoff(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            with patch.object(client_history.time, "time", return_value=1000):
                client.refresh()
            newer = [
                {"platformId": "NA1", "gameId": i, "gameCreation": 1000000, "gameDuration": 20}
                for i in range(100)
            ]
            older = {
                "platformId": "NA1",
                "gameId": 101,
                "gameCreation": 800000,
                "gameDuration": 100,
            }
            responses = [
                {"summonerId": 42, "puuid": "local-test"},
                {"games": {"gameIndexBegin": 0, "games": newer}},
                {"games": {"gameIndexBegin": 100, "games": [older]}},
            ]
            with (
                patch.object(client_history.time, "time", return_value=1100),
                patch.object(client, "request", side_effect=responses) as request,
                patch.object(client, "merge", return_value=True) as merge,
            ):
                self.assertEqual(client.refresh()["imported"], 100)
                self.assertEqual(merge.call_count, 100)
                self.assertEqual(request.call_count, 3)

    def test_changed_account_starts_with_a_new_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self.client(directory)
            with patch.object(client_history.time, "time", return_value=1000):
                client.refresh()
            client.state["summonerId"] = 42
            with (
                patch.object(client_history.time, "time", return_value=1100),
                patch.object(
                    client, "request", return_value={"summonerId": 43, "puuid": "new-account"}
                ) as request,
            ):
                self.assertEqual(client.refresh()["status"], "baseline_recorded")
                request.assert_called_once()
            self.assertEqual(self.client(directory).state["syncSince"], 1100)


if __name__ == "__main__":
    unittest.main()
