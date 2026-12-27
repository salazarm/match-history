"""Run the automatic local replay library: python -m match_history.server."""

import argparse
import functools
import json
import os
import pathlib
import posixpath
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from match_history.analysis.match_data import cache_champion_portrait, match_data, match_revision
from match_history.league.client_history import ClientHistory
from match_history.league.postgame_capture import PostgameCapture
from match_history.league.replay_acquisition import ReplayAcquirer
from match_history.maintenance.import_current_damage import run as import_current_damage
from match_history.replay.adapters import decode_replay
from match_history.runtime_paths import APP_ROOT, league_installation_directory, state_directory
from match_history.storage.backend import Backend, import_batch
from match_history.storage.import_requests import ImportRequests
from match_history.storage.library import ReplayLibrary, _read_json

HERE = APP_ROOT
FOLDERS = [
    pathlib.Path.home() / "Documents" / "League of Legends" / "Replays",
    pathlib.Path.home() / "OneDrive" / "Documents" / "League of Legends" / "Replays",
    HERE / "replays",
]


_dispatch = threading.Lock()


def acquire_new(index, client, acquirer, requests):
    with _dispatch:
        return _dispatch_new(index, client, acquirer, requests)


def _dispatch_new(index, client, acquirer, requests):
    allowed = set(client.state.get("syncMatchIds", [])) if client else set()
    if requests:
        allowed.update(requests.ids())
    if acquirer and acquirer.state.get("active", {}):
        if acquirer.state["active"]["matchId"] not in allowed:
            acquirer.state["active"] = None
            from datetime import datetime

            acquirer._save(datetime.now(UTC))
    candidates = [
        m for m in index["matches"] if m["matchId"] in allowed and not m.get("damageInstancesReady")
    ]
    if requests and acquirer:
        from datetime import datetime

        requests.track_automatic(m["matchId"] for m in candidates)
        for identity in requests.ids():
            prior = acquirer.state["matches"].get(identity, {})
            if (
                prior.get("observedAt")
                and requests.requested_at(identity)
                > datetime.fromisoformat(prior["observedAt"]).timestamp()
            ):
                acquirer.state["matches"].pop(identity, None)
    if requests:
        candidates = requests.scheduled(candidates)
    return (
        acquirer.tick(candidates, ordered=bool(requests))
        if candidates or acquirer.state.get("active")
        else {"status": "idle"}
    )


def refresh(library, client=None, backend=None, acquirer=None, requests=None, *, sync_client=True):
    client_report = client.refresh() if client and sync_client else {}
    if client:
        library.self_summoner_id = client.state.get("summonerId")
    allowed = set(client.state.get("syncMatchIds", [])) if client else set()
    if requests:
        allowed.update(requests.ids())
    report = library.refresh(match_ids=allowed)
    backend_report = {}
    if backend:
        backend_report = import_batch(
            backend, client.state.get("summonerId") if client else None, match_ids=allowed
        )
        if backend_report.get("imported"):
            report = library.refresh(match_ids=allowed)
        detailed = import_current_damage(
            limit=8,
            verbose=False,
            match_ids=allowed,
            workers=2,
            replay_dirs=library.replay_dirs,
            requested_at=requests.requested_at if requests else None,
        )
        if requests:
            requests.mark_errors(detailed.get("unverified", []))
        if detailed["imported"]:
            report = library.refresh(match_ids=allowed)
    index = json.loads((HERE / "cache" / "index.json").read_text(encoding="utf-8"))
    acquisition = acquire_new(index, client, acquirer, requests) if acquirer else {"status": "idle"}
    champions = {
        p["champion"] for match in index["matches"] for p in match["summary"]["participants"]
    }
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(cache_champion_portrait, sorted(champions)))
    print(
        json.dumps(
            {
                **{k: v for k, v in report.items() if k != "errors"},
                "client": client_report,
                "backend": backend_report,
                "acquisition": acquisition,
                "graphReady": sum(m["graphReady"] for m in index["matches"]),
                "errors": report["errors"][:3],
            }
        ),
        flush=True,
    )
    return backend_report or report


