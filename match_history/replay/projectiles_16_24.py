"""Replay-verified projectile outcomes for the supported 16.24 layouts."""

from collections import Counter, defaultdict

from match_history.analysis.damage_origin import classify_effect
from match_history.replay.packets import packet1268_16_24 as damage_layout

CREATE = 448
COLLISION = 1021
COMPLETE = 503
DESTROY = frozenset({272, 562})
PACKET_IDS = frozenset({CREATE, COLLISION, COMPLETE}) | DESTROY
_BANDAGE_MARKER = bytes.fromhex("1d2934893c41")
_ARDENT_MARKER = bytes.fromhex("8e9292f2f275")
_TICKS_PER_SECOND = 30


def bandage_unit_hits(records, identities, champions):
    sources = {
        wire: identities[entity]
        for wire, entity in damage_layout.SOURCES.items()
        if entity in identities and champions[identities[entity]] == "Amumu"
    }
    hits = defaultdict(set)
    for time, target, payload in records:
        if target in identities or target >> 24 != 0x40 or len(payload) < 10:
            continue
        source = sources.get(payload[4])
        if source is None or not damage_layout.has_amount(payload):
            continue
        token = damage_layout.target_token(target)
        if not payload.startswith(token, 5):
            continue
        effect = damage_layout.effect_hash(
            payload[5 + len(token) :], damage_layout.amount_selector(payload)
        )
        if classify_effect("Amumu", effect).get("effectName") != "SadMummyBandageToss":
            continue
        if 0 < damage_layout.read_amount(payload) < 10000:
            hits[source, round(time * _TICKS_PER_SECOND)].add(target)
    return hits


def _flights(casts, packets, ability, marker):
    launches = defaultdict(list)
    terminal = defaultdict(set)
    for opcode, time, entity, payload in packets:
        if opcode == CREATE:
            if marker in payload:
                launches[round(time * _TICKS_PER_SECOND)].append((time, entity))
        elif opcode != COMPLETE or payload == b"\x04":
            terminal[entity].add((time, opcode))

    candidates = []
    for cast in casts:
        if cast["ability"] != ability:
            continue
        expected = round(cast["time"] * _TICKS_PER_SECOND) + 8
        possible = [
            (time, entity)
            for tick in (expected - 1, expected, expected + 1)
            for time, entity in launches.get(tick, ())
            if round((time - cast["time"]) * _TICKS_PER_SECOND) == 8
        ]
        if len(possible) == 1:
            launch, entity = possible[0]
            candidates.append((cast, launch, entity))

    uses = Counter(entity for _, _, entity in candidates)
    for cast, launch, entity in candidates:
        if uses[entity] != 1:
            continue
        related = {(time, opcode) for time, opcode in terminal[entity] if 0 <= time - launch <= 1}
        yield cast, launch, related


def apply_bandage_flights(casts, damage, packets, duration, *, unit_hits):
    unit_candidates = defaultdict(list)
    for cast, launch, related in _flights(casts, packets, "Bandage Toss", _BANDAGE_MARKER):
        hits = cast.get("hitEventIndices", ())
        if hits:
            impacts = {
                time
                for time, opcode in related
                if opcode == COLLISION
                and any(
                    abs(time - damage[index]["time"]) <= 1 / _TICKS_PER_SECOND for index in hits
                )
            }
            if len(impacts) == 1:
                cast["projectileFlightSeconds"] = next(iter(impacts)) - launch
        else:
            collisions = {time for time, opcode in related if opcode == COLLISION}
            if len(collisions) == 1:
                impact = next(iter(collisions))
                tick = round(impact * _TICKS_PER_SECOND)
                if len(unit_hits.get((cast["participantId"], tick), ())) == 1:
                    unit_candidates[cast["participantId"], tick].append((cast, impact - launch))
        if not hits and "outcome" not in cast and len(related) == 1:
            end, opcode = next(iter(related))
            flight = end - launch
            if opcode == COMPLETE and end < duration and round(flight * _TICKS_PER_SECOND) == 17:
                cast.update(outcome="missed", projectileFlightSeconds=flight)

    for matches in unit_candidates.values():
        if len(matches) == 1:
            cast, flight = matches[0]
            cast.update(outcome="non-champion", projectileFlightSeconds=flight)


def apply_ardent_flights(casts, damage, packets):
    hits = defaultdict(list)
    for index, event in enumerate(damage):
        if event.get("effectName") == "LucianW":
            hits[event["source"]].append((index, event["time"]))

    candidates = defaultdict(list)
    for cast, launch, related in _flights(casts, packets, "Ardent Blaze", _ARDENT_MARKER):
        end_times = {time for time, _ in related}
        if len(end_times) != 1:
            continue
        end = next(iter(end_times))
        if end <= launch:
            continue
        for index, time in hits[cast["participantId"]]:
            if abs(time - end) <= 1 / _TICKS_PER_SECOND:
                candidates[index].append((cast, end - launch))

    for index, possible in candidates.items():
        if len(possible) == 1:
            cast, flight = possible[0]
            cast.setdefault("hitEventIndices", []).append(index)
            cast["projectileFlightSeconds"] = flight
