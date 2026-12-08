"""Versioned supplemental observations for replay-driven stat reconstruction."""

import math

from match_history.league.match_details import normalize_details


def numeric_fields(value):
    return {
        key: number
        for key, number in value.items()
        if isinstance(number, (int, float))
        and not isinstance(number, bool)
        and math.isfinite(number)
    }


def normalize_stats(match_id, summary, timeline):
    game_id = match_id.split("_", 1)[1]
    if str(summary.get("gameId")) != game_id or str(timeline.get("gameId")) != game_id:
        raise ValueError("Statistics belong to a different match")
    ids = {p["participantId"] for p in summary["participants"]}
    if ids != {p["participantId"] for p in timeline["participants"]}:
        raise ValueError("Statistics participant maps differ")
    ignored = {
        "summonerId",
        "summonerLevel",
        "profileIcon",
        "championId",
        "participantId",
        "teamId",
    }
    final = [
        {
            "id": p["participantId"],
            "values": {k: v for k, v in numeric_fields(p).items() if k not in ignored},
        }
        for p in summary["participants"]
    ]
    snapshots = []
    for frame in timeline["frames"]:
        people = []
        for key, p in frame["participantFrames"].items():
            identity = int(key)
            if identity not in ids:
                raise ValueError("Unknown statistics participant")
            values = {k: v for k, v in numeric_fields(p).items() if k != "participantId"}
            values.update(numeric_fields(p.get("damageStats", {})))
            values.update(numeric_fields(p.get("championStats", {})))
            if "timeEnemySpentControlled" in values:
                values["totalTimeCCDealt"] = values["timeEnemySpentControlled"] / 1000
            people.append({"id": identity, "values": values})
        snapshots.append({"time": frame["timestamp"] / 1000, "players": people})
    snapshots.sort(key=lambda frame: frame["time"])
    return {
        "schema": "league-advanced-stats/v1",
        "matchId": match_id,
        "mapId": summary.get("mapId"),
        "final": final,
        "snapshots": snapshots,
        "source": "riot-match-observations",
        "details": normalize_details(summary, timeline),
    }
