"""One local review ledger per library. No writes to replay or match files."""

import json
import re
import threading

from match_history.analysis.decoder_lab import artifact, report, valid_answer
from match_history.replay.decoder_evidence import read_pairs
from match_history.storage.library import _atomic_json, _read_json


class DecoderLab:
    def __init__(self, root):
        self.root = root
        self.folder = root / "decoder-lab"
        self.ledger = self.folder / "answers.json"
        self.lock = threading.RLock()
        self.busy = False
        self.failures = 0
        self.latest = None
        self.cached = None
        self.games = {}
        for path in self.folder.glob("observations/*.json"):
            game = _read_json(path, {})
            if game.get("version") == 1 and (root / "cache/matches" / path.name).is_file():
                self.games[game["match"]] = game

    def state(self):
        # Do not overwrite a damaged ledger with an empty default.
        if not self.ledger.exists():
            return {}
        return json.loads(self.ledger.read_text(encoding="utf8"))

    def snapshot(self):
        with self.lock:
            if self.cached is None:
                self.cached = report(list(self.games.values()), self.state())
            result = self.cached
            return {**result, "busy": self.busy, "failures": self.failures, "latest": self.latest}

    def scan(self, history=False):
        with self.lock:
            if self.busy:
                return
            rows = _read_json(self.root / "cache/index.json", {}).get("matches", [])
            ids = [
                row["matchId"]
                for row in rows
                if re.fullmatch(r"[A-Z0-9]+_[0-9]+", row["matchId"])
                and not row["matchId"].startswith("LOCAL_")
            ]
            self.latest = ids[0] if ids else None
            if not history and not self.state().get("enabled", True):
                return
            pending = []
            for mid in ids[: 30 if history else 1]:
                path = self.root / "cache/matches" / (mid + ".json")
                if not path.is_file():
                    continue
                stamp = str(path.stat().st_mtime_ns)
                if history or self.games.get(mid, {}).get("stamp") != stamp:
                    pending.append((mid, path, stamp))
            if pending:
                self.busy = True
                self.failures = 0
                threading.Thread(target=self.collect, args=(pending,), daemon=True).start()

    def collect(self, pending):
        try:
            for mid, path, stamp in pending:
                try:
                    doc = json.loads(path.read_bytes())
                    if doc["matchId"] != mid:
                        raise ValueError("Unexpected match")
                    try:
                        pairs = read_pairs(self.root, doc)
                    except OSError, ValueError, KeyError, TypeError:
                        pairs = {}
                        with self.lock:
                            self.failures += 1
                    game = {**artifact(doc, pairs), "stamp": stamp, "version": 1}
                    _atomic_json(self.folder / "observations" / (mid + ".json"), game)
                    with self.lock:
                        self.games[mid] = game
                        self.cached = None
                except Exception:
                    with self.lock:
                        self.failures += 1
        finally:
            with self.lock:
                self.busy = False

    def update(self, command):
        if not isinstance(command, dict):
            raise ValueError("Invalid review")
        with self.lock:
            state = self.state()
            action = command.get("action")
            if action == "scan":
                self.scan(True)
                return self.snapshot()
            if action == "enabled" and type(command.get("value")) is bool:
                state["enabled"] = command["value"]
            elif action == "dismiss" and command.get("match") in self.games:
                state["dismissed"] = sorted(set(state.get("dismissed", [])) | {command["match"]})
            elif action == "answer" and "value" in command:
                q = next(
                    (v for v in self.snapshot()["questions"] if v["key"] == command.get("key")),
                    None,
                )
                value = command["value"]
                if not q or not valid_answer(q, value):
                    raise ValueError("Check this answer and try again.")
                answers = state.setdefault("answers", {})
                saved = state.setdefault("saved", {})
                if value is None:
                    answers.pop(q["key"], None)
                    saved.pop(q["key"], None)
                else:
                    answers[q["key"]] = value
                    saved[q["key"]] = {
                        k: v
                        for k, v in q.items()
                        if k not in ("answer", "suggested", "dismissed", "check")
                    }
            else:
                raise ValueError("Unknown review command")
            _atomic_json(self.ledger, state)
            self.cached = None
            return self.snapshot()
