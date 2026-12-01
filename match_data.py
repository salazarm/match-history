"""Project normalized replay evidence into the versioned renderer API."""

import json
import os
import pathlib
import urllib.request
from functools import lru_cache

from damage_counters import add_counter

HERE = pathlib.Path(__file__).resolve().parent


def match_revision(match_id, root=None):
    root = pathlib.Path(root) if root is not None else HERE
    paths = [root / "cache" / folder / (match_id + ".json") for folder in ("matches", "stats")]
    return ":".join(
        f"{p.stat().st_mtime_ns}-{p.stat().st_size}" if p.exists() else "0" for p in paths
    )


@lru_cache(maxsize=256)
def cache_champion_portrait(champion):
    folder = HERE / "assets" / "champions"
    folder.mkdir(exist_ok=True)
    path = folder / (champion + ".png")
    if not path.exists():
        if os.environ.get("RIFT_PACKAGED") == "1":
            return None
        try:
            with urllib.request.urlopen(
                "https://ddragon.leagueoflegends.com/cdn/16.23.1/img/champion/" + champion + ".png",
                timeout=12,
            ) as response:
                image = response.read()
            if not image.startswith(b"\x89PNG"):
                raise ValueError("Portrait is not PNG")
            path.write_bytes(image)
        except Exception:
            return None
    return path


def match_data(document, root=None):
    root = pathlib.Path(root) if root is not None else HERE
    if document["schema"] != "league-match/v1":
        raise ValueError("Unsupported normalized schema")
    summary = document["summary"]
    self_player = next(
        (p for p in summary["participants"] if p["id"] == summary.get("selfParticipantId")), None
    )
    sums = {p["id"]: 0.0 for p in summary["participants"]}
    for e in document["damage"]["events"]:
        sums[e["source"]] = add_counter(sums[e["source"]], e["amount"])
    if document["damage"].get("representation") == "samples":
        for sample in document["damage"]["samples"]:
            sums[sample["participantId"]] = sample["cumulativeDamage"]
    players = [
        {
            "id": p["id"],
            "champion": p["champion"],
            "summoner": p["summonerName"].split("#", 1)[0],
            "isSelf": p["id"] == summary.get("selfParticipantId"),
            "tag": "",
            "team": str(p["team"]),
            "kills": p["kills"],
            "deaths": p["deaths"],
            "assists": p.get("assists"),
            "expected": p["championDamage"],
            "decoded": sums[p["id"]],
        }
        for p in summary["participants"]
    ]
    for player in players:
        cache_champion_portrait(player["champion"])
    item_path = HERE / "assets" / "items-16.15.json"
    item_names = (
        {
            key: value["name"]
            for key, value in json.loads(item_path.read_text(encoding="utf-8"))["data"].items()
        }
        if item_path.exists()
        else {}
    )
    data = {
        "matchId": document["matchId"],
        "mapId": summary.get("mapId"),
        "queueId": summary.get("queueId"),
        "playedAt": summary.get("playedAt"),
        "matchDetails": summary.get("details"),
        "analysisReady": document["damage"].get("status") != "unavailable",
        "positionSource": document["eliminations"].get("positionSource"),
        "result": ("victory" if self_player["win"] else "defeat")
        if self_player is not None
        else None,
        "file": document["matchId"].replace("_", "-") + ".rofl",
        "version": document["source"]["build"],
        "duration": summary["durationSeconds"],
        "players": players,
        "events": [
            [
                e["time"],
                e["source"],
                e["target"],
                e["amount"],
                e.get("kind"),
                e.get("instanceKind", "unknown"),
            ]
            for e in document["damage"]["events"]
        ],
        "itemTrackers": document.get("analysis", {}).get("itemTrackers"),
        "augmentDamage": document.get("analysis", {}).get("augmentDamage"),
        "augmentTrackers": document.get("analysis", {}).get("augmentTrackers"),
        "nativeAttributes": document.get("analysis", {}).get("nativeAttributes"),
        "progression": document.get("progression", {}),
        "eliminations": document["eliminations"]["events"],
        "eliminationValidation": document["eliminations"].get("validation", {}),
        "ks": document.get("analysis", {}).get("ks", {}),
        "spikes": document.get("analysis", {}).get("spikes", []),
        "itemNames": item_names,
        "validation": document["damage"]["validation"],
        "damageSamples": document["damage"].get("samples", [])
        if document["damage"].get("representation") == "samples"
        else [],
        "sampleIntervalSeconds": document["damage"].get("sampleIntervalSeconds", 0),
    }
    data["revision"] = match_revision(document["matchId"], root)
    stats_path = root / "cache/stats" / (document["matchId"] + ".json")
    if stats_path.exists():
        stats = json.loads(stats_path.read_text(encoding="utf8"))
        if (
            stats.get("schema") == "league-advanced-stats/v1"
            and stats.get("matchId") == document["matchId"]
            and {p["id"] for p in stats.get("final", [])} == {p["id"] for p in players}
        ):
            from match_details import merge_details

            if stats.get("details"):
                stats["details"] = merge_details(summary.get("details"), stats["details"])
            data["advancedStats"] = stats
    from augment_stat_bonuses import analyze_stat_bonuses

    data["augmentStatBonuses"] = analyze_stat_bonuses(document, data.get("advancedStats", {}))
    return data
