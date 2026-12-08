"""Normalize final loadouts and selected progression events from League match data."""

import math
import re
from collections import defaultdict
from datetime import UTC, datetime

SCHEMA = "league-match-details/v1"

# These are scoreboard or comparison counters. Identity, profile, and internal
# telemetry fields are outside the normalized review contract.
COUNTERS = frozenset(
    """
    kills deaths assists largestKillingSpree killingSprees largestMultiKill doubleKills
    tripleKills quadraKills pentaKills totalTimeCCDealt timeCCingOthers totalTimeSpentDead
    longestTimeSpentLiving totalDamageDealtToChampions physicalDamageDealtToChampions
    magicDamageDealtToChampions trueDamageDealtToChampions totalDamageDealt physicalDamageDealt
    magicDamageDealt trueDamageDealt largestCriticalStrike damageDealtToTurrets
    damageDealtToBuildings damageDealtToObjectives damageDealtToEpicMonsters totalDamageTaken
    physicalDamageTaken magicDamageTaken trueDamageTaken damageSelfMitigated totalHeal
    totalHealsOnTeammates totalDamageShieldedOnTeammates totalUnitsHealed visionScore
    wardsPlaced wardsKilled visionWardsBoughtInGame detectorWardsPlaced sightWardsBoughtInGame
    goldEarned goldSpent totalMinionsKilled neutralMinionsKilled totalAllyJungleMinionsKilled
    totalEnemyJungleMinionsKilled itemsPurchased consumablesPurchased turretKills turretTakedowns
    inhibitorKills inhibitorTakedowns dragonKills baronKills objectivesStolen
    objectivesStolenAssists champLevel champExperience spell1Casts spell2Casts spell3Casts
    spell4Casts summoner1Casts summoner2Casts
""".split()
)
BOOLEAN_COUNTERS = ("firstBloodKill", "firstBloodAssist")
OBJECTIVES = {
    "baron": ("baronKills", "firstBaron"),
    "champion": (None, "firstBlood"),
    "dragon": ("dragonKills", "firstDragon"),
    "horde": ("hordeKills", None),
    "inhibitor": ("inhibitorKills", "firstInhibitor"),
    "riftHerald": ("riftHeraldKills", None),
    "tower": ("towerKills", "firstTower"),
    "voidGator": (None, None),
    "vilemaw": ("vilemawKills", None),
}
ROLE_NAMES = {
    "TOP": "TOP",
    "JUNGLE": "JUNGLE",
    "MIDDLE": "MIDDLE",
    "MID": "MIDDLE",
    "BOTTOM": "BOTTOM",
    "BOT": "BOTTOM",
    "UTILITY": "UTILITY",
    "SUPPORT": "UTILITY",
}
ITEM_EVENTS = {"ITEM_PURCHASED", "ITEM_SOLD", "ITEM_DESTROYED"}
FOOTER_COUNTERS = {
    "GOLD_EARNED": "goldEarned",
    "GOLD_SPENT": "goldSpent",
    "MINIONS_KILLED": "totalMinionsKilled",
    "NEUTRAL_MINIONS_KILLED": "neutralMinionsKilled",
    "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": "totalDamageDealtToChampions",
    "TOTAL_DAMAGE_DEALT": "totalDamageDealt",
    "TOTAL_DAMAGE_TAKEN": "totalDamageTaken",
    "TOTAL_DAMAGE_DEALT_TO_TURRETS": "damageDealtToTurrets",
    "TOTAL_DAMAGE_DEALT_TO_BUILDINGS": "damageDealtToBuildings",
    "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES": "damageDealtToObjectives",
    "TOTAL_DAMAGE_DEALT_TO_EPIC_MONSTERS": "damageDealtToEpicMonsters",
    "TOTAL_DAMAGE_SELF_MITIGATED": "damageSelfMitigated",
    "TOTAL_HEAL": "totalHeal",
    "TOTAL_HEAL_ON_TEAMMATES": "totalHealsOnTeammates",
    "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES": "totalDamageShieldedOnTeammates",
    "VISION_SCORE": "visionScore",
    "WARD_PLACED": "wardsPlaced",
    "WARD_KILLED": "wardsKilled",
    "WARD_PLACED_DETECTOR": "detectorWardsPlaced",
    "VISION_WARDS_BOUGHT_IN_GAME": "visionWardsBoughtInGame",
    "LEVEL": "champLevel",
    "EXP": "champExperience",
    "ITEMS_PURCHASED": "itemsPurchased",
}


