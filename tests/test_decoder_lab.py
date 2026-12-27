import json
import tempfile
import time
import unittest
from pathlib import Path

from match_history.analysis.decoder_lab import artifact, questions, report, valid_answer
from match_history.storage.decoder_lab import DecoderLab


def doc(n=1, champion="Maokai", augments=(1238,), build="16.24"):
    return {
        "matchId": f"NA1_{n}",
        "source": {"build": build},
        "summary": {
            "playedAt": "2026-12-26T20:00:00Z",
            "selfParticipantId": 1,
            "participants": [{"id": 1, "champion": champion}],
            "details": {"players": [{"id": 1, "augments": list(augments), "items": []}]},
        },
    }


def game(*args, **kwargs):
    return artifact(doc(*args, **kwargs), {1: {"pair:abc": 50}})


class LabTests(unittest.TestCase):
    def test_learning_excludes_target_and_requires_diverse_controls(self):
        target = game()
        direct = game(2, "Kassadin", [1344])
        more = game(3, "Garen", [1344])
        third = game(4, "Ashe", [1344])

        def prediction(*other):
            return report([target, *other], {})["questions"][0]["suggested"]

        self.assertEqual(prediction(direct, direct), [])
        self.assertEqual(prediction(direct, game(3, "Kassadin", [1344])), [])
        self.assertEqual(prediction(direct, game(3, "Garen", [1344], "16.25")), [])
        self.assertEqual(prediction(direct, more), [1344])
        self.assertEqual(report([target, direct, more], {})["predictions"], {})
        result = report([target, direct, more, third], {})
        self.assertEqual(result["predictions"]["NA1_1"][0]["source"], "inferred")
        self.assertTrue(result["questions"][0]["dismissed"])
        conflict = game(5, "Lux", [1181])
        self.assertEqual(prediction(direct, more, third, conflict), [])
        self.assertEqual(report([target, direct, more, third, conflict], {})["predictions"], {})

    def test_confirmed_answer_can_help_other_games_but_cannot_predict_itself(self):
        key = questions(game())[0]["key"]
        games = [game(), game(2, "Garen", [1344]), game(3, "Janna")]
        result = report(games, {"answers": {key: [1344]}})
        self.assertEqual(result["questions"][0]["suggested"], [])
        self.assertEqual(result["questions"][1]["suggested"], [1344])
        self.assertEqual(result["predictions"]["NA1_1"][0]["source"], "confirmed")
        for correction in ("skip", [1349]):
            self.assertEqual(
                report(games, {"answers": {key: correction}})["questions"][1]["suggested"], []
            )

    def test_rechecks_a_saved_cast_after_a_decoder_update(self):
        first = game()
        first["casts"] = [{"id": "a", "time": 18, "ability": "Q", "skillshot": True}]
        q = questions(first)[-1]
        first["casts"][0]["hitEventIndices"] = [1]
        state = {"answers": {q["key"]: False}, "saved": {q["key"]: q}}
        result = report([first], state)
        self.assertEqual(result["questions"][-1]["check"], "Replay disagrees")
        state["answers"][q["key"]] = True
        self.assertEqual(report([first], state)["questions"][-1]["check"], "Replay agrees")

    def test_burn_evidence_holds_out_a_fourth_match_and_retracts_on_conflict(self):
        games = []
        state = {"answers": {}}
        for i, name in enumerate(["Ashe", "Brand", "Swain", "Ziggs"], 1):
            g = game(i, name, [1181])
            g["people"][0]["items"] = [6653]
            g["effects"] = {"42": i * 10}
            games.append(g)
            if i < 4:
                state["answers"][questions(g)[0]["key"]] = i * 10
        result = report(games, state)
        self.assertEqual(result["items"][0]["support"], 3)
        self.assertTrue(result["questions"][-1]["dismissed"])
        state["answers"][questions(games[0])[0]["key"]] = 1234
        result = report(games, state)
        self.assertEqual(result["items"][0]["conflicts"], 1)
        self.assertFalse(result["questions"][-1]["dismissed"])

    def test_review_includes_each_unresolved_cast(self):
        g = game(1, "Ashe", [2062])
        g["casts"] = [
            {"id": str(i), "ability": "Q", "time": i, "skillshot": True} for i in range(6)
        ]
        self.assertEqual(len({q["key"] for q in questions(g)}), 12)

    def test_question_types_and_validation(self):
        d = doc(augments=[317, 1181, 2062, 1243])
        d["summary"]["details"]["players"][0]["items"] = [6653]
        d["analysis"] = {
            "verifiedCasts": {
                "events": [
                    {
                        "id": "a",
                        "participantId": 1,
                        "time": 81,
                        "ability": "Test",
                        "skillshot": True,
                    }
                ]
            }
        }
        rows = questions(artifact(d, {}))
        self.assertEqual(len(rows), 5)
        bykind = {q["kind"]: q for q in rows}
        for kind, valid, invalid in [
            ("number", 0, -1),
            ("yesno", False, 0),
            ("grant", [1344, 1181], [1344, 1344]),
            ("replace", [1181], [317]),
        ]:
            self.assertTrue(valid_answer(bykind[kind], valid))
            self.assertFalse(valid_answer(bykind[kind], invalid))
        self.assertFalse(valid_answer(questions(game())[0], [1181]))
        d["summary"]["selfParticipantId"] = 2
        self.assertEqual(questions(artifact(d, {})), [])

    def test_latest_only_and_explicit_history_scan_save_correct_skip_clear(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            directory = root / "cache/matches"
            directory.mkdir(parents=True)
            rows = [doc(), doc(2)]
            (root / "cache/index.json").write_text(json.dumps({"matches": rows}))
            for d in rows:
                (directory / (d["matchId"] + ".json")).write_text(json.dumps(d))
            lab = DecoderLab(root)

            def wait():
                for _ in range(100):
                    if not lab.busy:
                        return lab.snapshot()
                    time.sleep(0.02)
                self.fail("Review scan timed out")

            lab.scan()
            report = wait()
            self.assertEqual(len(report["questions"]), 1)
            key = report["questions"][0]["key"]
            command = {"action": "answer", "key": key, "value": [1344]}
            lab.update(command)
            lab = DecoderLab(root)
            self.assertEqual(lab.snapshot()["questions"][0]["answer"], [1344])
            with self.assertRaises(ValueError):
                lab.update({**command, "value": [1181]})
            for value in ([1349], "skip", None):
                lab.update({**command, "value": value})
                self.assertEqual(DecoderLab(root).snapshot()["questions"][0]["answer"], value)
            lab.update({"action": "dismiss", "match": "NA1_1"})
            self.assertTrue(DecoderLab(root).snapshot()["questions"][0]["dismissed"])
            lab.update({"action": "enabled", "value": False})
            self.assertFalse(DecoderLab(root).snapshot()["enabled"])
            lab.update({"action": "scan"})
            self.assertEqual(len(wait()["questions"]), 2)
            self.assertEqual(json.loads((directory / "NA1_1.json").read_bytes()), doc())
