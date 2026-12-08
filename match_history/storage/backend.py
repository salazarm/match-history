"""Read and normalize Riot's authenticated match timelines, without storing credentials."""

import collections
import copy
import gzip
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC

from match_history.analysis.spikes import analyze_spikes
from match_history.league.client_history import ClientHistory
from match_history.league.match_details import (
    merge_details,
    normalize_detail_events,
    normalize_details,
    remap_details,
)
from match_history.runtime_paths import APP_ROOT
from match_history.storage.library import _atomic_json, _read_json, publish_match

HERE = APP_ROOT


def elimination_positions(document, timeline):
    """Attach only exact timeline kill matches; never substitute frame positions."""
    if str(timeline.get("gameId")) != document["matchId"].split("_", 1)[1]:
        raise ValueError("Different position timeline game")
    positions = {}
    for frame in timeline.get("frames", []):
        for event in frame.get("events", []):
            if event.get("type") != "CHAMPION_KILL":
                continue
            point = event.get("position", {})
            if not all(
                isinstance(point.get(k), (int, float))
                and not isinstance(point[k], bool)
                and math.isfinite(point[k])
                for k in ("x", "y")
            ):
                continue
            key = (round(event["timestamp"]), event["victimId"], event["killerId"] or None)
            positions[key] = {"x": point["x"], "y": point["y"]}
    for event in document["eliminations"]["events"]:
        key = (round(event["time"] * 1000), event["victim"], event["killer"])
        if key in positions:
            event["position"] = positions[key]
    document["eliminations"]["positionSource"] = "riot-match-timeline"
    return document


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        follow = super().redirect_request(req, fp, code, msg, headers, newurl)
        if (
            follow
            and urllib.parse.urlsplit(req.full_url).hostname
            != urllib.parse.urlsplit(newurl).hostname
        ):
            follow.remove_header("Authorization")
        return follow


class Backend:
    def __init__(self):
        self.client = ClientHistory()
        self.token = None
        self.host = None
        self.updated = 0

    def connect(self):
        if self.token and time.time() - self.updated < 1200:
            return
        settings = self.client.request("/client-config/v2/namespace/lol.client_settings")
        host = settings.get("lol.client_settings.account_verification_edge.url")
        parsed = urllib.parse.urlsplit(host or "")
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or not parsed.hostname.endswith((".pvp.net", ".riotgames.com"))
        ):
            raise ValueError("Unexpected Riot backend address")
        self.host = host
        self.token = self.client.request("/entitlements/v1/token")["accessToken"]
        self.updated = time.time()

    def request(self, endpoint):
        self.connect()
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "LeagueOfLegendsClient/16.23.841.8428 (CEF 130)",
        }
        request = urllib.request.Request(urllib.parse.urljoin(self.host, endpoint), headers=headers)
        with urllib.request.build_opener(SafeRedirect()).open(request, timeout=40) as response:
            raw = response.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return json.loads(raw)

    def timeline(self, match_id):
        return self.request(
            "/match-history-query/v3/product/lol/matchId/"
            + urllib.parse.quote(match_id, safe="")
            + "/infoType/details"
        )

    def summary(self, match_id):
        return self.request(
            "/match-history-query/v3/product/lol/matchId/"
            + urllib.parse.quote(match_id, safe="")
            + "/infoType/summary"
        )


def enrich_summary(document, raw, current_id=None):
    if str(raw["gameId"]) != document["matchId"].split("_", 1)[1]:
        raise ValueError("Different summary game")
    catalog = json.loads((HERE / "assets" / "champions.json").read_text(encoding="utf-8"))["data"]
    champions = {int(p["key"]): key for key, p in catalog.items()}
    players = []
    self_id = None
    for p in raw["participants"]:
        identity = p["participantId"]
        champion = champions.get(p["championId"], p["championName"])
        players.append(
            {
                "id": identity,
                "champion": champion,
                "summonerName": p.get("riotIdGameName")
                or p.get("summonerName")
                or "Unknown player",
                "team": p["teamId"],
                "kills": p["kills"],
                "deaths": p["deaths"],
                "assists": p["assists"],
                "championDamage": p["totalDamageDealtToChampions"],
                "win": p["win"],
            }
        )
        if current_id is not None and str(p.get("summonerId")) == str(current_id):
            self_id = identity
    prior = {p["id"]: p for p in document["summary"]["participants"]}
    if len(prior) > 1:
        for p in players:
            previous = prior.get(p["id"])
            if (
                previous is None
                or previous["champion"].lower() != p["champion"].lower()
                or previous["championDamage"] != p["championDamage"]
            ):
                raise ValueError("Backend/replay participant summary mismatch")
    result = copy.deepcopy(document)
    from datetime import datetime

    details = normalize_details(raw)
    prior_details = remap_details(document["summary"].get("details"), prior.values(), players)
    result["summary"].update(
        details=merge_details(prior_details, details),
        participants=players,
        playedAt=datetime.fromtimestamp(raw["gameCreation"] / 1000, UTC).isoformat(),
        queueId=raw.get("queueId"),
        mapId=raw.get("mapId"),
    )
    if self_id is not None:
        result["summary"]["selfParticipantId"] = self_id
    return result