def _integer(value, minimum=0):
    return value if type(value) is int and value >= minimum else None


def _number(value):
    if type(value) is int or type(value) is float and math.isfinite(value):
        return value
    return None


def _boolean(value):
    if type(value) is bool:
        return value
    if isinstance(value, str):
        return {"win": True, "fail": False, "leaverfail": False}.get(value.casefold())
    return None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _present(fields):
    return {key: value for key, value in fields.items() if value is not None}


def _match_metadata(raw):
    played_at = None
    try:
        if isinstance(raw.get("gameCreationDate"), str):
            timestamp = datetime.fromisoformat(raw["gameCreationDate"])
            if timestamp.tzinfo is not None:
                played_at = timestamp.isoformat()
        if played_at is None and (creation := _integer(raw.get("gameCreation"), 1)) is not None:
            played_at = datetime.fromtimestamp(creation / 1000, UTC).isoformat()
    except OverflowError, OSError, ValueError:
        pass
    version = re.match(r"\d+\.\d+(?=\.|$)", str(raw.get("gameVersion") or ""))
    mode = raw.get("gameMode")
    return _present(
        {
            "queueId": _integer(raw.get("queueId")),
            "mapId": _integer(raw.get("mapId"), 1),
            "gameMode": mode
            if isinstance(mode, str) and re.fullmatch(r"[A-Z0-9_]{1,48}", mode)
            else None,
            "playedAt": played_at,
            "patch": version.group() if version else None,
        }
    )


def _selection(rune_id, counters):
    identity = _integer(rune_id, 1)
    if identity is None:
        return None
    values = [_number(value) for value in counters]
    return _present(
        {"id": identity, "values": values if any(value is not None for value in values) else None}
    )


def _runes(raw, stats):
    perks = _dict(raw.get("perks"))
    styles = []
    for raw_style in _list(perks.get("styles")):
        style = _dict(raw_style)
        style_id = _integer(style.get("style"), 1)
        if style_id is not None:
            selections = []
            for entry in _list(style.get("selections")):
                rune = _dict(entry)
                selection = _selection(rune.get("perk"), [rune.get(f"var{i}") for i in range(1, 4)])
                if selection is not None:
                    selections.append(selection)
            styles.append({"id": style_id, "selections": selections})
    if not styles:
        for field, indexes in (("perkPrimaryStyle", range(4)), ("perkSubStyle", range(4, 6))):
            style_id = _integer(stats.get(field), 1)
            if style_id is not None:
                selections = []
                for index in indexes:
                    key = f"perk{index}"
                    selection = _selection(
                        stats.get(key), [stats.get(f"{key}Var{i}") for i in range(1, 4)]
                    )
                    if selection is not None:
                        selections.append(selection)
                styles.append({"id": style_id, "selections": selections})
    shards = _present(
        {
            key: _integer(_dict(perks.get("statPerks")).get(key), 1)
            for key in ("offense", "flex", "defense")
        }
    )
    return _present({"styles": styles or None, "shards": shards or None}) or None


def _role(raw):
    team_position = raw.get("teamPosition")
    individual_position = raw.get("individualPosition")
    for position in (team_position, individual_position):
        if isinstance(position, str) and position.upper() in ROLE_NAMES:
            return ROLE_NAMES[position.upper()]
    timeline = _dict(raw.get("timeline"))
    lane = timeline.get("lane")
    if not isinstance(lane, str) or lane.upper() not in ROLE_NAMES:
        return None
    if lane.upper() in ("BOTTOM", "BOT") and timeline.get("role") == "DUO_SUPPORT":
        return "UTILITY"
    return ROLE_NAMES[lane.upper()]