class ReplayHTTPServer(ThreadingHTTPServer):
    # Keep Chromium's asset bursts queued while replay processing holds the GIL.
    request_queue_size = 128


class Handler(SimpleHTTPRequestHandler):
    def parse_request(self):
        if not super().parse_request():
            return False
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403, "Loopback requests only")
            return False
        return True

    def send_json(self, code, value):
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.headers.get("Origin") not in (None, "http://" + self.headers.get("Host", "")):
            return self.send_json(403, {"error": "Use the app to request an import"})
        if self.path == "/api/download-queue":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError
                command = json.loads(self.rfile.read(length))
                if not isinstance(command, dict) or not isinstance(command.get("matchId", ""), str):
                    raise ValueError
                with _dispatch:
                    index = _read_json(HERE / "cache/index.json", {"matches": []})
                    self.server.imports.manage(index, self.server.acquirer, command)
                return self.send_json(200, {"saved": True})
            except ValueError:
                return self.send_json(
                    409, {"error": "Queue changed. Check the current order and try again."}
                )
            except OSError:
                return self.send_json(503, {"error": "Could not save the download queue."})
        if self.path == "/api/decoder-lab":
            if not hasattr(self.server, "lab"):
                return self.send_json(404, {"error": "Not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    return self.send_json(400, {"error": "Invalid review size"})
                return self.send_json(
                    200, self.server.lab.update(json.loads(self.rfile.read(length)))
                )
            except ValueError, TypeError:
                return self.send_json(
                    400, {"error": "Could not save this review. Check your answer."}
                )
            except OSError:
                return self.send_json(503, {"error": "Could not save local answers."})
        if self.path == "/api/diagnostics":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384:
                    return self.send_json(413, {"error": "Diagnostic too large"})
                event = json.loads(self.rfile.read(length))
                if not isinstance(event, dict):
                    raise ValueError("Expected diagnostic object")
                from match_history.storage.diagnostics import append_event

                append_event(HERE, event)
            except OSError, ValueError:
                return self.send_json(400, {"error": "Invalid diagnostic"})
            return self.send_json(200, {"recorded": True})
        if self.path == "/api/profile/connect":
            if not getattr(self.server, "client", None) or not self.server.client.bind_account:
                return self.send_json(
                    404, {"error": "Account profiles are available in the desktop app."}
                )
            try:
                self.server.client.connect_account()
            except OSError, ValueError, KeyError, TypeError:
                return self.send_json(
                    409, {"error": "Open League and sign into the account for this profile."}
                )
            return self.send_json(200, {"connected": True})
        if self.path == "/api/sync":
            try:
                result = self.server.sync_now()
            except OSError, ValueError:
                return self.send_json(
                    503, {"error": "Could not refresh match history. Please try again."}
                )
            if result.get("status") == "client_offline":
                return self.send_json(
                    503,
                    {"error": "Could not sync with League. Keep the client running and signed in."},
                )
            if result.get("status") == "account_unbound":
                return self.send_json(
                    409, {"error": "Connect this profile to an account in Settings."}
                )
            if result.get("status") == "account_mismatch":
                return self.send_json(
                    409,
                    {
                        "error": "League is signed into another account. Switch profiles in Settings before syncing."
                    },
                )
            return self.send_json(200, result)
        playback = re.fullmatch(
            r"/api/matches/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})/play", self.path
        )
        if playback:
            if self.headers.get("Content-Length", "0") != "0":
                return self.send_json(
                    400, {"error": "Replay playback accepts only the saved match ID."}
                )
            from match_history.league.replay_playback import ReplayPlaybackError, play_saved_replay

            try:
                result = play_saved_replay(HERE, playback[1], self.server.client)
            except ReplayPlaybackError as error:
                status = {
                    "invalid_request": 400,
                    "match_not_found": 404,
                    "client_offline": 503,
                    "client_unavailable": 503,
                    "playback_failed": 502,
                }.get(error.code, 409)
                return self.send_json(status, {"error": str(error), "code": error.code})
            return self.send_json(202, result)
        stats = re.fullmatch(r"/api/matches/([A-Z0-9]+_\d+)/stats", self.path)
        if stats:
            document = _read_json(HERE / "cache/matches" / (stats[1] + ".json"), None)
            if not document:
                return self.send_json(404, {"error": "Match is not in the library"})
            cache = HERE / "cache/stats" / (stats[1] + ".json")
            prior = _read_json(cache, None)
            valid_prior = (
                prior
                and prior.get("schema") == "league-advanced-stats/v1"
                and prior.get("matchId") == stats[1]
            )
            if valid_prior and prior.get("details", {}).get("schema") == "league-match-details/v1":
                return self.send_json(200, prior)
            try:
                from match_history.analysis.advanced_stats import normalize_stats
                from match_history.storage.library import _atomic_json

                summary = self.server.backend.summary(stats[1])
                timeline = self.server.backend.timeline(stats[1])
                from match_history.storage.backend import enrich_summary

                enrich_summary(document, summary)
                result = normalize_stats(stats[1], summary, timeline)
                from match_history.league.match_details import merge_details

                result["details"] = merge_details(
                    document["summary"].get("details"), result["details"]
                )
                if {p["id"] for p in result["final"]} != {
                    p["id"] for p in document["summary"]["participants"]
                }:
                    raise ValueError("Different stat participants")
                _atomic_json(cache, result)
                return self.send_json(200, result)
            except OSError, ValueError, KeyError:
                if valid_prior:
                    return self.send_json(200, prior)
                return self.send_json(
                    503,
                    {
                        "error": "Additional recorded counters could not be loaded. Replay-derived stats remain available."
                    },
                )
        locations = re.fullmatch(r"/api/matches/([A-Z0-9]+_\d+)/positions", self.path)
        if locations:
            path = HERE / "cache/matches" / (locations[1] + ".json")
            document = _read_json(path, None)
            if not document:
                return self.send_json(404, {"error": "Match is not in the library"})
            if document["summary"].get("mapId") != 12:
                return self.send_json(
                    200, {"mapId": document["summary"].get("mapId"), "events": []}
                )
            try:
                position_cache = HERE / "cache/positions" / (locations[1] + ".json")
                cached = _read_json(position_cache, None)
                if cached and cached.get("schema") == "league-killmap/v1":
                    return self.send_json(200, cached)
                if not document["eliminations"].get("positionSource"):
                    from match_history.storage.backend import elimination_positions

                    timeline = self.server.backend.timeline(locations[1])
                    elimination_positions(document, timeline)
                events = [
                    {k: e[k] for k in ("time", "killer", "victim", "assists", "position") if k in e}
                    for e in document["eliminations"]["events"]
                ]
                result = {
                    "schema": "league-killmap/v1",
                    "matchId": locations[1],
                    "mapId": 12,
                    "events": events,
                }
                # Independent immutable cache prevents concurrent damage analysis being overwritten.
                from match_history.storage.library import _atomic_json

                _atomic_json(position_cache, result)
                return self.send_json(200, result)
            except OSError, ValueError, KeyError:
                return self.send_json(
                    503,
                    {
                        "error": "Could not load elimination locations. Keep League signed in and try again."
                    },
                )
        route = re.fullmatch(r"/api/matches/([A-Z0-9]+_\d+)/analyze", self.path)
        if not route:
            return self.send_json(404, {"error": "Unknown action"})
        index = _read_json(HERE / "cache/index.json", {"matches": []})
        if not any(m["matchId"] == route[1] for m in index["matches"]):
            return self.send_json(404, {"error": "Match is not in the library"})
        try:
            self.server.imports.enqueue(route[1])
        except OSError:
            return self.send_json(503, {"error": "Could not save the import request."})
        self.send_json(202, {"matchId": route[1], "status": "queued"})

    def do_GET(self):
        route = posixpath.normpath(urllib.parse.unquote(urllib.parse.urlsplit(self.path).path))
        if route in ("/api/decoder-lab", "/api/decoder-lab/latest"):
            if not hasattr(self.server, "lab"):
                return self.send_json(404, {"error": "Not found"})
            try:
                result = self.server.lab.snapshot()
                if route.endswith("/latest"):
                    result = {
                        **result,
                        "models": [],
                        "items": [],
                        "coverage": {},
                        "questions": [
                            q for q in result["questions"] if q["match"] == result["latest"]
                        ],
                    }
                return self.send_json(200, result)
            except ValueError, OSError:
                return self.send_json(503, {"error": "Could not read local answers."})
        if route.startswith("/decoder-lab/"):
            return self.send_json(404, {"error": "Not found"})
        if route == "/api/profile/league-installation":
            return self.send_json(200, {"directory": league_installation_directory()})
        artwork = re.fullmatch(r"/api/artwork/([A-Za-z0-9]{1,40})/([0-9]{1,9})\.jpg", route)
        if artwork:
            from match_history.storage.skin_art import artwork_path

            try:
                path = artwork_path(HERE, artwork[1], int(artwork[2]))
                body = path.read_bytes()
            except OSError, ValueError:
                return self.send_error(404, "Artwork unavailable")
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        revision_match = re.fullmatch(
            r"/api/matches/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})/events", route
        )
        if revision_match or route == "/api/import-events":
            match_id = revision_match[1] if revision_match else None
            if match_id and not (HERE / "cache/matches" / (match_id + ".json")).is_file():
                return self.send_json(404, {"error": "Match is not in the library"})
            from queue import Empty

            from match_history.storage.match_updates import subscribe

            with subscribe(HERE / "cache/matches" / "*") as updates:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while True:
                        index = _read_json(HERE / "cache/index.json", {"matches": []})
                        report_day = time.gmtime()[:3]
                        progress = (
                            self.server.imports.report(index, self.server.acquirer)
                            if hasattr(self.server, "imports")
                            else {"matches": {}}
                        )
                        payload = (
                            {
                                "revision": match_revision(match_id, HERE),
                                "progress": progress["matches"].get(match_id),
                            }
                            if match_id
                            else {**progress, "indexRevision": index.get("updatedAt")}
                        )
                        self.wfile.write(("data: " + json.dumps(payload) + "\n\n").encode())
                        self.wfile.flush()
                        while True:
                            try:
                                updates.get(timeout=15)
                                break
                            except Empty:
                                if not match_id and time.gmtime()[:3] != report_day:
                                    break
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                except BrokenPipeError, ConnectionResetError, ConnectionAbortedError:
                    pass
            return
        match_api = re.fullmatch(r"/api/matches/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})", route)
        if match_api:
            for _ in range(3):
                revision = match_revision(match_api[1], HERE)
                document = _read_json(HERE / "cache/matches" / (match_api[1] + ".json"), {})
                if (
                    document.get("schema") != "league-match/v1"
                    or document.get("matchId") != match_api[1]
                ):
                    return self.send_json(404, {"error": "Match is not in the library"})
                data = match_data(document, HERE)
                if hasattr(self.server, "lab"):
                    try:
                        data["localGrants"] = self.server.lab.snapshot()["predictions"].get(
                            match_api[1], []
                        )
                    except OSError, ValueError:
                        pass
                if revision == match_revision(match_api[1], HERE):
                    data["revision"] = revision
                    return self.send_json(200, data)
            return self.send_json(503, {"error": "Match analysis is updating. Please try again."})
        if route in ("/", "/history.html", "/settings.html") or re.fullmatch(
            r"/matches/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html", route
        ):
            match_route = re.fullmatch(
                r"/matches/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html", route
            )
            if match_route and not (HERE / "cache/matches" / (match_route[1] + ".json")).is_file():
                return self.send_json(404, {"error": "Match is not in the library"})
            shell = HERE / "renderer/index.html"
            if not shell.is_file():
                return self.send_json(
                    503, {"error": "Build the renderer with pnpm build before starting the app."}
                )
            body = shell.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if os.environ.get("MATCH_HISTORY_PACKAGED") == "1":
            public = route in (
                "/cache/index.json",
                "/api/health",
                "/api/import-status",
                "/api/summoner",
            ) or route.startswith(("/assets/", "/renderer/"))
            if not public:
                return self.send_json(404, {"error": "Not found"})
        if route == "/api/summoner":
            return self.send_json(200, {"name": self.server.client.state.get("summonerName")})
        if self.path == "/api/import-status":
            index = _read_json(HERE / "cache/index.json", {"matches": []})
            try:
                result = self.server.imports.report(index, self.server.acquirer)
            except OSError:
                return self.send_json(503, {"error": "Could not save import progress."})
            result["syncSince"] = self.server.client.state.get("syncSince")
            result["lastSync"] = self.server.client.state.get("lastSync")
            return self.send_json(200, result)
        if self.path == "/api/health":
            body = json.dumps(
                {
                    "service": "match-history",
                    "ready": (HERE / "cache/index.json").exists(),
                    "root": str(HERE),
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def handle_one_request(self):
        try:
            return super().handle_one_request()
        except Exception as error:
            import traceback

            from match_history.storage.diagnostics import append_event

            try:
                append_event(
                    HERE,
                    {
                        "kind": "backend-request",
                        "page": getattr(self, "path", ""),
                        "message": str(error),
                        "stack": traceback.format_exc(),
                    },
                )
            except OSError:
                pass
            raise

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass


def research_enabled():
    if os.environ.get("MATCH_HISTORY_PACKAGED") == "1":
        return (HERE / "match_history/research.enabled").is_file()
    return os.environ.get("MATCH_HISTORY_RESEARCH") == "1"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    server = ReplayHTTPServer(
        ("127.0.0.1", args.port), functools.partial(Handler, directory=str(HERE))
    )
    library = ReplayLibrary(HERE, FOLDERS, decoder=decode_replay)
    client = ClientHistory(
        bind_account=os.environ.get("MATCH_HISTORY_PACKAGED") == "1",
        require_account_link=os.environ.get("MATCH_HISTORY_REQUIRE_ACCOUNT_LINK") == "1",
    )
    backend = Backend()
    postgame = PostgameCapture(HERE, client)
    acquirer = ReplayAcquirer(
        client, state_directory(HERE) / "replay-acquisition-state.json", FOLDERS
    )
    requests = ImportRequests(HERE / "cache/manual-imports.json")
    if research_enabled():
        from match_history.storage.decoder_lab import DecoderLab

        server.lab = DecoderLab(HERE)
    server.imports = requests
    server.acquirer = acquirer
    server.client = client
    server.backend = backend

    def sync_now():
        result = client.refresh(force=True)
        if result.get("status") != "client_offline":
            library.refresh_index(result.get("changedIds", []))
        return result

    server.sync_now = sync_now
    if args.once:
        refresh(library, client, backend, acquirer, requests)
        return

    def download_watch():
        while True:
            try:
                result = client.refresh()
                if client.bind_account and result.get("status") in {
                    "account_unbound",
                    "client_offline",
                    "baseline_recorded",
                    "account_mismatch",
                }:
                    time.sleep(2)
                    continue
                postgame.tick()
                library.refresh_index(result.get("changedIds", []))
                index = _read_json(HERE / "cache/index.json", {"matches": []})
                acquire_new(index, client, acquirer, requests)
            except Exception as error:
                print("Replay download:", type(error).__name__, str(error), flush=True)
            time.sleep(2)

    def watch():
        while True:
            try:
                library.replay_dirs = tuple(acquirer.roots)
                refresh(library, client, backend, None, requests, sync_client=False)
                if hasattr(server, "lab"):
                    server.lab.scan()
            except Exception as error:
                print("Import refresh failed:", type(error).__name__, str(error), flush=True)
            time.sleep(15)

    threading.Thread(target=download_watch, daemon=True).start()
    threading.Thread(target=watch, daemon=True).start()
    print(f"Replay library: http://127.0.0.1:{args.port}/history.html", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