def normalize_timeline(document, timeline):
    """Keep sampled counters distinct from timestamped damage events."""
    result = copy.deepcopy(document)
    summary = result["summary"]
    ids = {p["id"] for p in summary["participants"]}
    if str(timeline.get("gameId")) != result["matchId"].split("_", 1)[1]:
        raise ValueError("Backend returned a different game")
    backend_ids = {p["participantId"] for p in timeline["participants"]}
    if ids != backend_ids:
        raise ValueError("Backend participant map differs from match summary")
    samples = []
    kills = []
    levels = []
    purchases = []
    last = {}
    previous = {}
    assist_counts = collections.Counter()
    for frame in timeline["frames"]:
        at = frame["timestamp"] / 1000
        for key, state in frame["participantFrames"].items():
            participant = int(key)
            amount = state["damageStats"]["totalDamageDoneToChampions"]
            if participant not in ids or amount < previous.get(participant, 0):
                raise ValueError("Invalid cumulative damage counter")
            samples.append({"time": at, "participantId": participant, "cumulativeDamage": amount})
            previous[participant] = amount
            last[participant] = amount
            levels.append({"time": at, "participantId": participant, "level": state["level"]})
        for event in frame["events"]:
            when = event["timestamp"] / 1000
            if event["type"] == "CHAMPION_KILL":
                killer = event["killerId"] or None
                victim = event["victimId"]
                assists = event.get("assistingParticipantIds", [])
                if (
                    victim not in ids
                    or killer is not None
                    and killer not in ids
                    or any(p not in ids for p in assists)
                ):
                    raise ValueError("Unresolved elimination participant")
                kills.append(
                    {
                        "time": when,
                        "killer": killer,
                        "victim": victim,
                        "assists": assists,
                        "damageReceived": copy.deepcopy(event.get("victimDamageReceived", [])),
                        "teamfightDamageReceived": copy.deepcopy(
                            event.get("victimTeamfightDamageReceived", [])
                        ),
                        "damageContributionScope": "death-recap",
                    }
                )
                assist_counts.update(assists)
            elif event["type"] == "LEVEL_UP":
                levels.append(
                    {"time": when, "participantId": event["participantId"], "level": event["level"]}
                )
            elif event["type"] == "ITEM_PURCHASED":
                purchases.append(
                    {
                        "time": when,
                        "participantId": event["participantId"],
                        "itemId": event["itemId"],
                        "action": "purchase",
                    }
                )
    kill_counts = collections.Counter(e["killer"] for e in kills)
    death_counts = collections.Counter(e["victim"] for e in kills)
    damage_checks = []
    kda_checks = []
    for p in summary["participants"]:
        observed = [kill_counts[p["id"]], death_counts[p["id"]], assist_counts[p["id"]]]
        recorded = [p["kills"], p["deaths"], p["assists"]]
        kda_checks.append(
            {
                "participantId": p["id"],
                "recorded": recorded,
                "observed": observed,
                "matches": observed == recorded,
            }
        )
        damage_checks.append(
            {
                "participantId": p["id"],
                "recorded": p["championDamage"],
                "decoded": last.get(p["id"]),
                "matches": last.get(p["id"]) == p["championDamage"],
            }
        )
    if not all(c["matches"] for c in damage_checks):
        raise ValueError("Timeline damage totals differ from match summary")
    summary["durationSeconds"] = max(summary["durationSeconds"], max(e["time"] for e in samples))
    # Preserve verified high-resolution replay damage, but add complete backend KDA/context.
    if (
        result["damage"]["status"] != "available"
        or result["damage"].get("representation") == "samples"
    ):
        event_evidence = result["damage"].get("events", [])
        result["damage"] = {
            "status": "available",
            "representation": "samples",
            "events": [],
            "samples": samples,
            "sampleIntervalSeconds": timeline["frameInterval"] / 1000,
            "source": "riot-match-timeline",
            "validation": {"status": "passed", "participants": damage_checks},
        }
        if event_evidence:
            result["damage"]["eventEvidence"] = event_evidence
    else:
        result["damage"]["samples"] = samples
    kda_verified = all(c["matches"] for c in kda_checks)
    result["eliminations"] = {
        "status": "available" if kda_verified else "partial",
        "events": kills,
        "source": "riot-match-timeline",
        "validation": {
            "status": "passed" if kda_verified else "mismatch",
            "kdaVerified": kda_verified,
            "participants": kda_checks,
        },
    }
    elimination_positions(result, timeline)
    result["progression"] = {
        "status": "partial",
        "events": sorted(levels, key=lambda e: e["time"]),
        "purchases": purchases,
        "source": "riot-match-timeline",
    }
    if "details" in summary:
        summary["details"]["events"] = normalize_detail_events(timeline, ids)
    result["source"]["timelineProvider"] = "riot-match-timeline/v1"
    result["source"]["timelineAdapterRevision"] = "1"
    result["source"]["contributionAdapterRevision"] = "1"
    if result["damage"].get("representation") != "samples":
        result.setdefault("analysis", {}).update(spikes=analyze_spikes(result))
        for spike in result["analysis"]["spikes"]:
            spike["recentPurchases"] = [
                e
                for e in purchases
                if e["participantId"] == spike["participantId"]
                and spike["start"] - 90 <= e["time"] <= spike["start"]
            ]
    else:
        result.setdefault("analysis", {}).update(spikes=sampled_spikes(result))
    from match_history.analysis.ks import analyze_ks

    result["analysis"]["ks"] = analyze_ks(result)
    return result