def _player(raw, identity):
    stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else raw
    items = [_integer(stats.get(f"item{i}")) for i in range(7)]
    spells = [_integer(raw.get(f"spell{i}Id", raw.get(f"summoner{i}Id")), 1) for i in (1, 2)]
    values = _present({key: _number(stats[key]) for key in sorted(COUNTERS.intersection(stats))})
    for key in BOOLEAN_COUNTERS:
        value = stats.get(key)
        if type(value) is bool:
            values[key] = int(value)
        elif type(value) is int and value in (0, 1):
            values[key] = value
    if "magicDamageTaken" not in values:
        legacy_magic = _number(stats.get("magicalDamageTaken"))
        if legacy_magic is not None:
            values["magicDamageTaken"] = legacy_magic
    return _present(
        {
            "id": identity,
            "skinId": _integer(raw.get("skinId")),
            "augments": [_integer(raw.get(f"playerAugment{i}")) for i in range(1, 7)]
            if any(f"playerAugment{i}" in raw for i in range(1, 7))
            else None,
            "items": items if any(value is not None for value in items) else None,
            "spells": spells if any(value is not None for value in spells) else None,
            "runes": _runes(raw, stats),
            "values": values or None,
            "role": _role(raw),
        }
    )


def _team(raw, identity):
    raw_objectives = _dict(raw.get("objectives"))
    objectives = {}
    for key, (kills_key, first_key) in OBJECTIVES.items():
        raw_objective = _dict(raw_objectives.get(key))
        kills = _integer(raw_objective.get("kills", raw.get(kills_key)))
        first = raw_objective.get("first", raw.get(first_key))
        if key == "dragon" and first is None:
            first = raw.get("firstDargon")
        fields = _present({"kills": kills, "first": first if type(first) is bool else None})
        if fields:
            objectives[key] = fields
    bans = raw.get("bans")
    champion_ids = [_integer(_dict(ban).get("championId"), 1) for ban in _list(bans)]
    return _present(
        {
            "id": identity,
            "win": _boolean(raw.get("win")),
            "objectives": objectives or None,
            "bans": [champion for champion in champion_ids if champion is not None]
            if isinstance(bans, list)
            else None,
        }
    )


def normalize_detail_events(timeline, player_ids):
    """Keep only events with known timestamps, participant IDs and payloads."""
    result = []
    for frame in _list(timeline.get("frames")):
        for event in _list(_dict(frame).get("events")):
            event = _dict(event)
            kind = event.get("type")
            identity = _integer(event.get("participantId"), 1)
            timestamp = _integer(event.get("timestamp"))
            if identity not in player_ids or timestamp is None or not isinstance(kind, str):
                continue
            if kind in ITEM_EVENTS:
                fields = {"itemId": _integer(event.get("itemId"), 1)}
            elif kind == "ITEM_UNDO":
                fields = {key: _integer(event.get(key)) for key in ("beforeId", "afterId")}
            elif kind == "SKILL_LEVEL_UP":
                slot = _integer(event.get("skillSlot"), 1)
                fields = {"skillSlot": slot if slot in (1, 2, 3, 4) else None}
                if event.get("levelUpType") in ("NORMAL", "EVOLVE"):
                    fields["levelUpType"] = event["levelUpType"]
            else:
                continue
            if all(value is not None for value in fields.values()):
                result.append(
                    {"time": timestamp / 1000, "participantId": identity, "type": kind, **fields}
                )
    return sorted(result, key=lambda event: event["time"])


def normalize_details(raw, timeline=None):
    """Build a sanitized match details payload from either summary transport."""
    players = {}
    for entry in _list(raw.get("participants")):
        entry = _dict(entry)
        identity = _integer(entry.get("participantId"))
        if identity is not None:
            if identity in players:
                raise ValueError("Duplicate detail participant")
            players[identity] = _player(entry, identity)
    teams = {}
    for entry in _list(raw.get("teams")):
        entry = _dict(entry)
        identity = _integer(entry.get("teamId"), 1)
        if identity is not None:
            if identity in teams:
                raise ValueError("Duplicate detail team")
            teams[identity] = _team(entry, identity)
    details = {
        "schema": SCHEMA,
        "match": _match_metadata(raw),
        "players": list(players.values()),
        "teams": list(teams.values()),
    }
    if timeline is not None:
        if raw.get("gameId") is None or str(raw["gameId"]) != str(timeline.get("gameId")):
            raise ValueError("Details timeline belongs to a different match")
        ids = {
            _integer(_dict(entry).get("participantId"))
            for entry in _list(timeline.get("participants"))
        }
        if ids != players.keys():
            raise ValueError("Details timeline participant map differs")
        details["events"] = normalize_detail_events(timeline, players)
    return details


