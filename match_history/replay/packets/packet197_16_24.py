"""Death notifications and champion killer IDs from 16.24 replays."""

from collections import Counter, defaultdict
from math import isfinite

DEATH_PACKET = 1228
ATTRIBUTION_PACKET = 197
PARTICIPATION_PACKET = 958
PARTICIPATION_VICTIM_PACKET = 995
PACKET_IDS = (DEATH_PACKET, ATTRIBUTION_PACKET, PARTICIPATION_PACKET, PARTICIPATION_VICTIM_PACKET)

# Exact champion entity bytes observed in the attribution packet tail.
_KILLER_BYTES = bytes.fromhex("a9aba8aaa5a7a4a6adafacaed2d1efd0dad9d3d8d6d5dbd4dedd")
_KILLERS = {wire: 0x40000034 + index for index, wire in enumerate(_KILLER_BYTES)}
_VICTIM_BYTES = bytes.fromhex("b1b3b0b2bdbfbcbeb5b7b4b6090b080a010300020d0f0c0e0507")
_PARTICIPATION_VICTIMS = {wire: 0x40000034 + index for index, wire in enumerate(_VICTIM_BYTES)}


def verified_eliminations(records, identities, people, duration):
    deaths = {}
    attribution = {}
    participants = defaultdict(set)
    victim_participants = defaultdict(set)
    queued_participants = defaultdict(set)
    attribution_participants = {}
    for opcode, time, outer_entity, payload in records:
        entity = 0x40000000 | (outer_entity & 255)
        if entity not in identities:
            continue
        if not isfinite(time) or not 0 <= time <= duration + 0.1:
            return None
        victim = identities[entity]
        key = (round(time * 30), victim)
        if opcode == DEATH_PACKET:
            if len(payload) != 5 or not payload.endswith(b"\x4a\x4a"):
                continue
            if key in deaths:
                return None
            deaths[key] = time
        elif opcode == ATTRIBUTION_PACKET:
            if len(payload) < 4 or payload[-3:-1] != b"\xff\xff" or key in attribution:
                return None
            attribution[key] = identities.get(_KILLERS.get(payload[-1]))
            attribution_participants[key] = queued_participants.pop(key[0], set())
        elif opcode == PARTICIPATION_PACKET:
            participants[key[0]].add(victim)
            queued_participants[key[0]].add(victim)
        elif opcode == PARTICIPATION_VICTIM_PACKET and len(payload) == 8:
            marked_victim = identities.get(_PARTICIPATION_VICTIMS.get(payload[-1]))
            if marked_victim is not None:
                victim_participants[key[0], marked_victim].add(victim)

    if not attribution.keys() <= deaths.keys():
        return None
    events = []
    kill_counts = Counter()
    death_counts = Counter()
    assist_counts = Counter()
    assist_lists = []
    deaths_per_tick = Counter(tick for tick, _ in attribution)
    for key, time in sorted(deaths.items(), key=lambda pair: pair[1]):
        tick, victim = key
        killer = attribution.get(key)
        if killer is not None:
            if people[killer]["team"] == people[victim]["team"]:
                return None
            kill_counts[killer] += 1
        if deaths_per_tick[tick] > 1:
            candidates = participants[tick] & victim_participants[key]
        else:
            candidates = attribution_participants.get(key, ())
        assists = sorted(
            player
            for player in candidates
            if killer is not None
            and player != killer
            and people[player]["team"] == people[killer]["team"]
        )
        assist_counts.update(assists)
        assist_lists.append(assists)
        death_counts[victim] += 1
        events.append({"time": time, "killer": killer, "victim": victim})

    checks = [
        {
            "participantId": player,
            "matches": kill_counts[player] == row["kills"]
            and death_counts[player] == row["deaths"],
        }
        for player, row in people.items()
    ]
    if not all(row["matches"] for row in checks):
        return None
    assists_verified = all(
        assist_counts[player] == row["assists"] for player, row in people.items()
    )
    if assists_verified:
        for event, assists in zip(events, assist_lists, strict=True):
            event["assists"] = assists
    return {
        "status": "available",
        "source": "rofl-16.24-eliminations/v1",
        "events": events,
        "validation": {
            "status": "passed",
            "participants": checks,
            "victimCountsVerified": True,
            "killerCountsVerified": True,
            "assistCountsVerified": assists_verified,
        },
    }
