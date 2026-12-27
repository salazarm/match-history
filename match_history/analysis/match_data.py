"""Project normalized replay evidence into the versioned renderer API."""

import json
import os
import pathlib
import urllib.request
from functools import lru_cache

from match_history.analysis.augment_damage import analyze_augment_damage, heavy_hitter_hits
from match_history.analysis.augment_trackers import attach_recorded_trackers
from match_history.analysis.damage_counters import add_counter
from match_history.analysis.damage_origin import refresh_cached_origins
from match_history.replay.packets.tracker_records_16_24 import BUILDS as TRACKER_BUILDS
from match_history.replay.replay_augment_trackers import (
    HEARTSTEEL_STICKER_BUILDS,
    project_pandora_replacements,
)
from match_history.replay.replay_augment_trackers import REVISION as TRACKER_REVISION
from match_history.replay.replay_casts import BUILD, replay_casts
from match_history.replay.replay_items import collector_bonus_gold, observed_item_damage
from match_history.runtime_paths import APP_ROOT

HERE = APP_ROOT


def match_revision(match_id, root=None):
    root = pathlib.Path(root) if root is not None else HERE
    paths = [
        root / "cache" / folder / (match_id + ".json") for folder in ("matches", "stats", "offers")
    ]
    return ":".join(
        f"{p.stat().st_mtime_ns}-{p.stat().st_size}" if p.exists() else "0" for p in paths
    )