def normalize_footer_details(raw_players, build):
    """Apply the validated footer's slot order to its normalized participants."""

    def decimal(value):
        if type(value) is int:
            return value
        if isinstance(value, str) and len(value) <= 20 and re.fullmatch(r"-?[0-9]+", value):
            return int(value)
        return None

    participants = []
    for identity, player in enumerate(raw_players, 1):
        stats = {key: decimal(player.get(field)) for field, key in FOOTER_COUNTERS.items()}
        stats.update({f"item{i}": decimal(player.get(f"ITEM{i}")) for i in range(7)})
        for index in range(6):
            stats[f"perk{index}"] = decimal(player.get(f"PERK{index}"))
            for counter in range(1, 4):
                stats[f"perk{index}Var{counter}"] = decimal(player.get(f"PERK{index}_VAR{counter}"))
        stats["perkPrimaryStyle"] = decimal(player.get("PERK_PRIMARY_STYLE"))
        stats["perkSubStyle"] = decimal(player.get("PERK_SUB_STYLE"))
        shards = {
            key: decimal(player.get(f"STAT_PERK_{index}"))
            for index, key in enumerate(("offense", "flex", "defense"))
        }
        participants.append(
            {
                "participantId": identity,
                "stats": stats,
                **(
                    {
                        f"playerAugment{i}": decimal(player.get(f"PLAYER_AUGMENT_{i}"))
                        for i in range(1, 7)
                    }
                    if any(f"PLAYER_AUGMENT_{i}" in player for i in range(1, 7))
                    else {}
                ),
                "spell1Id": decimal(player.get("SUMMONER_SPELL_1")),
                "spell2Id": decimal(player.get("SUMMONER_SPELL_2")),
                "teamPosition": player.get("TEAM_POSITION"),
                "individualPosition": player.get("INDIVIDUAL_POSITION"),
                "perks": {"statPerks": shards},
            }
        )
    return normalize_details({"gameVersion": build, "participants": participants})


def remap_details(details, source_roster, target_roster):
    """Attach observations only to unique corresponding normalized participants."""
    if not details or details.get("schema") != SCHEMA:
        return None

    def fingerprint(player):
        return (
            player["team"],
            player["champion"].casefold(),
            player["summonerName"].split("#", 1)[0].casefold(),
            player["kills"],
            player["deaths"],
            player["championDamage"],
        )

    def groups(roster):
        result = defaultdict(list)
        for player in roster:
            result[fingerprint(player)].append(player["id"])
        return result

    source, target = groups(source_roster), groups(target_roster)
    ids = {
        members[0]: target[key][0]
        for key, members in source.items()
        if len(members) == len(target.get(key, ())) == 1
    }
    team_ids = {player["team"] for player in target_roster}
    result = {
        **details,
        "players": [
            {**player, "id": ids[player["id"]]}
            for player in details["players"]
            if player["id"] in ids
        ],
        "teams": [team for team in details["teams"] if team["id"] in team_ids],
    }
    if "events" in details:
        result["events"] = [
            {**event, "participantId": ids[event["participantId"]]}
            for event in details["events"]
            if event["participantId"] in ids
        ]
    return result


def merge_details(prior, observed):
    """Retain complementary observations and prefer explicit incoming values."""
    if not prior or prior.get("schema") != SCHEMA:
        return observed
    if not observed:
        return prior

    def combine(old, new):
        result = dict(old)
        for key, value in new.items():
            if isinstance(value, dict) and isinstance(old.get(key), dict):
                result[key] = combine(old[key], value)
            elif key in ("items", "spells", "augments") and key in old:
                result[key] = [
                    previous if current is None else current
                    for previous, current in zip(old[key], value)
                ]
            else:
                result[key] = value
        return result

    def merge_rows(kind):
        result = {row["id"]: row for row in prior[kind]}
        for row in observed[kind]:
            result[row["id"]] = combine(result.get(row["id"], {}), row)
        return list(result.values())

    return {
        **prior,
        **observed,
        "match": {**prior["match"], **observed["match"]},
        "players": merge_rows("players"),
        "teams": merge_rows("teams"),
    }