def sampled_spikes(document):
    """Compare measured interval damage with three prior measured intervals."""
    by_player = collections.defaultdict(list)
    for sample in document["damage"]["samples"]:
        by_player[sample["participantId"]].append(sample)
    candidates = []
    progress = document["progression"]
    kills = document["eliminations"]["events"]
    for player in document["summary"]["participants"]:
        points = sorted(by_player[player["id"]], key=lambda p: p["time"])
        intervals = []
        for before, after in zip(points, points[1:]):
            duration = after["time"] - before["time"]
            if duration <= 0:
                continue
            amount = after["cumulativeDamage"] - before["cumulativeDamage"]
            intervals.append(
                {
                    "start": before["time"],
                    "end": after["time"],
                    "damage": amount,
                    "dps": amount / duration,
                }
            )
        own = []
        for i, interval in enumerate(intervals):
            if (
                i < 1
                or interval["damage"] < 500
                or interval["damage"] < player["championDamage"] * 0.02
            ):
                continue
            past = intervals[max(0, i - 3) : i]
            baseline = sum(p["damage"] for p in past) / (past[-1]["end"] - past[0]["start"])
            if baseline > 0 and interval["dps"] < baseline * 2:
                continue
            level = next(
                (
                    e["level"]
                    for e in reversed(progress["events"])
                    if e["participantId"] == player["id"] and e["time"] <= interval["start"]
                ),
                None,
            )
            own.append(
                {
                    **interval,
                    "participantId": player["id"],
                    "baselineDps": baseline,
                    "ratio": interval["dps"] / baseline if baseline else None,
                    "resolutionSeconds": document["damage"]["sampleIntervalSeconds"],
                    "eliminations": sum(
                        e["killer"] == player["id"]
                        and interval["start"] <= e["time"] <= interval["end"]
                        for e in kills
                    ),
                    "progression": {"level": level},
                    "recentPurchases": [
                        e
                        for e in progress["purchases"]
                        if e["participantId"] == player["id"]
                        and interval["start"] - 90 <= e["time"] <= interval["start"]
                    ],
                }
            )
        candidates.extend(sorted(own, key=lambda p: p["damage"], reverse=True)[:5])
    return sorted(candidates, key=lambda p: p["damage"], reverse=True)[:12]


def import_match(backend, path, current_id=None):
    document = _read_json(path, {})
    if document.get("source", {}).get("timelineProvider") == "riot-match-timeline/v1":
        return {"matchId": document["matchId"], "status": "cached"}
    raw = backend.summary(document["matchId"])
    enriched = enrich_summary(document, raw, current_id)
    normalized = normalize_timeline(enriched, backend.timeline(document["matchId"]))
    publish_match(path, normalized)
    return {
        "matchId": document["matchId"],
        "status": "imported",
        "representation": normalized["damage"].get("representation", "events"),
    }


def import_batch(backend, current_id=None, limit=24, *, match_ids=None):
    from concurrent.futures import ThreadPoolExecutor

    state_path = HERE / "cache" / "backend-progress.json"
    prior = _read_json(state_path, {})
    errors = prior.get("errors", {})
    pending = []
    for path in (HERE / "cache" / "matches").glob("*.json"):
        if match_ids is not None and path.stem not in match_ids:
            continue
        doc = _read_json(path, {})
        if doc.get("source", {}).get("timelineProvider") == "riot-match-timeline/v1":
            continue
        last = errors.get(doc.get("matchId"), {}).get("at", 0)
        if time.time() - last < 3600:
            continue
        pending.append(path)
    pending.sort(key=lambda p: p.name, reverse=True)
    if not pending:
        return {"imported": 0, "remaining": 0, "failed": len(errors)}
    backend.connect()

    def work(path):
        try:
            return import_match(backend, path, current_id)
        except Exception as error:
            return {
                "matchId": path.stem,
                "status": "failed",
                "code": getattr(error, "code", None),
                "reason": str(error) if isinstance(error, ValueError) else type(error).__name__,
            }

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(work, pending[:limit]))
    for result in results:
        if result["status"] == "failed":
            errors[result["matchId"]] = {**result, "at": time.time()}
        else:
            errors.pop(result["matchId"], None)
    report = {
        "imported": sum(r["status"] == "imported" for r in results),
        "remaining": max(0, len(pending) - limit),
        "failed": len(errors),
        "errors": errors,
        "updatedAt": time.time(),
    }
    _atomic_json(state_path, report)
    return {k: v for k, v in report.items() if k != "errors"}