@lru_cache(maxsize=256)
def cache_champion_portrait(champion):
    folder = HERE / "assets" / "champions"
    folder.mkdir(exist_ok=True)
    path = folder / (champion + ".png")
    if not path.exists():
        if os.environ.get("MATCH_HISTORY_PACKAGED") == "1":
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
    document = refresh_cached_origins(document)
    prior_trackers = document.get("analysis", {}).get("augmentTrackers")
    relative = document.get("source", {}).get("archivePath")
    if (
        (
            prior_trackers
            or document["source"].get("build") in TRACKER_BUILDS
            and document["summary"].get("queueId") == 2400
        )
        and (prior_trackers or {}).get("revision") != TRACKER_REVISION
        and document["source"].get("build") in HEARTSTEEL_STICKER_BUILDS | TRACKER_BUILDS
        and isinstance(relative, str)
    ):
        replay = (root / relative).resolve()
        if replay.is_relative_to((root / "replays").resolve()) and replay.is_file():
            refreshed = {**document, "analysis": dict(document.get("analysis", {}))}
            trackers = attach_recorded_trackers(refreshed, replay)
            if trackers.get("status") in ("available", "partial"):
                document = refreshed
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
            "incompleteDamage": p["id"]
            in document["damage"]["validation"].get("partialParticipants", []),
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
    heavy_hitter_attacks = heavy_hitter_hits(document)
    casts = replay_casts(document, root, heavy_hitter_attacks=heavy_hitter_attacks)
    recorded_item_trackers = casts.pop("recordedItemTrackers", None) if casts is not None else None
    item_damage = observed_item_damage(document)
    protected_allies = {}
    if casts is not None:
        item_damage.update(casts.pop("elixirDamage"))
        item_damage.update(casts.pop("periodicItemDamage"))
        for index, attributed in casts.pop("titanicDamage").items():
            item_damage.setdefault(index, attributed)
        for index, attributed in casts.pop("bladeDamage").items():
            item_damage.setdefault(index, attributed)
        for index, attributed in casts.pop("spellbladeDamage").items():
            item_damage.setdefault(index, attributed)
        for index, attributed in casts.pop("energizedDamage").items():
            item_damage.setdefault(index, attributed)
        for index, attributed in casts.pop("sunfireDamage").items():
            item_damage.setdefault(index, attributed)
        unending_damage = casts.pop("unendingDamage")
        healing = []
        for pulse in casts["unendingHealing"]:
            indices = pulse.pop("eventIndices")
            if any(index in item_damage for index in indices):
                continue
            healing.append(pulse)
            item_damage.update((index, unending_damage[index]) for index in indices)
        casts["unendingHealing"] = healing
        for index, attributed in casts.pop("ragebladeDamage").items():
            item_damage.setdefault(index, attributed)
        protected_allies = casts.pop("knightsVowAllies")
    augment_damage = document.get("analysis", {}).get("augmentDamage")
    bees_indices = set(casts.pop("beesDamageIndices", ())) if casts else set()
    en_passant_indices = set(casts.pop("enPassantIndices", ())) if casts else set()
    if (summary.get("details") or {}).get("players") and document["damage"].get("events"):
        augment_damage = analyze_augment_damage(
            document,
            include_events=True,
            casts=casts["events"] if casts else (),
            bees_indices=bees_indices.difference(item_damage),
            en_passant_indices=en_passant_indices.difference(item_damage),
            heavy_hitter_indices={
                hit["recordedDamageIndex"]
                for player in (casts["heavyHitter"] if casts else ())
                for hit in player["hits"]
                if "recordedDamageIndex" in hit
            },
        )
    data = {
        "matchId": document["matchId"],
        "mapId": summary.get("mapId"),
        "queueId": summary.get("queueId"),
        "playedAt": summary.get("playedAt"),
        "matchDetails": summary.get("details"),
        "analysisReady": document["damage"].get("status") != "unavailable",
        "positionSource": document["eliminations"].get("positionSource"),
        "collectorBonusGold": collector_bonus_gold(
            document, (recorded_item_trackers or {}).get("collectorOwnership")
        )
        if document["source"].get("build") == BUILD
        else [],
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
                item_damage[index][1] if index in item_damage else e.get("effectName"),
            ]
            for index, e in enumerate(document["damage"]["events"])
        ],
        "itemDamage": [
            {
                "eventIndex": index,
                "itemId": item_id,
                "participantId": owner,
                **(
                    {"protectedParticipantId": protected_allies[index]}
                    if index in protected_allies
                    else {}
                ),
            }
            for index, (item_id, _, owner) in item_damage.items()
        ],
        "itemTrackers": recorded_item_trackers or document.get("analysis", {}).get("itemTrackers"),
        "augmentDamage": augment_damage,
        "heavyHitterAutos": {
            str(owner): [time for time, _ in hits] for owner, hits in heavy_hitter_attacks.items()
        },
        "augmentTrackers": project_pandora_replacements(
            document.get("analysis", {}).get("augmentTrackers")
        ),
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
    if self_player and summary.get("queueId") == 2400:
        from match_history.analysis.augment_choices import confirmed_choices

        choices = confirmed_choices(root, document, self_player["id"])
        if choices:
            data["augmentChoices"] = choices
    data["revision"] = match_revision(document["matchId"], root)
    if casts is not None:
        data["casts"] = casts
    elif document["damage"].get("validation", {}).get("status") == "passed" or document["damage"][
        "validation"
    ].get("partialParticipants"):
        if verified_casts := document.get("analysis", {}).get("verifiedCasts"):
            data["casts"] = verified_casts
    stats_path = root / "cache/stats" / (document["matchId"] + ".json")
    if stats_path.exists():
        stats = json.loads(stats_path.read_text(encoding="utf8"))
        if (
            stats.get("schema") == "league-advanced-stats/v1"
            and stats.get("matchId") == document["matchId"]
            and {p["id"] for p in stats.get("final", [])} == {p["id"] for p in players}
        ):
            from match_history.league.match_details import merge_details

            if stats.get("details"):
                stats["details"] = merge_details(summary.get("details"), stats["details"])
            data["advancedStats"] = stats
    from match_history.analysis.augment_stat_bonuses import analyze_stat_bonuses

    data["augmentStatBonuses"] = analyze_stat_bonuses(document, data.get("advancedStats", {}))
    return data
