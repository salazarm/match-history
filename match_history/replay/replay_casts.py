"""Read the verified cast-start stream from a saved 16.23 replay."""

import hashlib
import math
import struct
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import chain, groupby
from typing import NamedTuple

from match_history.analysis.augment_damage import (
    AP_SCALING_COEFFICIENTS,
    BEES,
    BIG_BRAIN_COOLDOWN,
    BIGGEST_SNOWBALL_EVER,
    BLUE_BARRIER,
    CHAMPION_HIT_HEALING_AUGMENTS,
    EN_PASSANT,
    HEXTECH_SOUL,
    STEADFASTER_PRESENCE,
    WITCHFUL_ANNIE_SPELLS,
    XERATH_Q_CHARGE,
    bees_damage_trains,
    big_brain_shield_breaks,
    big_brain_shield_grants,
    confirmed_vital_activations_without_damage,
    estimated_big_brain_absorption,
    estimated_en_passant_healing,
    heavy_hitter_damage,
    matched_augment_hit_healing,
    matched_blue_barrier_shields,
    matched_en_passant_damage,
    matched_goliath_attacks,
    matched_vital_shield_damage,
    matched_witchful_annie_damage,
    observed_ap_scaling,
    observed_hextech_soul_slows,
    observed_steadfaster_entries,
    paired_vital_damage,
)
from match_history.analysis.augment_stat_bonuses import (
    BIG_BRAIN,
    CHAMPIONS,
    GOLIATH,
    PANDORA_IDS,
    WITCHFUL_THINKING,
    observed_goliath_adaptive,
    observed_goliath_channels,
)
from match_history.analysis.damage_origin import MARK_DAMAGE_HASH, classify, mark_windows
from match_history.replay.adapters import iter_blocks
from match_history.replay.damage_current import PROFILES as DAMAGE_PROFILES
from match_history.replay.replay_attributes import P as ATTRIBUTE_PROFILE
from match_history.replay.replay_attributes import combat_observations
from match_history.replay.replay_augment_trackers import (
    CLOUD_SOUL,
    OCEAN_SOUL,
    _footer_roster,
    decode_buff_add,
    decode_buff_remove,
)
from match_history.replay.replay_auto_attacks import (
    ATTACK_COMPANION_PACKET,
    ATTACK_RELEASE_CANDIDATE_PACKET,
    ATTACK_START_PACKET,
    RANGED_WINDUP_PROFILES,
    REPLAY_TICKS_PER_SECOND,
    WINDUP_PROFILES,
    attack_start_candidates,
    linked_auto_attack_starts,
    model_ranged_attack_releases,
)
from match_history.replay.replay_auto_attacks import SUPPORTED_CHAMPIONS as AUTO_ATTACK_CHAMPIONS
from match_history.replay.replay_boom_bass import EFFECTS as BOOM_BASS_EFFECTS
from match_history.replay.replay_boom_bass import boom_bass_windows, linked_boom_bass_hits
from match_history.replay.replay_cooldowns import (
    ARCANE_AXIOM,
    AXIOM_COOLDOWN_CHAMPIONS,
    CASSIOPEIA_UPGRADE_MARKERS,
    COOLDOWN_PACKET,
    KARTHUS_REQUIEM,
    MAD_SCIENTIST,
    MYSTIC_PUNCH,
    RECURSION,
    RECURSION_PROFILES,
    ULTIMATE_REVOLUTION,
    ULTIMATE_REVOLUTION_COOLDOWN,
    VLADIMIR_E_CHARGE,
    death_defied_windows,
    decode_cooldown,
    link_thresh_hook_refunds,
    observed_axiom_cooldowns,
    observed_mad_scientist_forms,
    observed_mystic_punch_refunds,
    observed_recursion_cooldowns,
    revolution_cooldown_windows,
)
from match_history.replay.replay_item_trackers import decode_item_add, extract_replay_item_trackers
from match_history.replay.replay_items import (
    BLADE_OF_THE_RUINED_KING,
    BLOODTHIRSTER,
    ECLIPSE,
    ENERGIZED_ITEMS,
    FROZEN_HEART,
    FROZEN_HEART_AURA,
    HEARTSTEEL,
    HEARTSTEEL_HEALTH_QUEST,
    HEARTSTEEL_TARGET_COOLDOWN,
    ITEM_PEAK_STATS,
    KNIGHTS_VOW,
    KNIGHTS_VOW_DAMAGE,
    LUDENS_ECHO_MISSILE,
    PERIODIC_ITEM_EFFECTS,
    RAGEBLADE,
    RAGEBLADE_WRATH_RIVALS,
    SERYLDA_GRUDGE,
    SHADOWFLAME,
    SHADOWFLAME_PERIODIC_SPELLS,
    SORCERY_ELIXIR_EFFECT,
    SPELLBLADE_ITEMS,
    SQUALL_MARK,
    STORMSURGE,
    STORMSURGE_UPGRADE,
    SUNFIRE_AEGIS,
    THE_COLLECTOR,
    TITANIC_HYDRA,
    UNENDING_DESPAIR,
    WEAPON_OF_DESTINY,
    WOOGLET_WITCHCAP,
    WRATH_ELIXIR_EFFECT,
    estimated_periodic_item_damage,
    item_inventory_changes,
    knights_vow_protected_allies,
    linked_frozen_heart_hits,
    matched_bees_and_shadowflame_damage,
    matched_blade_damage,
    matched_bloodthirster_healing,
    matched_energized_damage,
    matched_knights_vow_impact,
    matched_rageblade_wrath,
    matched_spellblade_damage,
    matched_sunfire_damage,
    matched_titanic_cleave,
    matched_unending_pulses,
    matched_wrath_circle_damage,
    model_frozen_heart_windup,
    non_champion_damage_events,
    observed_eclipse_shields,
    observed_heartsteel_health,
    observed_heartsteel_procs,
    observed_item_stat_peaks,
    observed_rageblade_windows,
    observed_serylda_slows,
    observed_sorcery_elixir_damage,
    observed_squall_counter_boundaries,
    observed_squall_spreads,
    replicated_damage_types,
    shadowflame_spell_damage,
    shadowflame_velkoz_passive_damage,
    weapon_destiny_stats,
)
from match_history.replay.replay_quests import observe_quests

BUILD = "16.23.841.8428"
CAST_PACKET = 564
XERATH_ARCANOPULSE = "Arcanopulse"
XERATH_EYE_OF_DESTRUCTION = "Eye of Destruction"
XERATH_RITE_OF_THE_ARCANE = "Rite of the Arcane"
XERATH_SHOCKING_ORB = "Shocking Orb"
XERATH_E_SIGNATURE = bytes.fromhex("e7 94 04 21")
XERATH_Q_RELEASE_SHAPES = {(646, 13), (875, 24), (111, 17), (111, 13), (669, 16)}
XERATH_Q_RELEASE_SUFFIX = bytes.fromhex("d5 f6 75 59")
XERATH_AREA_CASTS = {
    bytes.fromhex("ed a7 ed 79"): XERATH_EYE_OF_DESTRUCTION,
    bytes.fromhex("dc e4 1f c5 73"): XERATH_RITE_OF_THE_ARCANE,
}
XERATH_AREA_IMPACTS = {
    XERATH_ARCANOPULSE: ("XerathArcanopulse2", 0.451, 0.56),
    XERATH_EYE_OF_DESTRUCTION: ("XerathArcaneBarrage2", 0.748, 0.818),
    XERATH_RITE_OF_THE_ARCANE: ("XerathLocusPulse", 0.582, 0.618),
}
PROJECTILE_CREATE_PACKET = 639
PROJECTILE_COLLISION_PACKET = 784
PROJECTILE_COMPLETE_PACKET = 213
PROJECTILE_DESTROY_PACKET = 479
NIDALEE_JAVELIN_TOSS = "Javelin Toss"
NIDALEE_JAVELIN_CAST = bytes.fromhex("5f5e52")
PROJECTILE_SPAWN_PACKETS = {66, 682}
NIDALEE_RELEASE_TICKS = 8
NIDALEE_FULL_RANGE_TICKS = 35
NIDALEE_LONG_Q_HEADERS = {
    bytes.fromhex(header)
    for header in (
        "1010",
        "1012",
        "1030",
        "1032",
        "1050",
        "1052",
        "10f0",
        "10f2",
        "9011",
        "9013",
        "9031",
        "9033",
        "9051",
        "9053",
        "90f1",
        "90f3",
    )
}
NIDALEE_LONG_Q_SHAPES = {(111, 17), (646, 13), (COOLDOWN_PACKET, 10)}
THRESH_DEATH_SENTENCE = "Death Sentence"
MUNDO_INFECTED_BONESAW = "Infected Bonesaw"
MUNDO_BONESAW_CAST = bytes.fromhex("46f728")
MUNDO_BONESAW_ALT_SUFFIX = bytes.fromhex("fe46f728")
THRESH_HOOK_CAST = bytes.fromhex("060d8a")
THRESH_CAST_SHAPES = {(646, 13), (875, 21)}
THRESH_RELEASE_SHAPES = {(111, 17), (875, 20), (669, 20)}
THRESH_RELEASE_TICKS = 15
THRESH_FULL_RANGE_TICKS = (18, 19)
PYKE_ULTIMATE = "Death from Below"
PYKE_BONE_SKEWER = "Bone Skewer"
PYKE_Q_CHARGE = 0x7801C1  # PykeQ
IVERN_TRIGGERSEED = "Triggerseed"
IVERN_E_BUFF = 0x070CC945
SETT_HAYMAKER = "Haymaker"
KAISA_VOID_SEEKER = "Void Seeker"
EZREAL_MYSTIC_SHOT = "Mystic Shot"
AHRI_CHARM = "Charm"
BLITZCRANK_ROCKET_GRAB = "Rocket Grab"
VEIGAR_BALEFUL_STRIKE = "Baleful Strike"
MORGANA_DARK_BINDING = "Dark Binding"
LUX_LIGHT_BINDING = "Light Binding"
# These timing windows were checked against named damage and roster-matched
# cast packets in saved replays. Other effects need an independent witness.
HIT_TIMING = {
    ("Karthus", "KarthusFallenOne2"): (KARTHUS_REQUIEM, 98 / 30),
    ("Pyke", "PykeR"): (PYKE_ULTIMATE, 0.5),
    ("Malphite", "Landslide"): ("Ground Slam", 0.25),
    ("Sett", "SettW"): (SETT_HAYMAKER, 23 / 30),
}
HIT_TOLERANCE = 0.018
# On this build both signatures co-occur on Pyke's ultimate. The first is
# held at a constant suffix offset. Other champions reuse these bytes.
PYKE_ULTIMATE_SUFFIX = bytes.fromhex("dcec04dd")
PYKE_ULTIMATE_INFIX = bytes.fromhex("e39ce303")
SETT_HAYMAKER_SUFFIX = bytes.fromhex("87868d00")
SETT_HAYMAKER_INFIX = bytes.fromhex("475e45dc")
SETT_HAYMAKER_PREFIX = bytes.fromhex("cf610a1c")
KAISA_CAST_SIGNATURE = bytes.fromhex("8ec39b6ea644")
KAISA_SPELL_SIGNATURE = bytes.fromhex("9e4545d1eb9999ce")
KAISA_PROJECTILE_SIGNATURE = bytes.fromhex("2421b0b0")
EZREAL_Q_SUFFIX = bytes.fromhex("fedfed19")
EZREAL_Q_INFIX = bytes.fromhex("25f9169b")


class ProjectileTravel(NamedTuple):
    units_per_second: int
    range_units: int

    def estimate(self, flight):
        distance = flight * self.units_per_second
        if 0 <= distance <= self.range_units + self.units_per_second / REPLAY_TICKS_PER_SECOND:
            return min(distance, self.range_units)


# Shared/Spells/SummonerSnowball in Global.wad.client for BUILD.
MARK_TRAVEL = ProjectileTravel(1200, 1600)
MARK_RELEASE_TAIL = bytes.fromhex("8c1b54ebad4ead5c1badefd54a585890439999435802c8")


class ProjectileAbility(NamedTuple):
    name: str
    effect: str
    windup: float
    full_range_ticks: tuple[int, ...]
    launch_signatures: tuple[bytes, ...]
    other_damage_effects: tuple[str, ...] = ()
    projectiles_per_cast: int = 1
    travel: ProjectileTravel | None = None

    def contains_impact(self, launch, impact):
        flight = impact - launch
        max_flight = (max(self.full_range_ticks) + 1) / REPLAY_TICKS_PER_SECOND
        return 0 <= flight <= max_flight + 1e-6


CHARM_SPELL = bytes.fromhex("7fffc600")
ROCKET_GRAB_SPELL = bytes.fromhex("ee4f77a0")
BALEFUL_STRIKE_SPELL = bytes.fromhex("7c6e4e43")
DARK_BINDING_TAIL = bytes.fromhex("5f243622")
DARK_BINDING_PROJECTILE = bytes.fromhex("e921b0b0b3b3")
LIGHT_BINDING_SPELL = bytes.fromhex("851495c3")
JINX_ZAP_REVEAL = 0x0FEEEDA4
JINX_ZAP_CAST_SHAPES = {(669, 14), (111, 17), (646, 13)}
VARUS_PIERCING_ARROW = "Piercing Arrow"
VARUS_CHARGE_BUFF = 0x07C89CA1
VARUS_RELEASE = bytes.fromhex("f537e5a3")
VARUS_PROJECTILE = bytes.fromhex("1a184821b0b0")
ADDITIONAL_COLLISION_TARGETS = {133: 52, 165: 53, 132: 54, 164: 55, 1: 56}
WILD_CARDS_CAST = bytes.fromhex("ff399e3a72678ec39b1ccb368d")
WILD_CARDS_PROJECTILE = bytes.fromhex("a721b0b0b3b3")
WILD_CARDS = "Wild Cards"
ECHO_CAST = 2062
ECHO_VISUAL = bytes.fromhex("99211a1aa721b0")
ECHO_AREA_SPELLS = {
    "Lissandra": (bytes.fromhex("8ec39b36c66151"), "Ring of Frost", "LissandraW"),
    "Hecarim": (bytes.fromhex("8ec39bbd587788"), "Rampage", "HecarimRapidSlash"),
    "Darius": (bytes.fromhex("8ec39b96774e1b"), "Decimate", "DariusCleave"),
    "Garen": (bytes.fromhex("8ec39b033f1630"), "Judgment", "GarenE"),
}
ECHO_AREA_ABILITIES = {name for _, name, _ in ECHO_AREA_SPELLS.values()}
HIT_TIMING.update(
    {
        (champion, effect): (name, 23 / REPLAY_TICKS_PER_SECOND if champion == "Darius" else 0)
        for champion, (_, name, effect) in ECHO_AREA_SPELLS.items()
    }
)
HOMEGUARD = 1105
CRITICAL_RHYTHM = 1328
ESCAPE_PLAN = 1333
FINAL_FORM = 1344
TIMED_AUGMENT_BUFFS = {
    ULTIMATE_REVOLUTION_COOLDOWN: ULTIMATE_REVOLUTION,
    0x00148E2E: HOMEGUARD,  # Augment_ARAM_Homeguard_Duration
    0x0DBCDC16: CRITICAL_RHYTHM,  # Augment_CriticalRhythmBuff
    0x01E1471E: ESCAPE_PLAN,  # Augment_EscapePlan_Cooldown
    0x06B09886: FINAL_FORM,  # Augment_FinalForm_Buff
    0x0BE91266: 1349,  # Augment_UltimateAwakening_BasicAbilityBuff
    146124548: CLOUD_SOUL,  # SRX_DragonSoulBuffCloud_MovementSpeed
    249380228: OCEAN_SOUL,  # SRX_DragonSoulBuffOcean_HoT
}
AUGMENT_SHIELD_RATIOS = {ESCAPE_PLAN: 0.65, FINAL_FORM: 0.5}
CAST_SIGNATURES = {
    "Ahri": (CHARM_SPELL, bytes.fromhex("8ec39b7be853dc"), slice(-96, -84)),
    "Blitzcrank": (ROCKET_GRAB_SPELL, bytes.fromhex("8ec39b97654b98"), slice(-102, -90)),
    "Veigar": (BALEFUL_STRIKE_SPELL, bytes.fromhex("8ec39b03a44ac3"), slice(-98, -88)),
    "Morgana": (DARK_BINDING_TAIL, bytes.fromhex("8ec39b94f2cc"), slice(-94, -85)),
    "Lux": (LIGHT_BINDING_SPELL, bytes.fromhex("8ec39b36e313"), slice(-95, -84)),
}


PROJECTILE_ABILITIES = {
    "TwistedFate": ProjectileAbility(
        WILD_CARDS,
        "SealFateMissile",
        8.5 / REPLAY_TICKS_PER_SECOND,
        (44,),
        (WILD_CARDS_PROJECTILE,),
        projectiles_per_cast=3,
    ),
    "Varus": ProjectileAbility(
        VARUS_PIERCING_ARROW,
        "VarusQMissile",
        0,
        (24,),
        (VARUS_PROJECTILE,),
        travel=ProjectileTravel(1900, 1525),
    ),
    "Kaisa": ProjectileAbility(
        KAISA_VOID_SEEKER,
        "KaisaW",
        0.4,
        (51, 52),
        (KAISA_SPELL_SIGNATURE, KAISA_PROJECTILE_SIGNATURE),
        travel=ProjectileTravel(1750, 3000),
    ),
    "Ezreal": ProjectileAbility(
        EZREAL_MYSTIC_SHOT,
        "EzrealQ",
        8 / 30,
        (18, 19),
        (EZREAL_Q_SUFFIX, EZREAL_Q_INFIX),
        travel=ProjectileTravel(2000, 1200),
    ),
    "Ahri": ProjectileAbility(
        AHRI_CHARM,
        "AhriEMissile",
        8 / 30,
        (20,),
        (CHARM_SPELL,),
        ("AhriE",),
        travel=ProjectileTravel(1550, 1000),
    ),
    "Blitzcrank": ProjectileAbility(
        BLITZCRANK_ROCKET_GRAB,
        "RocketGrabMissile",
        8 / 30,
        (18,),
        (ROCKET_GRAB_SPELL,),
        ("RocketGrab",),
        travel=ProjectileTravel(1800, 1080),
    ),
    "Veigar": ProjectileAbility(
        VEIGAR_BALEFUL_STRIKE,
        "VeigarBalefulStrikeMis",
        8 / 30,
        (15,),
        (BALEFUL_STRIKE_SPELL,),
        travel=ProjectileTravel(2200, 1050),
    ),
    "Morgana": ProjectileAbility(
        MORGANA_DARK_BINDING,
        "MorganaQ",
        8 / 30,
        (33,),
        (DARK_BINDING_PROJECTILE,),
        projectiles_per_cast=2,
        travel=ProjectileTravel(1200, 1300),
    ),
    "Lux": ProjectileAbility(
        LUX_LIGHT_BINDING,
        "LuxLightBindingMis",
        8 / 30,
        (33,),
        (LIGHT_BINDING_SPELL,),
        ("LuxLightBinding",),
        projectiles_per_cast=2,
        travel=ProjectileTravel(1200, 1300),
    ),
    "Xerath": ProjectileAbility(
        XERATH_SHOCKING_ORB,
        "XerathMageSpearMissile",
        8 / 30,
        (24, 25),
        (XERATH_E_SIGNATURE,),
        ("XerathMageSpear",),
        travel=ProjectileTravel(1400, 1125),
    ),
}

PROJECTILE_TRAVEL = {
    spell.name: spell.travel for spell in PROJECTILE_ABILITIES.values() if spell.travel is not None
}
PROJECTILE_TRAVEL["Mark"] = MARK_TRAVEL
PROJECTILE_TRAVEL[NIDALEE_JAVELIN_TOSS] = ProjectileTravel(1300, 1500)
PROJECTILE_TRAVEL[THRESH_DEATH_SENTENCE] = ProjectileTravel(1900, 1100)
PROJECTILE_TRAVEL[MUNDO_INFECTED_BONESAW] = ProjectileTravel(2000, 1050)
# JinxWMissile, fixed-speed movement in the installed Jinx champion bundle.
PROJECTILE_TRAVEL["Zap!"] = ProjectileTravel(3300, 1500)

# The 17-byte collision form encodes the target's low network-ID byte.
COLLISION_TARGET = {
    33: 57,
    0: 58,
    32: 59,
    129: 60,
    161: 61,
    128: 62,
    160: 63,
    31: 64,
    63: 65,
    30: 66,
    62: 67,
    159: 68,
    191: 69,
    158: 70,
    190: 71,
    27: 72,
    59: 73,
    26: 74,
    58: 75,
    155: 76,
    187: 77,
}
SNOWBALL_KNOCKUP = "Biggest Snowball Ever"
CONTROL_BUFFS = {
    0x04E2D719: ("Amumu", "Curse of the Sad Mummy", "stun"),
    0x0987DBDE: ("Veigar", "Event Horizon", "stun"),
    0x08E6D084: ("Nautilus", "Staggering Blow", "root"),
    0x061AAFD0: (None, SNOWBALL_KNOCKUP, "knockup"),
    109937601: ("Morgana", MORGANA_DARK_BINDING, "root"),
    4374195: ("Lux", LUX_LIGHT_BINDING, "root"),
    6813941: ("Ahri", AHRI_CHARM, "charm"),
    502718: ("Xerath", XERATH_SHOCKING_ORB, "stun"),  # Generic Stun, corroborated by damage below.
    176188391: ("Xerath", XERATH_EYE_OF_DESTRUCTION, "slow"),  # XerathWSlow
    184076673: ("Thresh", THRESH_DEATH_SENTENCE, "hook"),  # ThreshQ
}
CONTROL_CHAMPIONS = {champion for champion, _, _ in CONTROL_BUFFS.values()}


def _cast_ability(champion, payload):
    if champion == "Karthus" and bytes.fromhex("dc e6 6e 5f 19") in payload[-7:]:
        return KARTHUS_REQUIEM
    if champion == "Xerath":
        if XERATH_E_SIGNATURE in payload[-5:]:
            return XERATH_SHOCKING_ORB
        return next(
            (
                ability
                for signature, ability in XERATH_AREA_CASTS.items()
                if signature in payload[-7:]
            ),
            None,
        )
    area = ECHO_AREA_SPELLS.get(champion)
    if area and area[0] in payload:
        return area[1]
    if champion == "Varus" and 119 <= len(payload) <= 130 and VARUS_RELEASE in payload[-8:]:
        return VARUS_PIERCING_ARROW
    if (
        champion == "Pyke"
        and payload[-6:-2] == PYKE_ULTIMATE_SUFFIX
        and PYKE_ULTIMATE_INFIX in payload[-56:-46]
    ):
        return PYKE_ULTIMATE
    if (
        champion == "Sett"
        and SETT_HAYMAKER_SUFFIX in payload[-5:]
        and SETT_HAYMAKER_INFIX in payload[-89:-80]
        and SETT_HAYMAKER_PREFIX in payload[-111:-101]
    ):
        return SETT_HAYMAKER
    if (
        champion == "Kaisa"
        and KAISA_CAST_SIGNATURE in payload[-97:-86]
        and KAISA_SPELL_SIGNATURE in payload[-117:-103]
    ):
        return KAISA_VOID_SEEKER
    if (
        champion == "Ezreal"
        and EZREAL_Q_SUFFIX in payload[-5:]
        and EZREAL_Q_INFIX in payload[-100:-86]
    ):
        return EZREAL_MYSTIC_SHOT
    if champion == "TwistedFate" and WILD_CARDS_CAST in payload:
        return WILD_CARDS
    if champion in CAST_SIGNATURES:
        tail, name, offsets = CAST_SIGNATURES[champion]
        if tail in payload[-5:] and name in payload[offsets]:
            return PROJECTILE_ABILITIES[champion].name
    return None


def _spawned_projectile_flight(
    launch,
    caster,
    owners,
    launch_packets,
    terminals,
    full_range_ticks,
    *,
    retain_unidentified=False,
):
    frame = launch_packets.get(launch, ())
    if (
        sum(sender == caster and op == ATTACK_RELEASE_CANDIDATE_PACKET for sender, op, _ in frame)
        != 1
    ):
        return None
    markers = defaultdict(set)
    for sender, op, _ in frame:
        if sender and sender not in owners and op in PROJECTILE_SPAWN_PACKETS:
            markers[sender].add(op)
    candidates = [sender for sender, ops in markers.items() if ops == PROJECTILE_SPAWN_PACKETS]
    if len(candidates) != 1:
        return None
    endings = sorted(
        (tick, op, payload)
        for tick, op, payload in terminals.get(candidates[0], ())
        if launch < tick <= launch + max(full_range_ticks) + 3
    )
    if not endings:
        return None
    end = endings[0][0]
    simultaneous = {(op, payload) for tick, op, payload in endings if tick == end}
    if end - launch in full_range_ticks and simultaneous == {(PROJECTILE_COMPLETE_PACKET, b"j")}:
        return launch, end, None
    collisions = [payload for op, payload in simultaneous if op == PROJECTILE_COLLISION_PACKET]
    if retain_unidentified and len(collisions) == 1 and len(collisions[0]) > 17:
        return launch, end, "unidentified"
    collisions = [payload for payload in collisions if len(payload) == 17]
    if len(collisions) != 1:
        return None
    code = collisions[0][-1]
    low = COLLISION_TARGET.get(code, ADDITIONAL_COLLISION_TARGETS.get(code))
    targets = [owner for entity, owner in owners.items() if entity & 255 == low]
    if len(targets) != 1:
        return None
    return launch, end, targets[0]


def _zap_projectile_flights(zap_starts, owners, casts, launch_packets, terminals, completions):
    cast_ticks = {(sender, round(time * REPLAY_TICKS_PER_SECOND)) for time, sender, _ in casts}
    entities = {owner: sender for sender, owner in owners.items()}
    identities = defaultdict(list)
    for entity, owner in owners.items():
        identities[entity & 255].append(owner)
    expired, collided = {}, {}
    for identifier, owner, start in zap_starts:
        caster = entities[owner]
        expiries, collisions = [], []
        for launch in range(start + 14, start + 19):
            if any((caster, tick) in cast_ticks for tick in range(launch - 6, launch + 1)):
                continue
            frame = launch_packets.get(launch, ())
            releasers = [
                sender
                for sender, opcode, _ in frame
                if sender in owners and opcode == ATTACK_RELEASE_CANDIDATE_PACKET
            ]
            if releasers != [caster]:
                continue
            spawns = {
                sender for sender, opcode, payload in frame if opcode == 66 and len(payload) == 2
            }
            if len(spawns) != 1:
                continue
            (entity,) = spawns
            if entity in owners or not any(
                sender == entity and op == 682 for sender, op, _ in frame
            ):
                continue
            end = launch + 14
            endings = {
                (at, op, payload)
                for at, op, payload in terminals.get(entity, ())
                if launch < at <= end
            }
            if (
                endings == {(end, PROJECTILE_COMPLETE_PACKET, b"j")}
                and (entity, launch, end) in completions
            ):
                expiries.append((entity, launch, end))
            elif len(endings) == 2:
                collision_tick, opcode, payload = min(endings)
                if opcode == PROJECTILE_DESTROY_PACKET and not payload:
                    tick, op, body = max(endings)
                    if (
                        tick == collision_tick
                        and op == PROJECTILE_COLLISION_PACKET
                        and len(body) >= 17
                    ):
                        target = None
                        if len(body) == 17:
                            terminal = body[-1]
                            low = COLLISION_TARGET.get(
                                terminal, ADDITIONAL_COLLISION_TARGETS.get(terminal)
                            )
                            candidates = identities.get(low, ())
                            if len(candidates) == 1:
                                target = candidates[0]
                        collisions.append((entity, launch, collision_tick, target))
        if len(expiries) == 1:
            expired[identifier] = expiries[0]
        if len(collisions) == 1:
            collided[identifier] = collisions[0]
    results = []
    for flights in (expired, collided):
        counts = Counter(flights.values())
        results.append(
            {
                identifier: flight[1:]
                for identifier, flight in flights.items()
                if counts[flight] == 1
            }
        )
    return results


def _link_spawned_projectiles(casts, flights, damage, duration, ability, effect, other_damage=()):
    if not flights or damage.get("validation", {}).get("status") != "passed":
        return
    hits, blocking = defaultdict(list), defaultdict(set)
    for index, hit in enumerate(damage["events"]):
        if hit.get("relation") != "enemy" or hit["amount"] <= 0 or hit["time"] > duration:
            continue
        owner = hit["source"]
        tick = round(hit["time"] * REPLAY_TICKS_PER_SECOND)
        name = hit.get("effectName")
        if not name or name == effect:
            blocking[owner].add(tick)
        if name == effect:
            hits[owner, hit["target"], tick].append(index)
    proposals = []
    claims = Counter()
    other_hits = defaultdict(Counter)
    for hit in other_damage:
        if hit.get("effectName") == effect:
            tick = round(hit["time"] * REPLAY_TICKS_PER_SECOND)
            other_hits[hit["source"]][tick] += 1
    other_proposals = defaultdict(list)
    travel = PROJECTILE_TRAVEL[ability]
    for cast in casts:
        flight = flights.get(cast["id"])
        if not flight:
            continue
        launch, end, target = flight
        if end > round(duration * REPLAY_TICKS_PER_SECOND):
            continue
        seconds = (end - launch) / REPLAY_TICKS_PER_SECOND
        owner = cast["participantId"]
        if target is None:
            window = range(launch, end + 2)
            if blocking[owner].isdisjoint(window) and not any(
                tick in other_hits[owner] for tick in window
            ):
                cast.update(
                    outcome="missed",
                    projectileFlightSeconds=seconds,
                    projectileTravelUnits=travel.range_units,
                )
            continue
        if target == "unidentified":
            if other_hits[owner][end] == 1 and blocking[owner].isdisjoint(range(end - 1, end + 2)):
                other_proposals[owner, end].append((cast, seconds))
            continue
        indices = [index for tick in range(end - 1, end + 2) for index in hits[owner, target, tick]]
        if len(indices) == 1:
            proposals.append((cast, indices[0], seconds))
            claims[indices[0]] += 1
    for cast, index, seconds in proposals:
        if claims[index] != 1:
            continue
        cast.update(hitEventIndices=[index], projectileFlightSeconds=seconds)
        if (distance := travel.estimate(seconds)) is not None:
            cast["projectileTravelUnits"] = distance
    for candidates in other_proposals.values():
        if len(candidates) != 1:
            continue
        cast, seconds = candidates[0]
        cast.update(outcome="non-champion", projectileFlightSeconds=seconds)
        if (distance := travel.estimate(seconds)) is not None:
            cast["projectileTravelUnits"] = distance


@lru_cache(maxsize=12)
def _cast_rows(
    path,
    stamp,
    digest,
    roster,
    *,
    collect_cooldowns=False,
    recursion_players=(),
    awakening_players=(),
    mystic_punch_players=(),
    item_loadouts=(),
    combat_players=(),
    collect_current_health=False,
    bloodthirster_players=(),
    collect_heartsteel=False,
    collect_boom_bass=False,
    collect_frozen_heart=False,
    collect_big_brain=False,
    collect_mark=False,
    elixir_owners=(),
    collect_knights_vow=False,
    collect_timed_augments=False,
    collect_periodic_items=False,
    collect_snowball=False,
    collect_stormsurge=False,
    en_passant_players=(),
    echo_ludens_items=(),
):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            return None
    participants = [
        dict(id=pid, team=team, champion=champion, summonerName=name)
        for pid, team, champion, name in roster
    ]
    order, footer = _footer_roster(path, participants, BUILD)
    zap_cast_counts = {}
    for owner, player in zip(order, footer, strict=True):
        if player["SKIN"] != "Jinx":
            continue
        count = player.get("SPELL2_CAST")
        if type(count) is int and count >= 0:
            zap_cast_counts[owner] = count
        elif isinstance(count, str) and count.isascii() and count.isdecimal() and len(count) <= 10:
            zap_cast_counts[owner] = int(count)
    senders = {973: set(), 1214: set()}
    packets = {}
    launches = {}
    mark_launches = {}
    mark_collisions = set()
    mark_releases = set()
    mark_terminations = {}
    collisions = set()
    projectiles = set()
    interrupted = set()
    completed = set()
    varus_terminals = set()
    buff_packets = set()
    buff_snapshots = set()
    cooldown_packets = defaultdict(list)
    skill_choices = defaultdict(set)
    attribute_packets = []
    quest_packets = []
    attack_starts = defaultdict(set)
    attack_companions = defaultdict(set)
    release_candidates = defaultdict(lambda: defaultdict(set))
    collect_attacks = any(champion in AUTO_ATTACK_CHAMPIONS for _, _, champion, _ in roster)
    has_control_caster = collect_snowball or any(
        champion in CONTROL_CHAMPIONS for _, _, champion, _ in roster
    )
    active_spells = {
        PROJECTILE_ABILITIES[champion]
        for _, _, champion, _ in roster
        if champion in PROJECTILE_ABILITIES
    }
    collect_varus_charge = PROJECTILE_ABILITIES["Varus"] in active_spells
    collect_pyke_charge = any(champion == "Pyke" for _, _, champion, _ in roster)
    collect_ivern = any(champion == "Ivern" for _, _, champion, _ in roster)
    collect_zap = any(champion == "Jinx" for _, _, champion, _ in roster)
    collect_nidalee = any(champion == "Nidalee" for _, _, champion, _ in roster)
    collect_thresh = any(champion == "Thresh" for _, _, champion, _ in roster)
    collect_mundo = any(champion == "DrMundo" for _, _, champion, _ in roster)
    mundo_cast_ticks = set()
    spawned_launch_packets = defaultdict(set)
    spawned_terminals = defaultdict(set)
    nidalee_cooldowns = defaultdict(set)
    nidalee_cast_shapes = defaultdict(set)
    thresh_shapes = defaultdict(set)
    thresh_q_timers = defaultdict(lambda: defaultdict(set))
    collect_xerath_q = any(champion == "Xerath" for _, _, champion, _ in roster)
    zap_shapes = defaultdict(set)
    zap_projectile_spawns = {}
    zap_completions = set()
    xerath_shapes = defaultdict(set)
    short_wild_cards = set()
    card_collision_frames = defaultdict(set)
    native_echo_damage = defaultdict(list)
    impact_damage_packets = []
    en_passant_proc_packets = set()
    non_champion_damage_packets = []
    item_tracker_blocks = []
    area_visuals, area_created = {}, set()
    spawn_packets = defaultdict(set)
    collect_echo_area = any(champion in ECHO_AREA_SPELLS for _, _, champion, _ in roster)
    damage_profile = (
        DAMAGE_PROFILES[BUILD]
        if collect_echo_area or PROJECTILE_ABILITIES["TwistedFate"] in active_spells
        else None
    )
    for position, (kind, chunk, time, packet, sender, payload) in enumerate(
        iter_blocks(path, new_format=True)
    ):
        if item_loadouts and (
            packet in (840, 797, 226, 817) or (kind == 2 and chunk == 1 and packet in senders)
        ):
            item_tracker_blocks.append((kind, chunk, time, packet, sender, payload))
        if kind == 2 and chunk == 1 and packet in senders:
            senders[packet].add(sender)
        if kind == 1 and packet == CAST_PACKET and time >= 0:
            packets.setdefault((time, sender, payload), len(packets))
        if (
            en_passant_players
            and kind == 1
            and packet == 75
            and time > 0
            and len(payload) in (7, 8)
            and payload[2:6] == b"\x4f\xb6\x55\x8d"
        ):
            en_passant_proc_packets.add((round(time, 3), sender))
        if (
            (collect_nidalee or collect_thresh or collect_zap or collect_mundo)
            and kind == 1
            and time >= 0
        ):
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            shape = packet, len(payload)
            if collect_mundo and shape == (646, 13):
                mundo_cast_ticks.add((sender, tick))
            if (
                collect_nidalee
                and shape in NIDALEE_LONG_Q_SHAPES
                and (packet != COOLDOWN_PACKET or payload[:2] in NIDALEE_LONG_Q_HEADERS)
            ):
                nidalee_cast_shapes[sender, tick].add(shape)
            if collect_thresh and (shape in THRESH_CAST_SHAPES or shape in THRESH_RELEASE_SHAPES):
                thresh_shapes[sender, tick].add(shape)
            if packet in PROJECTILE_SPAWN_PACKETS or (
                packet == ATTACK_RELEASE_CANDIDATE_PACKET and len(payload) in (3, 4)
            ):
                spawned_launch_packets[tick].add((sender, packet, payload))
            elif packet in (
                PROJECTILE_COLLISION_PACKET,
                PROJECTILE_DESTROY_PACKET,
                PROJECTILE_COMPLETE_PACKET,
            ):
                spawned_terminals[sender].add((tick, packet, payload))
            elif packet == COOLDOWN_PACKET:
                reading = decode_cooldown(payload)
                if reading and reading[0] == 0 and reading[1] > 0:
                    if collect_nidalee:
                        nidalee_cooldowns[sender].add(tick)
                    if collect_thresh:
                        thresh_q_timers[sender][tick].add(reading[1])
        if collect_xerath_q and kind == 1 and (packet, len(payload)) in XERATH_Q_RELEASE_SHAPES:
            xerath_shapes[sender, time].add((packet, len(payload)))
        if (
            collect_zap
            and kind == 1
            and time >= 0
            and (packet, len(payload)) in JINX_ZAP_CAST_SHAPES
        ):
            zap_shapes[sender, round(time, 3)].add((packet, len(payload)))
        if collect_zap and kind == 1 and time >= 0:
            if packet in (PROJECTILE_CREATE_PACKET, 66, 314, 591):
                zap_projectile_spawns[sender] = (
                    round(time * REPLAY_TICKS_PER_SECOND),
                    packet,
                    len(payload),
                )
            elif packet == PROJECTILE_COMPLETE_PACKET and payload == b"j":
                spawn = zap_projectile_spawns.get(sender)
                end = round(time * REPLAY_TICKS_PER_SECOND)
                if spawn == (end - 14, 66, 2):
                    zap_completions.add((sender, end - 14, end))
        if (
            (
                bloodthirster_players
                or mystic_punch_players
                or collect_zap
                or collect_mundo
                or collect_nidalee
                or collect_thresh
                or collect_mark
                or en_passant_players
            )
            and kind == 1
            and time >= 0
            and packet == DAMAGE_PROFILES[BUILD].packet_id
        ):
            non_champion_damage_packets.append((time, payload))
        if kind == 1 and damage_profile is not None and packet == damage_profile.packet_id:
            native_echo_damage[round(time, 3)].append((time, payload))
        if (
            (en_passant_players or collect_knights_vow or collect_stormsurge)
            and kind == 1
            and packet == DAMAGE_PROFILES[BUILD].packet_id
        ):
            impact_damage_packets.append((time, payload))
        if kind == 1 and collect_echo_area and time >= 0:
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            if packet in (66, 314, 591):
                spawn_packets[tick, sender].add(packet)
            elif packet == PROJECTILE_CREATE_PACKET:
                area_visuals.pop(sender, None)
                if ECHO_VISUAL in payload[-65:]:
                    area_visuals[sender] = time
            elif packet == PROJECTILE_COMPLETE_PACKET and payload == b"\x6a":
                start = area_visuals.get(sender)
                if start is not None and round((time - start) * REPLAY_TICKS_PER_SECOND) == 19:
                    area_created.add((sender, start))
        if collect_attacks and kind == 1 and time >= 0:
            if packet == ATTACK_START_PACKET and len(payload) == 14:
                attack_starts[sender].add((time, payload[1]))
            elif packet == ATTACK_COMPANION_PACKET:
                attack_companions[sender].add(time)
            elif packet == ATTACK_RELEASE_CANDIDATE_PACKET and len(payload) in (3, 4):
                release_candidates[sender][round(time * REPLAY_TICKS_PER_SECOND)].add(time)
        if kind == 1 and (
            (
                packet == 631
                and (
                    has_control_caster
                    or collect_heartsteel
                    or collect_boom_bass
                    or collect_frozen_heart
                    or collect_big_brain
                    or collect_varus_charge
                    or collect_pyke_charge
                    or collect_ivern
                    or elixir_owners
                    or collect_zap
                    or collect_xerath_q
                    or collect_timed_augments
                    or collect_periodic_items
                    or collect_stormsurge
                    or collect_cooldowns
                    or recursion_players
                )
            )
            or (
                packet == 838
                and (
                    has_control_caster
                    or collect_xerath_q
                    or collect_boom_bass
                    or collect_frozen_heart
                    or collect_varus_charge
                    or collect_pyke_charge
                    or elixir_owners
                    or collect_timed_augments
                    or collect_periodic_items
                    or collect_stormsurge
                    or collect_cooldowns
                )
            )
        ):
            buff_packets.add((time, packet, sender, payload))
        if (elixir_owners or collect_knights_vow) and kind == 2 and packet in (631, 838):
            buff_snapshots.add((time, packet, sender, payload))
        if (
            recursion_players
            and kind == 1
            and packet == 677
            and time >= 0
            and 2 <= len(payload) <= 4
        ):
            skill_choices[sender].add((time, payload))
        if (
            (collect_cooldowns or awakening_players or mystic_punch_players or recursion_players)
            and kind == 1
            and packet == COOLDOWN_PACKET
            and time >= 0
        ):
            cooldown_packets[sender].append((time, payload))
        if combat_players and kind == 1 and packet == ATTRIBUTE_PROFILE["packetId"] and time >= 0:
            attribute_packets.append((time, payload))
        if collect_heartsteel and packet in (304, 1175):
            quest_packets.append((time, position, kind, packet, payload))
        if collect_mark and kind == 1 and time >= 0:
            if packet == 875 and payload[2:] == MARK_RELEASE_TAIL:
                mark_releases.add((time, sender))
            elif packet == PROJECTILE_CREATE_PACKET:
                mark_launches[sender] = time
            elif packet in (PROJECTILE_COLLISION_PACKET, PROJECTILE_DESTROY_PACKET) or (
                packet == PROJECTILE_COMPLETE_PACKET and payload == b"j"
            ):
                launch = mark_launches.get(sender)
                if launch is not None:
                    mark_terminations.setdefault((sender, launch), (time, packet))
                    if packet == PROJECTILE_COLLISION_PACKET and len(payload) == 17:
                        target = COLLISION_TARGET.get(payload[-1])
                        if target is not None and 0 < time - launch <= 1.5:
                            mark_collisions.add((sender, launch, time, target))
        if kind != 1 or not active_spells:
            continue
        if packet == PROJECTILE_CREATE_PACKET:
            launches.pop(sender, None)
            matched = [
                spell
                for spell in active_spells
                if all(s in payload for s in spell.launch_signatures)
            ]
            if len(matched) == 1:
                spell = matched[0]
                launches[sender] = (time, spell)
                projectiles.add((sender, time, spell))
        if sender not in launches:
            continue
        launch, spell = launches[sender]
        if time < launch:
            continue
        if packet in (PROJECTILE_COLLISION_PACKET, PROJECTILE_DESTROY_PACKET):
            interrupted.add((sender, launch, spell))
            if (
                packet == PROJECTILE_COLLISION_PACKET
                and len(payload) in (17, 19)
                and spell.name == WILD_CARDS
            ):
                card_collision_frames[sender, launch, spell].add(round(time, 3))
            if packet == PROJECTILE_COLLISION_PACKET and len(payload) == 17:
                target = COLLISION_TARGET.get(payload[-1])
                if target is None and spell.name in (VARUS_PIERCING_ARROW, XERATH_SHOCKING_ORB):
                    target = ADDITIONAL_COLLISION_TARGETS.get(payload[-1])
                if target is not None:
                    collisions.add((sender, launch, spell, time, target))
        if packet == PROJECTILE_COMPLETE_PACKET and payload == b"\x6a":
            if round((time - launch) * 30) in spell.full_range_ticks:
                completed.add((sender, launch, spell, time))
            elif spell.name == WILD_CARDS and round((time - launch) * 30) == 19:
                short_wild_cards.add((sender, launch, spell))
            if spell.name == VARUS_PIERCING_ARROW and 0 <= time - launch <= 0.85:
                varus_terminals.add((sender, launch, time))
    if senders[973] != senders[1214] or len(senders[973]) != len(order):
        return None
    stat = path.stat()
    if stamp != (stat.st_size, stat.st_mtime_ns):
        return None
    owners = dict(zip(sorted(senders[973]), order))
    item_trackers = None
    if item_loadouts:
        try:
            item_trackers = extract_replay_item_trackers(
                path,
                BUILD,
                participants,
                selected_items=dict(item_loadouts),
                include_history=True,
                blocks=item_tracker_blocks,
            )
            current = path.stat()
            if stamp != (current.st_size, current.st_mtime_ns):
                item_trackers = None
        except OSError, ValueError, RuntimeError, KeyError, struct.error, IndexError:
            pass
    native_wooglet = set()
    for _, _, time, packet, sender, payload in item_tracker_blocks:
        if packet != 840 or sender not in owners:
            continue
        try:
            if decode_item_add(payload)["itemId"] == WOOGLET_WITCHCAP:
                native_wooglet.add((owners[sender], time))
        except ValueError, KeyError, IndexError, struct.error:
            continue
    combat = combat_observations(
        attribute_packets,
        {entity: owner for entity, owner in owners.items() if owner in combat_players},
        include_current_health=collect_current_health,
    )
    champions = {pid: champion for pid, _, champion, _ in roster}
    cooldowns = defaultdict(list)
    for sender, owner in owners.items():
        if champions[owner] in AXIOM_COOLDOWN_CHAMPIONS:
            for time, payload in cooldown_packets.get(sender, ()):
                reading = decode_cooldown(payload)
                if reading is None:
                    cooldowns[owner].append((time, None))
                elif reading[0] == 3:
                    cooldowns[owner].append((time, reading[1:]))
    buff_events, failed_targets = _buff_events(buff_packets, owners)
    awakening_refunds = _awakening_refreshes(
        cooldown_packets, buff_events, owners, awakening_players, failed_targets
    )
    cassiopeia_upgrades = defaultdict(set)
    if collect_cooldowns:
        for _, added, owner, _, effect, source in buff_events:
            if (
                added
                and owner == source
                and owner not in failed_targets
                and champions[owner] == "Cassiopeia"
                and effect in CASSIOPEIA_UPGRADE_MARKERS
            ):
                cassiopeia_upgrades[owner].add(effect)
    snapshot_events, _ = _buff_events(
        buff_snapshots,
        owners
        if collect_knights_vow
        else {entity: owner for entity, owner in owners.items() if owner in elixir_owners},
    )
    control = (
        _paired_control_events(
            [event for event in buff_events if event[2] not in failed_targets],
            {pid: (team, champion) for pid, team, champion, _ in roster},
        )
        if has_control_caster
        else []
    )
    heartsteel = [
        (time, owner, target)
        for time, added, target, _, effect, owner in buff_events
        if collect_heartsteel and added and effect == HEARTSTEEL_TARGET_COOLDOWN and owner
    ]
    quests, _ = observe_quests(
        quest_packets,
        build=BUILD,
        additive_quests={HEARTSTEEL_HEALTH_QUEST},
        history_quests={HEARTSTEEL_HEALTH_QUEST},
    )
    heartsteel_health = {
        order[ordinal - 1]: observation
        for (ordinal, quest), observation in quests.items()
        if 1 <= ordinal <= len(order) and quest == HEARTSTEEL_HEALTH_QUEST
    }
    boom_bass = (
        [event for event in buff_events if event[4] in BOOM_BASS_EFFECTS]
        if collect_boom_bass
        else []
    )
    aura_slots = {
        (target, slot)
        for _, _, target, slot, effect, _ in buff_events
        if collect_frozen_heart and effect == FROZEN_HEART_AURA
    }
    frozen_heart = [event for event in buff_events if event[2:4] in aura_slots]
    auto_attacks = attack_start_candidates(
        owners,
        {
            sender: frames
            for sender, frames in attack_starts.items()
            if champions.get(owners.get(sender)) in AUTO_ATTACK_CHAMPIONS
        },
        attack_companions,
    )
    revolution_candidates = {
        owner
        for _, added, owner, _, effect, source in buff_events
        if added and effect == ULTIMATE_REVOLUTION_COOLDOWN and owner == source
    }
    revolution_timers = {
        owner: [
            (time, reading[1], reading[2])
            for time, payload in cooldown_packets.get(sender, ())
            if (reading := decode_cooldown(payload)) and reading[0] == 3
        ]
        for sender, owner in owners.items()
        if owner in revolution_candidates
    }
    observations = (
        control,
        cooldowns,
        combat,
        heartsteel,
        heartsteel_health,
        boom_bass,
        frozen_heart,
        auto_attacks,
        _varus_charge_ends(buff_events, champions),
        varus_terminals,
        {
            (owner, target, round(time, 3))
            for time, added, target, _, effect, owner in buff_events
            if added and effect == JINX_ZAP_REVEAL and champions.get(owner) == "Jinx"
        },
        snapshot_events if collect_knights_vow else (),
        [
            *[event for event in buff_events if event[2] in elixir_owners],
            *[event for event in snapshot_events if event[2] in elixir_owners],
        ],
        [
            (time, target)
            for time, added, target, _, effect, source in buff_events
            if collect_big_brain and added and effect == BIG_BRAIN_COOLDOWN and source == target
        ],
        [
            event
            for event in buff_events
            if event[2] not in failed_targets
            and (
                event[4] != ULTIMATE_REVOLUTION_COOLDOWN
                or not event[1]
                or any(
                    abs(time - event[0]) <= 0.12 and remaining <= 0.51
                    for time, remaining, _ in revolution_timers.get(event[2], ())
                )
            )
        ]
        if collect_timed_augments
        else (),
        [event for event in buff_events if event[2] not in failed_targets]
        if collect_periodic_items
        else (),
        {
            owner: release_candidates[sender]
            for sender, owner in owners.items()
            if champions[owner] in RANGED_WINDUP_PROFILES and sender in release_candidates
        },
        [event for event in buff_events if event[4] == SQUALL_MARK] if collect_stormsurge else (),
        revolution_cooldown_windows(buff_events) if collect_cooldowns else {},
        revolution_timers,
        death_defied_windows([event for event in buff_events if event[2] not in failed_targets])
        if collect_cooldowns
        else {},
        [
            event
            for event in buff_events
            if champions.get(event[2]) == "Pyke" and event[2] not in failed_targets
        ]
        if collect_cooldowns
        else (),
    )
    varus_spell = PROJECTILE_ABILITIES["Varus"]
    varus_launches = Counter(
        round(time, 3) for _, time, spell in projectiles if spell == varus_spell
    )
    varus_releases = set()
    verified_buffs = [event for event in buff_events if event[2] not in failed_targets]
    xerath_closures, xerath_open = _charge_closures(
        verified_buffs, champions, "Xerath", XERATH_Q_CHARGE
    )
    pyke_casts, pyke_duplicates = _pyke_charge_releases(packets, owners, verified_buffs, champions)
    triggerseed = (
        _ivern_triggerseed_casts(packets, owners, verified_buffs, champions)
        if collect_ivern
        else set()
    )
    xerath_casts = {}
    xerath_area_frames = set()
    casts = []
    nidalee_cast_frames = set()
    nidalee_flights = {}
    thresh_cast_frames = set()
    thresh_flights = {}
    mundo_cast_frames = set()
    mundo_flights = {}
    zap_packets = defaultdict(dict)
    for (time, sender, payload), index in sorted(packets.items()):
        if sender not in owners or index in pyke_duplicates:
            continue
        owner = owners[sender]
        if (
            champions[owner] == "Jinx"
            and zap_shapes.get((sender, round(time, 3))) == JINX_ZAP_CAST_SHAPES
        ):
            zap_packets[owner, round(time, 3)][payload] = str(index)
        ability = _cast_ability(champions[owner], payload)
        if index in pyke_casts:
            ability = PYKE_BONE_SKEWER
        if index in triggerseed:
            ability = IVERN_TRIGGERSEED
        if champions[owner] == "DrMundo" and (
            payload[-4:-1] == MUNDO_BONESAW_CAST or payload.endswith(MUNDO_BONESAW_ALT_SUFFIX)
        ):
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            if (sender, tick) in mundo_cast_ticks:
                frame = owner, tick
                if frame in mundo_cast_frames:
                    continue
                mundo_cast_frames.add(frame)
                ability = MUNDO_INFECTED_BONESAW
                flight = _spawned_projectile_flight(
                    tick + 8,
                    sender,
                    owners,
                    spawned_launch_packets,
                    spawned_terminals,
                    (16,),
                    retain_unidentified=True,
                )
                if flight:
                    mundo_flights[str(index)] = flight
        if champions[owner] == "Nidalee" and NIDALEE_JAVELIN_CAST in payload[-5:]:
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            if tick in nidalee_cooldowns[sender] or (
                nidalee_cast_shapes.get((sender, tick)) == NIDALEE_LONG_Q_SHAPES
            ):
                frame = owner, tick
                if frame in nidalee_cast_frames:
                    continue
                nidalee_cast_frames.add(frame)
                ability = NIDALEE_JAVELIN_TOSS
                flight = _spawned_projectile_flight(
                    tick + NIDALEE_RELEASE_TICKS,
                    sender,
                    owners,
                    spawned_launch_packets,
                    spawned_terminals,
                    (NIDALEE_FULL_RANGE_TICKS,),
                    retain_unidentified=True,
                )
                if flight:
                    nidalee_flights[str(index)] = flight
        if champions[owner] == "Thresh" and THRESH_HOOK_CAST in payload[-5:]:
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            if THRESH_CAST_SHAPES <= thresh_shapes[sender, tick]:
                frame = owner, tick
                if frame in thresh_cast_frames:
                    continue
                thresh_cast_frames.add(frame)
                ability = THRESH_DEATH_SENTENCE
                launch = tick + THRESH_RELEASE_TICKS
                if THRESH_RELEASE_SHAPES & thresh_shapes[sender, launch]:
                    flight = _spawned_projectile_flight(
                        launch,
                        sender,
                        owners,
                        spawned_launch_packets,
                        spawned_terminals,
                        THRESH_FULL_RANGE_TICKS,
                        retain_unidentified=True,
                    )
                    if flight:
                        thresh_flights[str(index)] = flight
        if ability in XERATH_AREA_CASTS.values():
            frame = owner, time, ability
            if frame in xerath_area_frames:
                continue
            xerath_area_frames.add(frame)
        if (
            (owner, time) in xerath_closures
            and xerath_shapes.get((sender, time)) == XERATH_Q_RELEASE_SHAPES
            and XERATH_Q_RELEASE_SUFFIX in payload[-7:]
        ):
            start = xerath_closures.pop((owner, time))
            ability = XERATH_ARCANOPULSE
            xerath_casts[str(index)] = (time - start, True)
        if ability == VARUS_PIERCING_ARROW:
            stamp = round(time, 3)
            if varus_launches[stamp] != 1:
                ability = None
            elif (owner, stamp) in varus_releases:
                continue
            else:
                varus_releases.add((owner, stamp))
        casts.append((str(index), time, owner, ability))
    zap_pairs = defaultdict(list)
    zap_starts = []
    for (owner, time), candidates in zap_packets.items():
        if len(candidates) == 2:
            short, long = sorted(candidates, key=len)
            if len(long) - len(short) == 7 or (len(short), len(long)) == (122, 125):
                zap_pairs[owner].append((candidates[short], candidates[long]))
                zap_starts.append((candidates[short], owner, round(time * REPLAY_TICKS_PER_SECOND)))
    zap_flights = (
        _zap_projectile_flights(
            zap_starts, owners, packets, spawned_launch_packets, spawned_terminals, zap_completions
        )
        if zap_starts
        else {}
    )
    mystic_cooldowns = {
        owner: [
            (time, decode_cooldown(payload)) for time, payload in cooldown_packets.get(sender, ())
        ]
        for sender, owner in owners.items()
        if owner in mystic_punch_players
    }
    observations += (
        dict(zap_pairs),
        zap_cast_counts,
        zap_flights,
        awakening_refunds,
        mystic_cooldowns,
    )
    for (owner, close), start in xerath_closures.items():
        cast_id = f"xerath-q-{owner}-{close}"
        casts.append((cast_id, start, owner, XERATH_ARCANOPULSE))
        xerath_casts[cast_id] = (close - start, False)
    for owner, start in xerath_open:
        cast_id = f"xerath-q-open-{owner}-{start}"
        casts.append((cast_id, start, owner, XERATH_ARCANOPULSE))
    casts.sort(key=lambda row: row[1])
    vital_markers = {
        (time, owners[sender]) for time, sender in en_passant_proc_packets if sender in owners
    }
    observations += (
        xerath_casts,
        nidalee_flights,
        thresh_flights,
        mundo_flights,
        {
            owner: thresh_q_timers[sender]
            for sender, owner in owners.items()
            if champions[owner] == "Thresh" and sender in thresh_q_timers
        },
        cassiopeia_upgrades,
        {str(index): charge for index, charge in pyke_casts.items()},
        paired_vital_damage(
            impact_damage_packets,
            DAMAGE_PROFILES[BUILD].decoder,
            owners,
            en_passant_players,
            vital_markers,
        )
        if en_passant_players
        else (set(), set(), {}),
        vital_markers,
        replicated_damage_types(impact_damage_packets, owners)
        if collect_knights_vow or collect_stormsurge
        else {},
        native_wooglet,
        {
            owner: [
                (time, *reading[1:])
                for time, payload in cooldown_packets.get(sender, ())
                if (reading := decode_cooldown(payload)) and reading[0] == 2
            ]
            for sender, owner in owners.items()
            if owner in recursion_players
        },
        {
            owner: sorted(skill_choices[sender])
            for sender, owner in owners.items()
            if owner in recursion_players
        },
        {
            (owner, round(time * REPLAY_TICKS_PER_SECOND))
            for time, added, owner, _, effect, source in buff_events
            if added
            and owner == source
            and owner in recursion_players
            and owner not in failed_targets
            and effect == VLADIMIR_E_CHARGE
        },
    )
    target_ids = {sender & 255: owner for sender, owner in owners.items()}
    if len(target_ids) != len(owners):
        return casts, {}, {}, {}, observations, (), {}, [], item_trackers
    impacts, shot_groups, expiries = defaultdict(list), defaultdict(list), defaultdict(list)
    wild_cards = PROJECTILE_ABILITIES["TwistedFate"]
    normal_cards = {shot[:3] for shot in completed if shot[2] == wild_cards}
    volleys = defaultdict(set)
    for shot in projectiles:
        if shot[2] == wild_cards:
            volleys[round(shot[1] * REPLAY_TICKS_PER_SECOND)].add(shot)
    verified_cards = set()
    mixed_cards, ordinary_cards = {}, {}
    for tick, volley in volleys.items():
        cards = volley & normal_cards
        if len(cards) == 3 and (
            len(volley) == 3 or (len(volley) == 4 and volley - cards <= short_wild_cards)
        ):
            verified_cards.update(cards)
            if len(volley) == 4:
                # The other projectile's outcome is unresolved.
                interrupted.update(cards)
                visual, _, _ = next(iter(volley - cards))
                mixed_cards[tick] = (min(shot[1] for shot in cards), visual)
            else:
                ordinary_cards[tick] = (min(shot[1] for shot in cards), cards)
    for sender, launch, spell, time, target in sorted(collisions):
        if target in target_ids and (
            spell != wild_cards or (sender, launch, spell) in verified_cards
        ):
            impacts[spell].append((sender, launch, time, target_ids[target]))
    for sender, launch, spell in sorted(projectiles, key=lambda shot: shot[1]):
        if spell != wild_cards or (sender, launch, spell) in verified_cards:
            shot_groups[spell].append((sender, launch))
    for sender, launch, spell, time in sorted(completed):
        if (sender, launch, spell) not in interrupted and (
            spell != wild_cards or (sender, launch, spell) in verified_cards
        ):
            expiries[spell].append((sender, launch, time))
    mark_impacts = [
        (sender, launch, time, target_ids[target])
        for sender, launch, time, target in mark_collisions
        if target in target_ids
    ]
    mark_expiries = defaultdict(list)
    mark_terminals = defaultdict(list)
    binding_casts = [time for _, time, _, ability in casts if ability == MORGANA_DARK_BINDING]
    named_projectiles = {
        (entity, launch)
        for entity, launch, spell in projectiles
        if spell.name != MORGANA_DARK_BINDING
        or any(
            -HIT_TOLERANCE <= launch - time <= spell.windup + HIT_TOLERANCE
            for time in binding_casts
        )
    }
    for (entity, launch), (end, packet) in mark_terminations.items():
        tick = round(launch * REPLAY_TICKS_PER_SECOND)
        travel_ticks = round(end * REPLAY_TICKS_PER_SECOND) - tick
        if entity not in owners and 0 < travel_ticks <= 41:
            mark_terminals[tick].append((end, packet, (entity, launch) in named_projectiles))
        if (
            entity not in owners
            and (entity, launch) not in named_projectiles
            and packet == PROJECTILE_COMPLETE_PACKET
            and 39 <= travel_ticks <= 41
        ):
            mark_expiries[tick].append(end)
    mark_release_frames = [
        (owners[sender], round(time * REPLAY_TICKS_PER_SECOND))
        for time, sender in mark_releases
        if sender in owners
    ]
    native_damage = damage_profile, native_echo_damage
    teams = {owner: team for owner, team, _, _ in roster}
    echoes = _wild_cards_echoes(
        casts,
        mixed_cards,
        ordinary_cards,
        card_collision_frames,
        native_damage,
        owners,
        teams,
        combat,
        {(item, owner): windows for item, owner, windows in echo_ludens_items},
    )
    echoes.update(
        _area_echoes(casts, area_created, spawn_packets, native_damage, owners, teams, champions)
    )
    damage_owners = {
        *bloodthirster_players,
        *mystic_punch_players,
        *en_passant_players,
        *(
            owner
            for owner, champion in champions.items()
            if champion in ("Jinx", "DrMundo", "Nidalee", "Thresh")
        ),
    }
    non_champion_damage = non_champion_damage_events(
        non_champion_damage_packets,
        owners,
        champions,
        damage_owners,
        BUILD,
        mark_players={owner for owner, _ in mark_release_frames},
    )
    return (
        casts,
        impacts,
        shot_groups,
        expiries,
        observations,
        mark_impacts,
        (mark_release_frames, dict(mark_expiries), dict(mark_terminals)),
        echoes,
        non_champion_damage,
        item_trackers,
    )


def _wild_cards_echoes(
    casts, mixed, ordinary, collisions, damage, owners, teams, combat=None, items=None
):
    if not mixed:
        return {}
    cast_ticks = defaultdict(set)
    for identifier, time, _, ability in casts:
        if ability == WILD_CARDS:
            tick = round(time * REPLAY_TICKS_PER_SECOND)
            for offset in (8, 9):
                cast_ticks[tick + offset].add(identifier)
    proposals = []
    for tick, (launch, visual) in mixed.items():
        candidates = [
            delayed
            for delayed in range(tick + 35, tick + 38)
            if delayed in ordinary and not cast_ticks.get(delayed)
        ]
        if len(cast_ticks.get(tick, ())) == len(candidates) == 1:
            identifier = next(iter(cast_ticks[tick]))
            delayed = candidates[0]
            proposals.append((identifier, delayed, launch, visual + 2))
    cast_claims = Counter(identifier for identifier, *_ in proposals)
    volley_claims = Counter(delayed for _, delayed, *_ in proposals)
    source_claims = Counter(source for *_, source in proposals)
    cast_owners = {identifier: owner for identifier, _, owner, _ in casts}
    profile, packets = damage
    echoes = {}
    for identifier, delayed, launch, source in proposals:
        if cast_claims[identifier] != 1 or volley_claims[delayed] != 1:
            continue
        time, cards = ordinary[delayed]
        echo = {"kind": "volley", "time": time, "delayFromLaunch": time - launch, "damage": []}
        echoes[identifier] = echo
        if source in owners or source_claims[source] != 1:
            continue
        frames = {stamp for card in cards for stamp in collisions.get(card, ())}
        for stamp in sorted(frames):
            for at, payload in packets.get(stamp, ()):
                if not time < at <= time + 44 / REPLAY_TICKS_PER_SECOND + 0.002:
                    continue
                hit = _echo_damage_hit(
                    profile,
                    at,
                    payload,
                    source,
                    owners,
                    teams,
                    cast_owners[identifier],
                    "TwistedFate",
                    "SealFateMissile",
                )
                if hit:
                    echo["damage"].append(hit)
        secondary = _wild_cards_secondary_damage(
            profile,
            packets,
            source,
            owners,
            teams,
            cast_owners[identifier],
            echo["damage"],
            combat,
            items,
        )
        if secondary:
            echo["secondaryDamage"] = secondary
        impact_frames = {
            stamp
            for hit in echo["damage"]
            for stamp in range(round(hit["time"] * 1000), round(hit["time"] * 1000) + 611)
        }
        missiles = []
        for stamp in sorted(impact_frames):
            for at, payload in set(packets.get(stamp / 1000, ())):
                hit = _echo_damage_hit(
                    profile,
                    at,
                    payload,
                    source,
                    owners,
                    teams,
                    cast_owners[identifier],
                    "TwistedFate",
                    LUDENS_ECHO_MISSILE,
                )
                if hit:
                    missiles.append(hit)
        if missiles:
            echo["ludensDamage"] = missiles
        inferred_ludens = _wild_cards_ludens_primary(profile, packets, source, owners, secondary)
        if inferred_ludens:
            echo["ludensPrimaryDamage"] = inferred_ludens
    return echoes


def _wild_cards_ludens_primary(profile, packets, source, owners, secondary):
    chains = defaultdict(list)
    for hit in secondary:
        chains[hit["targetId"]].append(hit)
    inferred = []
    for target, primary_hits in chains.items():
        center = round((primary_hits[0]["time"] + 0.501) * 1000)
        bolts = []
        for stamp in range(center - 3, center + 4):
            for _, payload in set(packets.get(stamp / 1000, ())):
                try:
                    packet = profile.decoder(payload)
                except ValueError, RuntimeError, IndexError, struct.error:
                    continue
                entity = packet.get("field24")
                if (
                    packet.get("field40") == source
                    and entity
                    and owners.get(entity) != target
                    and packet.get("amount", 0) > 0
                    and classify(packet, "TwistedFate", BUILD).get("effectHash")
                    == LUDENS_ECHO_MISSILE
                ):
                    bolts.append(entity)
        if len(bolts) == len(set(bolts)) and len(primary_hits) + len(bolts) == 6:
            inferred.append(primary_hits)
    return inferred[0] if len(inferred) == 1 else []


def _varying_ludens_repeats(frames, combat, items, owner, target):
    if any(len(frame) != 1 for frame in frames):
        return []
    chain = [frame[0] for frame in frames]
    start, end = chain[0]["time"], chain[-1]["time"]
    for item, holder in ((6655, owner), (SHADOWFLAME, owner), (3143, target)):
        windows = items.get((item, holder), ())
        slot = bisect_left(windows, start, key=lambda row: row[0]) - 1
        if slot < 0 or not windows[slot][1]:
            return []
        if slot + 1 < len(windows) and windows[slot + 1][0] <= end:
            return []

    baseline = chain[0]["amount"] / 5
    if any(abs(hit["amount"] - baseline) >= 0.02 for hit in chain[1:3]):
        return []
    if all(abs(hit["amount"] - baseline) < 0.02 for hit in chain[3:]):
        return []

    def observed(holder, field, at):
        readings = combat.get((holder, field), ())
        index = bisect_right(readings, at, key=lambda row: row[0]) - 1
        if index >= 0 and at - readings[index][0] <= 65:
            return readings[index][1]
        return None

    def inputs(at):
        return (
            observed(owner, "unscaledAbilityPower", at),
            observed(owner, "abilityPowerMultiplierBonus", at),
            observed(owner, "flatMagicPen", at),
            observed(owner, "magicResistanceRemaining", at),
        )

    owner_inputs = inputs(chain[1]["time"])
    base_mr = observed(target, "magicResistance", chain[1]["time"])
    health = combat.get((target, "currentHealth"), ())
    if base_mr is None or None in owner_inputs:
        return []
    _, _, flat, retain = owner_inputs
    # Randuin reduces only Shadowflame's 20% crit bonus, by 30%.
    critical = 1.14
    base_scale = 100 + max(0, base_mr * retain - flat)
    modifiers = []
    for hit in chain[1:]:
        at = hit["time"]
        mr = observed(target, "magicResistance", at)
        maximum = observed(target, "maxHealth", at)
        index = bisect_right(health, at, key=lambda row: row[0])
        if mr is None or not maximum or inputs(at) != owner_inputs:
            return []
        if not 0 < index < len(health):
            return []
        before, after = health[index - 1 : index + 1]
        if at - before[0] > 0.15 or after[0] - at > 0.15:
            return []
        if before[1] is None or after[1] is None:
            return []
        allowed = {critical if sample[1] < 0.4 * maximum else 1 for sample in (before, after)}
        base = baseline * base_scale / (100 + max(0, mr * retain - flat)) / critical
        matches = [modifier for modifier in allowed if abs(hit["amount"] - base * modifier) < 0.02]
        if len(matches) != 1:
            return []
        modifiers.append(matches[0])
    if modifiers[:2] != [critical, critical] or modifiers[-1] != 1:
        return []
    if modifiers != sorted(modifiers, reverse=True):
        return []
    return chain


def _wild_cards_secondary_damage(
    profile, packets, source, owners, teams, owner, direct, combat=None, items=None
):
    targets = Counter(hit["targetId"] for hit in direct)
    result = []
    for hit in direct:
        target = hit["targetId"]
        if targets[target] != 1:
            continue
        frames = []
        for step in range(6):
            center = round((hit["time"] + step / 5) * 1000)
            margin = 1 if step == 0 else 3
            matches = []
            for stamp in range(center - margin, center + margin + 1):
                for time, payload in set(packets.get(stamp / 1000, ())):
                    damage = _echo_damage_hit(
                        profile,
                        time,
                        payload,
                        source,
                        owners,
                        teams,
                        owner,
                        "TwistedFate",
                        1782721020,
                    )
                    if damage and damage["targetId"] == target:
                        matches.append(damage)
            frames.append(matches)
        varying = (
            _varying_ludens_repeats(frames, combat, items, owner, target)
            if combat and items
            else []
        )
        if varying:
            result.extend(varying)
            continue
        chains = []
        for anchor in frames[0]:
            chain_hits = [anchor]
            for frame in frames[1:]:
                matching = [
                    row for row in frame if abs(row["amount"] - anchor["amount"] / 5) < 0.02
                ]
                if len(matching) != 1:
                    break
                chain_hits.extend(matching)
            if len(chain_hits) >= 3:
                chains.append(chain_hits)
        if len(chains) == 1:
            result.extend(chains[0])
    return result


def _echo_damage_hit(profile, time, payload, source, owners, teams, owner, champion, effect):
    try:
        packet = profile.decoder(payload)
    except ValueError, RuntimeError, IndexError, struct.error:
        return None
    target = owners.get(packet["field24"])
    amount = packet.get("amount")
    if (
        packet["field40"] == source
        and target is not None
        and teams[target] != teams[owner]
        and amount is not None
        and math.isfinite(amount)
        and amount > 0
    ):
        origin = classify(packet, champion, BUILD)
        if origin.get("effectHash" if isinstance(effect, int) else "effectName") == effect:
            return {"time": time, "targetId": target, "amount": amount}
    return None


def _area_echoes(casts, visuals, spawn_packets, damage, owners, teams, champions):
    if not visuals:
        return {}
    area_casts = defaultdict(list)
    for identifier, time, owner, ability in casts:
        profile = ECHO_AREA_SPELLS.get(champions[owner])
        if profile and ability == profile[1]:
            area_casts[round(time, 3)].append((identifier, owner, profile[2]))
    proposals = []
    for visual, time in sorted(visuals):
        source = visual + 2
        stamp = round(time, 3)
        tick = round(time * REPLAY_TICKS_PER_SECOND)
        candidates = area_casts.get(stamp, ())
        if (
            source not in owners
            and {66, 314, 591} <= spawn_packets[tick, source]
            and len(candidates) == 1
        ):
            proposals.append((*candidates[0], source, time))
    cast_claims = Counter(identifier for identifier, *_ in proposals)
    source_claims = Counter(source for _, _, _, source, _ in proposals)
    profile, packets = damage
    entities = {owner: entity for entity, owner in owners.items()}
    echoes = {}
    for identifier, owner, effect, source, start in proposals:
        if cast_claims[identifier] != 1 or source_claims[source] != 1:
            continue
        champion = champions[owner]
        inferred = champion in ("Darius", "Garen")
        offsets = (
            range(1666, 1676)
            if champion == "Darius"
            else range(898, 3905)
            if champion == "Garen"
            else range(898, 905)
        )
        hits = []
        for offset in offsets:
            for time, payload in packets.get(round(start + offset / 1000, 3), ()):
                hit = _echo_damage_hit(
                    profile,
                    time,
                    payload,
                    source,
                    owners,
                    teams,
                    owner,
                    champion,
                    0 if inferred else effect,
                )
                if not hit:
                    continue
                if champion == "Garen":
                    original_hits = (
                        _echo_damage_hit(
                            profile,
                            at,
                            original,
                            entities[owner],
                            owners,
                            teams,
                            owner,
                            champion,
                            effect,
                        )
                        for shift in range(898, 906)
                        for at, original in packets.get(round(time - shift / 1000, 3), ())
                        if at >= start - 0.001
                    )
                    if not any(
                        original and original["targetId"] == hit["targetId"]
                        for original in original_hits
                    ):
                        continue
                hits.append(hit)
        if hits:
            hemorrhage = []
            if champion == "Darius":
                for offset in range(3066, 3276):
                    for time, payload in packets.get(round(start + offset / 1000, 3), ()):
                        tick = _echo_damage_hit(
                            profile,
                            time,
                            payload,
                            source,
                            owners,
                            teams,
                            owner,
                            champion,
                            "DariusHemoMarker",
                        )
                        if (
                            tick
                            and tick not in hemorrhage
                            and any(
                                hit["targetId"] == tick["targetId"]
                                and 1.4 <= time - hit["time"] <= 1.6
                                for hit in hits
                            )
                        ):
                            hemorrhage.append(tick)
            echoes[identifier] = {
                "kind": "inferred-area" if inferred else "area",
                "time": hits[0]["time"],
                "damage": hits,
                **({"hemorrhageDamage": hemorrhage} if hemorrhage else {}),
            }
        else:
            echoes[identifier] = {"kind": "area-activation", "time": start, "damage": []}
    return echoes


def _paired_control_events(events, roster):
    active = {}
    intervals = []
    for time, batch in groupby(sorted(events), key=lambda row: row[0]):
        updates = defaultdict(set)
        for _, added, target, slot, effect, owner in batch:
            updates[target, slot].add((added, effect, owner))
        for (target, slot), changes in updates.items():
            key = (target, slot)
            if len(changes) != 1:
                active.pop(key, None)
                continue
            added, effect, owner = next(iter(changes))
            known = CONTROL_BUFFS.get(effect)
            if added:
                prior = active.pop(key, None)
                if prior is not None and prior[0] == effect:
                    active[key] = (effect, None, None)
                    continue
                if (
                    known
                    and owner in roster
                    and (known[0] is None or roster[owner][1] == known[0])
                    and roster[owner][0] != roster[target][0]
                ):
                    active[key] = (effect, owner, time)
                continue
            prior = active.get(key)
            if prior is None or prior[0] != effect:
                continue
            _, caster, start = active.pop(key)
            if known and caster is not None and start is not None and time > start:
                intervals.append((caster, target, known[1], known[2], start, time))
    return intervals


def _awakening_refreshes(packets, buff_events, owners, eligible, failed):
    starts = defaultdict(set)
    for time, added, owner, _, effect, source in buff_events:
        if (
            added
            and effect == 0x0BE91266
            and owner == source
            and owner in eligible
            and owner not in failed
        ):
            starts[owner].add(time)
    refunds = {}
    for sender, owner in owners.items():
        if not starts[owner]:
            continue
        latest = {}
        for time, batch in groupby(sorted(packets.get(sender, ())), key=lambda row: row[0]):
            updates = defaultdict(set)
            for _, payload in batch:
                reading = decode_cooldown(payload)
                if reading is None:
                    latest.clear()
                elif reading[0] in (0, 1, 2):
                    updates[reading[0]].add(reading[1:])
            seconds = []
            for slot, values in updates.items():
                prior = latest.pop(slot, None)
                if len(values) != 1:
                    continue
                remaining, nominal = next(iter(values))
                if not (0 <= remaining <= 60 and 0 <= nominal <= 60):
                    continue
                if time in starts[owner] and (remaining, nominal) == (0, 0) and prior:
                    observed, running = prior
                    saved = observed + running - time
                    if 0.14 < time - observed <= 30 and saved >= 1:
                        seconds.append(saved)
                latest[slot] = (time, remaining)
            if seconds:
                refunds[owner, time] = {"seconds": sum(seconds), "abilities": len(seconds)}
    return refunds


def _timed_augment_activations(events, acquisitions, duration):
    acquired, resets = defaultdict(set), defaultdict(set)
    for row in acquisitions:
        owner, augment, time = row["participantId"], row["augmentId"], row["firstObservedAt"]
        if augment in TIMED_AUGMENT_BUFFS.values():
            acquired[owner, augment].add(time)
        elif augment in PANDORA_IDS:
            resets[owner].add(time)
    active, observations = {}, []
    for time, batch in groupby(sorted(events), key=lambda row: row[0]):
        if time > duration:
            break
        changes = defaultdict(set)
        for _, added, target, slot, effect, source in batch:
            changes[target, slot].add((added, effect, source))
        for key, updates in changes.items():
            prior = active.pop(key, None)
            if len(updates) != 1:
                continue
            added, effect, source = next(iter(updates))
            if not added:
                if prior and effect == prior[0] and time < prior[1]:
                    prior[2]["end"] = time
                continue
            owner, _ = key
            augment = TIMED_AUGMENT_BUFFS.get(effect)
            starts = acquired.get((owner, augment), ())
            if source != owner or len(starts) != 1:
                continue
            start = next(iter(starts))
            reset = min((stamp for stamp in resets[owner] if stamp >= start), default=float("inf"))
            if not start <= time < reset:
                continue
            if augment in (HOMEGUARD, OCEAN_SOUL) and prior and prior[0] == effect:
                active[key] = prior
                continue
            observation = {"participantId": owner, "augmentId": augment, "start": time}
            observations.append(observation)
            # Escape Plan marks the cooldown. Critical Rhythm can refresh the same slot.
            if augment not in (ESCAPE_PLAN, CRITICAL_RHYTHM):
                active[key] = effect, reset, observation
    return observations


def _link_early_xerath_barrages(activations, buffs, timers, document, casts):
    if document["eliminations"].get("validation", {}).get("status") != "passed":
        return
    xerath = {p["id"] for p in document["summary"]["participants"] if p["champion"] == "Xerath"}
    channel_effects = {0x010498A2, 0x08757E13}  # XerathLocusOfPower2, XerathRShots
    changes = defaultdict(set)
    for time, added, owner, _, effect, source in buffs:
        if owner in xerath and effect in channel_effects and (not added or source == owner):
            changes[owner, time, added].add(effect)
    channels = defaultdict(list)
    for (owner, time, added), effects in sorted(changes.items()):
        if effects == channel_effects:
            channels[owner].append((time, added))
    resets = defaultdict(list)
    for row in activations:
        if row["augmentId"] == ULTIMATE_REVOLUTION and row["participantId"] in channels:
            resets[row["participantId"]].append(row)
    for owner, rows in resets.items():
        deaths = [e["time"] for e in document["eliminations"]["events"] if e["victim"] == owner]
        shots = [
            cast
            for cast in casts
            if cast["participantId"] == owner and cast.get("ability") == XERATH_RITE_OF_THE_ARCANE
        ]
        for index, row in enumerate(rows):
            reset = row["start"]
            before = max((t for t in timers.get(owner, ()) if t[0] < reset), default=None)
            if not before or reset - before[0] > 0.55 or before[2] <= 0:
                continue
            if not any(not added and 0 < reset - time <= 0.55 for time, added in channels[owner]):
                continue
            deadline = before[0] + before[1]
            if index + 1 < len(rows):
                deadline = min(deadline, rows[index + 1]["start"])
            early = next(
                (time for time, added in channels[owner] if added and reset < time < deadline), None
            )
            if early is not None and not any(reset - 1 <= time <= early for time in deaths):
                row["earlyUltimateAt"] = early
                end = next(
                    (time for time, added in channels[owner] if time > early and not added), None
                )
                if end is not None:
                    row["earlyUltimateHitIndices"] = sorted(
                        {
                            hit
                            for shot in shots
                            if early <= shot["time"] <= end + 0.05
                            for hit in shot.get("hitEventIndices", ())
                        }
                    )


def _verify_homeguard_suppressions(activations, document):
    closed = [row for row in activations if row["augmentId"] == HOMEGUARD and "end" in row]
    if not closed:
        return
    damage, eliminations = document["damage"], document["eliminations"]
    verified = (
        damage.get("validation", {}).get("status") == "passed"
        and eliminations.get("validation", {}).get("status") == "passed"
    )
    incoming, deaths = defaultdict(list), defaultdict(list)
    if verified:
        for hit in damage["events"]:
            if hit.get("relation") == "enemy" and hit["amount"] > 0:
                incoming[hit["target"]].append(hit["time"])
        for event in eliminations["events"]:
            deaths[event["victim"]].append(event["time"])
    for times in incoming.values():
        times.sort()
    for row in closed:
        owner, start, end = row["participantId"], row["start"], row["end"]
        hits = incoming[owner]
        index = bisect_right(hits, end) - 1
        if (
            index < 0
            or hits[index] < start - 0.105
            or not 5.8 <= end - hits[index] <= 6.3
            or any(start <= death <= end for death in deaths[owner])
        ):
            del row["end"]


def _measure_augment_shields(activations, combat):
    """Attribute only isolated meter rises consistent with the installed shield formula."""
    stamps = {key: [time for time, _ in rows] for key, rows in combat.items()}
    for activation in activations:
        ratio = AUGMENT_SHIELD_RATIOS.get(activation["augmentId"])
        if ratio is None:
            continue
        owner, start = activation["participantId"], activation["start"]
        shield_key, health_key = (owner, "shield"), (owner, "maxHealth")
        shield, health = combat.get(shield_key, ()), combat.get(health_key, ())
        gain = bisect_left(stamps.get(shield_key, ()), start)
        if not 0 < gain < len(shield) or shield[gain - 1][1] != 0:
            continue
        at, amount = shield[gain]
        if at - start > 0.068 or at >= activation.get("end", float("inf")) or not amount:
            continue
        health_times = stamps.get(health_key, ())
        before, after = bisect_left(health_times, start) - 1, bisect_right(health_times, at)
        if before < 0 or after == len(health) or health[after][0] - health[before][0] > 65:
            continue
        max_health = health[before][1]
        if max_health is None or any(
            value != max_health for _, value in health[before + 1 : after + 1]
        ):
            continue
        if abs(amount - max_health * ratio) <= 0.15:
            activation["shieldGranted"] = {"time": at, "amount": amount}


def _buff_events(packets, owners):
    failed_targets = set()
    events = []
    for time, opcode, sender, payload in packets:
        if sender not in owners or time < 0:
            continue
        target = owners[sender]
        try:
            added = opcode == 631
            entry = decode_buff_add(payload) if added else decode_buff_remove(payload)
        except ValueError, IndexError, KeyError, struct.error:
            failed_targets.add(target)
            continue
        owner = owners.get(entry.get("source"), 0)
        events.append((time, added, target, entry["slot"], entry["hash"], owner))
    return events, failed_targets


def _charge_closures(events, champions, champion, spell_hash):
    active = {}
    starts = set()
    closures = defaultdict(set)
    for time, added, owner, slot, effect, source in sorted(events):
        if champions[owner] != champion:
            continue
        key = owner, slot
        if added:
            active.pop(key, None)
            if effect == spell_hash and source == owner:
                active[key] = time
                starts.add((owner, time))
        elif effect == spell_hash:
            start = active.pop(key, None)
            if start is not None and 0 <= time - start <= 4:
                closures[owner, time].add(start)
    verified = {key: values.pop() for key, values in closures.items() if len(values) == 1}
    return verified, starts - {(owner, start) for (owner, _), start in verified.items()}


def _pyke_charge_releases(packets, owners, events, champions):
    closures, _ = _charge_closures(events, champions, "Pyke", PYKE_Q_CHARGE)
    frames = defaultdict(list)
    for (time, sender, payload), index in packets.items():
        owner = owners.get(sender)
        if champions.get(owner) == "Pyke":
            frames[owner, time].append((payload, index))
    charges, duplicates = {}, set()
    for (owner, time), start in closures.items():
        rows = frames[owner, time]
        if len(rows) != 3 or (charge := time - start) < 0.05:
            continue
        release = [
            index
            for payload, index in rows
            if payload.startswith(b"\x5d") and 106 <= len(payload) <= 123
        ]
        companion = [
            (len(payload), index) for payload, index in rows if payload.startswith(b"\x5f")
        ]
        if len(release) != 1 or len(companion) != 2:
            continue
        if not 113 <= companion[0][0] == companion[1][0] <= 118:
            continue
        charges[release[0]] = charge
        duplicates.update(index for _, index in companion)
        opening = frames[owner, start]
        if len(opening) == 1:
            duplicates.add(opening[0][1])
    return charges, duplicates


def _link_bone_skewer(casts, damage):
    if damage.get("validation", {}).get("status") != "passed":
        return
    hits = defaultdict(list)
    for index, hit in enumerate(damage["events"]):
        if hit.get("effectName") == "PykeQRange" and hit.get("relation") == "enemy":
            hits[hit["source"]].append((hit["time"], index))
    proposals = []
    for cast in casts:
        if cast.get("ability") != PYKE_BONE_SKEWER:
            continue
        matches = [
            index
            for time, index in hits[cast["participantId"]]
            if 7 <= round((time - cast["time"]) * REPLAY_TICKS_PER_SECOND) <= 22
        ]
        if len(matches) == 1:
            proposals.append((cast, matches[0]))
    claims = Counter(index for _, index in proposals)
    for cast, index in proposals:
        if claims[index] == 1:
            cast["hitEventIndices"] = [index]


def _ivern_triggerseed_casts(packets, owners, events, champions):
    applications = {
        (source, time)
        for time, added, _, _, effect, source in events
        if added and effect == IVERN_E_BUFF and champions.get(source) == "Ivern"
    }
    candidates = defaultdict(set)
    for (time, sender, _), index in packets.items():
        frame = owners.get(sender), time
        if frame in applications:
            candidates[frame].add(index)
    return {indices.pop() for indices in candidates.values() if len(indices) == 1}


def _link_xerath_area_casts(casts, releases, damage, excluded_hits, duration):
    if damage.get("validation", {}).get("status") != "passed":
        return
    candidates = [
        cast
        for cast in casts
        if (ability := cast.get("ability")) in XERATH_AREA_IMPACTS
        and (ability != XERATH_ARCANOPULSE or releases.get(cast["id"], (None, False))[1])
    ]
    if not candidates:
        return
    owners = {cast["participantId"] for cast in candidates}
    by_owner = defaultdict(list)
    for index, hit in enumerate(damage["events"]):
        if (
            hit["source"] in owners
            and index not in excluded_hits
            and hit.get("relation") == "enemy"
            and hit["amount"] > 0
        ):
            by_owner[hit["source"]].append((hit["time"], index, hit.get("effectName")))
    for events in by_owner.values():
        events.sort(key=lambda row: row[0])
    proposals = []
    claimed = Counter()
    for cast in candidates:
        time = cast["time"]
        events = by_owner[cast["participantId"]]
        name, earliest, latest = XERATH_AREA_IMPACTS[cast["ability"]]
        start = bisect_left(events, time + earliest, key=lambda row: row[0])
        stop = bisect_right(events, time + latest, key=lambda row: row[0])
        nearby = events[start:stop]
        impacts = [index for _, index, effect in nearby if effect == name]
        margin = 0 if cast["ability"] == XERATH_ARCANOPULSE else 1 / REPLAY_TICKS_PER_SECOND
        guard_start = bisect_left(events, time + earliest - margin, key=lambda row: row[0])
        guard_stop = bisect_right(events, time + latest + margin, key=lambda row: row[0])
        ambiguous = any(
            not effect or effect == name for _, _, effect in events[guard_start:guard_stop]
        )
        claimed.update(impacts)
        proposals.append((cast, impacts, ambiguous or time + latest + margin > duration))
    for cast, impacts, ambiguous in proposals:
        if impacts and all(claimed[index] == 1 for index in impacts):
            cast["hitEventIndices"] = impacts
        elif not impacts and not ambiguous:
            cast["outcome"] = "missed"


def _link_xerath_w_slows(casts, slow_intervals, control, hits):
    impacts = defaultdict(set)
    by_id = {}
    for cast in casts:
        if cast.get("ability") != XERATH_EYE_OF_DESTRUCTION:
            continue
        by_id[cast["id"]] = cast
        for index in cast.get("hitEventIndices", ()):
            hit = hits[index]
            impacts[cast["participantId"], hit["target"]].add((hit["time"], cast["id"]))
    matches = defaultdict(list)
    for interval in slow_intervals:
        caster, target, _, _, applied, _ = interval
        candidates = [
            (time, cast_id)
            for time, cast_id in impacts[caster, target]
            if abs(time - applied) <= 0.034
        ]
        if len(candidates) == 1:
            time, cast_id = candidates[0]
            matches[cast_id, target, time].append(interval)
    for (cast_id, _, _), intervals in matches.items():
        if len(intervals) == 1:
            by_id[cast_id].setdefault("controlEventIndices", []).append(len(control))
            control.append(intervals[0])


def _varus_charge_ends(events, champions):
    active = {}
    ends = defaultdict(set)
    for time, added, owner, slot, effect, _ in sorted(events):
        if champions[owner] != "Varus":
            continue
        key = owner, slot
        if added and effect == VARUS_CHARGE_BUFF:
            active[key] = time
        elif (start := active.pop(key, None)) is not None and not added and 0 < time - start <= 5:
            ends[owner, round(time, 3)].add((slot, time - start))
    return {key: next(iter(matches))[1] for key, matches in ends.items() if len(matches) == 1}


def _confirmed_zap_hits(damage, reveals):
    if not reveals or damage.get("validation", {}).get("status") != "passed":
        return []
    matched = defaultdict(dict)
    for index, event in enumerate(damage["events"]):
        owner, target, time = event["source"], event["target"], round(event["time"], 3)
        if (
            event.get("effectName") == "JinxWMissile"
            and event.get("relation") == "enemy"
            and event["amount"] > 0
            and (owner, target, time) in reveals
        ):
            matched[owner, time].setdefault(target, index)
    return [
        {"eventIndex": next(iter(targets.values())), "ability": "Zap!"}
        for targets in matched.values()
        if len(targets) == 1
    ]


def _link_zap_casts(
    casts,
    pairs,
    confirmed_hits,
    document,
    reveals=(),
    footer_cast_counts=None,
    projectile_flights=None,
    non_champion_damage=(),
):
    """Link counted casts to unique enemy target reveals and recorded damage."""
    stats = {
        player["id"]: (player.get("values") or {}).get("spell2Casts")
        for player in (document["summary"].get("details") or {}).get("players", ())
    }
    by_id = {cast["id"]: cast for cast in casts}
    damage = document["damage"]["events"]
    hits = defaultdict(list)
    for hit in confirmed_hits:
        index = hit["eventIndex"]
        hits[damage[index]["source"]].append(index)
    teams = {player["id"]: player["team"] for player in document["summary"].get("participants", ())}
    targets = defaultdict(set)
    verified_damage = document["damage"].get("validation", {}).get("status") == "passed"
    if verified_damage:
        for owner, target, time in reveals:
            if owner in teams and target in teams and teams[owner] != teams[target]:
                targets[owner].add((target, time))
    attack_ticks, non_champion_zaps = defaultdict(set), defaultdict(set)
    if verified_damage:
        for hit in non_champion_damage:
            if hit.get("effectName") == "JinxWMissile" and hit["amount"] > 0:
                non_champion_zaps[hit["source"]].add((hit["time"], hit["target"]))
    expiries, collisions = projectile_flights or ({}, {})
    if expiries and verified_damage:
        for hit in chain(damage, non_champion_damage):
            if hit.get("instanceKind") == "attack" and hit["amount"] > 0:
                attack_ticks[hit["source"]].add(round(hit["time"] * REPLAY_TICKS_PER_SECOND))
    else:
        expiries = {}
    redundant = set()
    for owner, records in pairs.items():
        expected = stats.get(owner)
        if expected is None and footer_cast_counts is not None:
            expected = footer_cast_counts.get(owner)
        if not records or (expected is not None and len(records) != expected):
            continue
        if any(first not in by_id or second not in by_id for first, second in records):
            continue
        attempts = [by_id[first] for first, _ in records]
        links = defaultdict(list)
        for index in hits[owner]:
            time = damage[index]["time"]
            candidates = [cast for cast in attempts if 0.32 <= time - cast["time"] <= 1.05]
            if len(candidates) == 1:
                links[candidates[0]["id"]].append(index)
        if len(links) != len(hits[owner]) or any(len(indices) != 1 for indices in links.values()):
            continue
        revealed = defaultdict(list)
        for target, time in targets[owner]:
            candidates = [cast for cast in attempts if 0.32 <= time - cast["time"] <= 1.05]
            if len(candidates) == 1:
                revealed[candidates[0]["id"]].append((target, time))
        non_champion_links = defaultdict(list)
        for time, target in non_champion_zaps[owner]:
            candidates = [cast for cast in attempts if 0.32 <= time - cast["time"] <= 1.05]
            if len(candidates) == 1:
                non_champion_links[candidates[0]["id"]].append((target, time))
        travel = PROJECTILE_TRAVEL["Zap!"]
        named_impacts = defaultdict(list)
        for index, hit in enumerate(damage):
            if (
                hit["source"] == owner
                and hit.get("effectName") == "JinxWMissile"
                and hit.get("relation") == "enemy"
                and hit["amount"] > 0
            ):
                named_impacts[hit["target"], round(hit["time"] * REPLAY_TICKS_PER_SECOND)].append(
                    index
                )
        for cast in attempts:
            cast.update(ability="Zap!", skillshot=True)
            impact = None
            if indices := links.get(cast["id"]):
                cast["hitEventIndices"] = indices
                impact = damage[indices[0]]["time"]
            elif len(matches := revealed.get(cast["id"], ())) == 1:
                target, time = matches[0]
                cast["targetReveal"] = {"targetId": target, "time": time}
                impact = time
            elif cast["id"] not in revealed and len(non_champion_links[cast["id"]]) == 1:
                cast["outcome"] = "non-champion"
                _, impact = non_champion_links[cast["id"]][0]
            elif cast["id"] not in revealed and (flight := expiries.get(cast["id"])):
                launch, end = flight
                if attack_ticks[owner].isdisjoint(range(end - 4, end + 5)):
                    cast.update(
                        outcome="missed",
                        projectileFlightSeconds=(end - launch) / REPLAY_TICKS_PER_SECOND,
                        projectileTravelUnits=travel.range_units,
                    )
            collision = collisions.get(cast["id"])
            if not collision:
                continue
            launch, end, target = collision
            if (
                impact is None
                and verified_damage
                and not cast.get("outcome")
                and cast["id"] not in revealed
                and not non_champion_links[cast["id"]]
                and target in teams
                and owner in teams
                and teams[owner] != teams[target]
            ):
                indices = named_impacts[target, end]
                impact = end / REPLAY_TICKS_PER_SECOND
                if len(indices) == 1:
                    cast["hitEventIndices"] = indices
                    impact = damage[indices[0]]["time"]
                cast["projectileCollision"] = {"targetId": target, "time": impact}
            if impact is not None and abs(round(impact * REPLAY_TICKS_PER_SECOND) - end) <= 1:
                seconds = (end - launch) / REPLAY_TICKS_PER_SECOND
                cast["projectileFlightSeconds"] = seconds
                if (distance := travel.estimate(seconds)) is not None:
                    cast["projectileTravelUnits"] = distance
        redundant.update(second for _, second in records)
    if redundant:
        casts[:] = [cast for cast in casts if cast["id"] not in redundant]


def _link_mark_hits(casts, impacts, damage, mark_availability):
    if not impacts or damage.get("validation", {}).get("status") != "passed":
        return
    launches = defaultdict(set)
    for entity, launch, impact, target in impacts:
        launches[round(impact, 3), target].add((entity, launch))
    casts_at = defaultdict(list)
    for cast in casts:
        if cast["participantId"] in mark_availability:
            casts_at[cast["participantId"], round(cast["time"], 3)].append(cast)
    proposals = defaultdict(dict)
    for index, hit in enumerate(damage["events"]):
        owner = hit["source"]
        if (
            owner not in mark_availability
            or hit.get("effectHash") != MARK_DAMAGE_HASH
            or hit.get("relation") != "enemy"
            or hit["amount"] <= 0
        ):
            continue
        candidates = launches.get((round(hit["time"], 3), hit["target"]), ())
        if len(candidates) != 1:
            continue
        shot = next(iter(candidates))
        matching_casts = casts_at.get((owner, round(shot[1], 3)), ())
        if any(start <= shot[1] <= hit["time"] < end for start, end in mark_availability[owner]):
            if len(matching_casts) == 1 and not matching_casts[0].get("ability"):
                cast = matching_casts[0]
                _, indices = proposals[shot].setdefault(cast["id"], (cast, []))
                indices.append(index)
    claims = Counter(cast_id for matches in proposals.values() for cast_id in matches)
    for (_, launch), matches in proposals.items():
        if len(matches) != 1:
            continue
        cast_id, (cast, indices) = next(iter(matches.items()))
        if claims[cast_id] == 1:
            flight = min(damage["events"][index]["time"] for index in indices) - launch
            cast.update(
                ability="Mark",
                skillshot=True,
                hitEventIndices=indices,
                projectileFlightSeconds=flight,
            )
            if (distance := MARK_TRAVEL.estimate(flight)) is not None:
                cast["projectileTravelUnits"] = distance


def _link_mark_releases(casts, evidence, damage, availability, duration, non_champion_damage=()):
    releases, expiries, terminals = evidence
    if not releases or damage.get("validation", {}).get("status") != "passed":
        return
    owners_by_tick = defaultdict(set)
    for owner, tick in releases:
        owners_by_tick[tick].add(owner)
    casts_by_frame = defaultdict(list)
    for cast in casts:
        tick = round(cast["time"] * REPLAY_TICKS_PER_SECOND)
        if cast["participantId"] in owners_by_tick.get(tick, ()):
            casts_by_frame[cast["participantId"], tick].append(cast)
    mark_hits = defaultdict(list)
    other_hits = defaultdict(list)
    for hit in non_champion_damage:
        if hit.get("effectHash") == MARK_DAMAGE_HASH and hit.get("relation") == "enemy":
            other_hits[hit["source"]].append(hit["time"])
    for hit in damage["events"]:
        if hit.get("effectHash") == MARK_DAMAGE_HASH:
            mark_hits[hit["source"]].append(hit["time"])
    for (owner, tick), candidates in casts_by_frame.items():
        if len(candidates) != 1 or candidates[0].get("ability"):
            continue
        cast = candidates[0]
        time = cast["time"]
        access = [end for start, end in availability.get(owner, ()) if start <= time < end]
        if not access:
            continue
        cast.update(ability="Mark", skillshot=True)
        if len(owners_by_tick[tick]) != 1:
            continue
        candidates = terminals.get(tick, ())
        if len(candidates) == 1:
            end, packet, named = candidates[0]
            if (
                not named
                and packet == PROJECTILE_DESTROY_PACKET
                and time < end < min(duration, max(access))
                and other_hits[owner].count(end) == 1
                and not any(time <= hit <= end for hit in mark_hits[owner])
            ):
                cast.update(outcome="non-champion", projectileFlightSeconds=end - time)
                if (distance := MARK_TRAVEL.estimate(end - time)) is not None:
                    cast["projectileTravelUnits"] = distance
                continue
        ends = expiries.get(tick, ())
        if len(ends) != 1:
            continue
        end = ends[0]
        if end >= min(duration, max(access)) or any(
            time <= hit <= end + 2 / REPLAY_TICKS_PER_SECOND
            for hit in chain(mark_hits[owner], other_hits[owner])
        ):
            continue
        cast.update(
            outcome="missed",
            projectileFlightSeconds=end - time,
            projectileTravelUnits=MARK_TRAVEL.range_units,
        )


def _varus_terminal_impacts(casts, impacts, terminals, damage):
    releases = defaultdict(list)
    for cast in casts:
        if cast.get("ability") == VARUS_PIERCING_ARROW:
            releases[round(cast["time"], 3)].append(cast["participantId"])
    completions = defaultdict(set)
    for entity, launch, end in terminals:
        completions[round(end, 3)].add((entity, launch))
    collision_frames = {(round(time, 3), target) for _, _, time, target in impacts}
    extra = set()
    for hit in damage["events"]:
        time, target = hit["time"], hit["target"]
        frame = round(time, 3)
        if (
            hit.get("effectName") != "VarusQMissile"
            or hit.get("relation") != "enemy"
            or hit["amount"] <= 0
            or (frame, target) in collision_frames
            or len(completions.get(frame, ())) != 1
        ):
            continue
        entity, launch = next(iter(completions[frame]))
        if releases.get(round(launch, 3)) == [hit["source"]]:
            extra.add((entity, launch, time, target))
    return extra


def _link_projectiles(casts, impacts, damage, spell):
    if not impacts or damage.get("validation", {}).get("status") != "passed":
        return
    launches = defaultdict(dict)
    for projectile, launch, time, target in sorted(impacts):
        if spell.contains_impact(launch, time):
            launches[round(time, 3), target].setdefault((projectile, launch), time - launch)
    by_owner = defaultdict(list)
    for cast in casts:
        if cast.get("ability") == spell.name:
            by_owner[cast["participantId"]].append(cast)
    starts = {owner: [cast["time"] for cast in group] for owner, group in by_owner.items()}
    proposals = defaultdict(lambda: defaultdict(list))
    for index, hit in enumerate(damage["events"]):
        owner = hit["source"]
        if (
            owner not in starts
            or hit.get("effectName") != spell.effect
            or hit.get("relation") != "enemy"
        ):
            continue
        impact = hit["time"]
        candidates = launches.get((round(impact, 3), hit["target"]), ())
        if len(candidates) != 1:
            continue
        projectile, launch = next(iter(candidates))
        window = launch - spell.windup
        start = bisect_left(starts[owner], window - HIT_TOLERANCE)
        end = bisect_right(starts[owner], window + HIT_TOLERANCE)
        if end - start == 1:
            proposals[owner, start][projectile, launch].append(
                (index, candidates[projectile, launch])
            )
    claims = Counter(projectile for candidates in proposals.values() for projectile in candidates)
    for (owner, index), candidates in proposals.items():
        if len(candidates) > spell.projectiles_per_cast or any(
            claims[projectile] != 1 for projectile in candidates
        ):
            continue
        links = [link for projectile_links in candidates.values() for link in projectile_links]
        hit_indices = sorted({hit for hit, _ in links})
        first_flight = min(flight for _, flight in links)
        cast = by_owner[owner][index]
        cast.update(
            hitEventIndices=hit_indices,
            projectileFlightSeconds=first_flight,
        )
        if (
            spell.travel is not None
            and (distance := spell.travel.estimate(first_flight)) is not None
        ):
            cast["projectileTravelUnits"] = distance


def _match_projectile_casts(casts, projectiles, spell):
    launches = [time for _, time in projectiles]
    proposals = defaultdict(list)
    for cast in casts:
        if cast.get("ability") != spell.name:
            continue
        windup = cast["time"] + spell.windup
        start = bisect_left(launches, windup - HIT_TOLERANCE)
        end = bisect_right(launches, windup + HIT_TOLERANCE)
        if end - start == spell.projectiles_per_cast:
            proposals[tuple(projectiles[start:end])].append(cast)
    claims = Counter(projectile for shot in proposals for projectile in shot)
    return [
        (candidates[0], shot)
        for shot, candidates in proposals.items()
        if len(candidates) == 1 and all(claims[projectile] == 1 for projectile in shot)
    ]


def _link_projectile_expiries(casts, projectiles, expiries, damage, duration, spell):
    if not expiries or damage.get("validation", {}).get("status") != "passed":
        return
    expired = {(sender, time): end for sender, time, end in expiries if end <= duration}
    damage_by_owner = defaultdict(list)
    for event in damage["events"]:
        effect = event.get("effectName")
        if effect in (spell.effect, *spell.other_damage_effects) or (
            spell.name == XERATH_SHOCKING_ORB
            and not effect
            and event.get("relation") == "enemy"
            and event["amount"] > 0
        ):
            damage_by_owner[event["source"]].append(event["time"])
    for cast, shot in _match_projectile_casts(casts, projectiles, spell):
        if any(projectile not in expired for projectile in shot):
            continue
        end = max(expired[projectile] for projectile in shot)
        launch = min(projectile[1] for projectile in shot)
        if (
            cast.get("hitEventIndices")
            or cast.get("projectileCollision")
            or any(
                launch <= event <= end + HIT_TOLERANCE
                for event in damage_by_owner[cast["participantId"]]
            )
        ):
            continue
        cast.update(outcome="missed", projectileFlightSeconds=end - launch)
        if spell.travel is not None:
            cast["projectileTravelUnits"] = spell.travel.range_units


def _link_projectile_collisions(casts, shots, impacts, spell, teams, damage):
    if not impacts or damage.get("validation", {}).get("status") != "passed":
        return
    by_projectile = defaultdict(list)
    for entity, launch, impact, target in impacts:
        if spell.contains_impact(launch, impact):
            by_projectile[entity, launch].append((target, impact, launch))
    damage_targets = defaultdict(set)
    for hit in damage["events"]:
        if (
            hit.get("effectName") in (spell.effect, *spell.other_damage_effects)
            and hit["amount"] > 0
        ):
            damage_targets[hit["source"], round(hit["time"], 3)].add(hit["target"])
    for cast, projectiles in _match_projectile_casts(casts, shots, spell):
        if cast.get("hitEventIndices"):
            continue
        owner = cast["participantId"]
        enemy = {
            (target, impact, launch)
            for projectile in projectiles
            for target, impact, launch in by_projectile[projectile]
            if teams[target] != teams[owner]
        }
        if len(enemy) != 1:
            continue
        target, impact, launch = enemy.pop()
        recorded_targets = damage_targets.get((owner, round(impact, 3)))
        if recorded_targets and target not in recorded_targets:
            continue
        flight = impact - launch
        cast.update(
            projectileCollision={"targetId": target, "time": impact},
            projectileFlightSeconds=flight,
        )
        if spell.travel is not None and (distance := spell.travel.estimate(flight)) is not None:
            cast["projectileTravelUnits"] = distance


def _link_projectile_control(casts, projectiles, control, spell):
    observations = [
        (index, participant, start)
        for index, (participant, _, ability, _, start, _) in enumerate(control)
        if ability == spell.name
    ]
    if not observations:
        return
    possible = defaultdict(list)
    for cast, shot in _match_projectile_casts(casts, projectiles, spell):
        start = min(launch for _, launch in shot)
        max_launch = max(launch for _, launch in shot)
        end = max_launch + max(spell.full_range_ticks) / 30
        for index, owner, applied in observations:
            if owner == cast["participantId"] and start <= applied <= end + HIT_TOLERANCE:
                possible[index].append((cast, start if start == max_launch else None))
    for index, candidates in possible.items():
        if len(candidates) == 1:
            cast, launch = candidates[0]
            if cast.get("outcome") == "missed":
                cast.pop("projectileFlightSeconds", None)
                cast.pop("projectileTravelUnits", None)
            cast.pop("outcome", None)
            cast.setdefault("controlEventIndices", []).append(index)
            if launch is not None and not cast.get("hitEventIndices"):
                flight = control[index][4] - launch
                flight = min(flight, cast.get("projectileFlightSeconds", flight))
                cast["projectileFlightSeconds"] = flight
                if (
                    spell.travel is not None
                    and (distance := spell.travel.estimate(flight)) is not None
                ):
                    cast["projectileTravelUnits"] = distance


def _link_hits(casts, participants, damage):
    if damage.get("validation", {}).get("status") != "passed":
        return
    by_actor = defaultdict(list)
    for cast in casts:
        by_actor[cast["participantId"]].append(cast)
    times = {owner: [cast["time"] for cast in rows] for owner, rows in by_actor.items()}
    champions = {pid: champion for pid, _, champion, _ in participants}
    expected = defaultdict(list)
    for index, hit in enumerate(damage["events"]):
        owner = hit["source"]
        timing = HIT_TIMING.get((champions.get(owner), hit.get("effectName")))
        if timing and owner in times and hit.get("relation") == "enemy":
            expected[owner, hit["time"], timing].append(index)
    proposals = defaultdict(list)
    for (owner, impact, (ability, delay)), indices in expected.items():
        center = impact - delay
        tolerance = 0.034 if ability == SETT_HAYMAKER else HIT_TOLERANCE
        start = bisect_left(times[owner], center - tolerance)
        stop = bisect_right(times[owner], center + tolerance)
        candidates = [
            index
            for index in range(start, stop)
            if (
                by_actor[owner][index].get("ability") == ability
                or (
                    ability != SETT_HAYMAKER
                    and ability != KARTHUS_REQUIEM
                    and ability not in ECHO_AREA_ABILITIES
                    and "ability" not in by_actor[owner][index]
                )
            )
        ]
        if len(candidates) == 1:
            proposals[owner, candidates[0]].append((ability, indices))
    for (owner, index), links in proposals.items():
        if len(links) == 1:
            ability, indices = links[0]
            cast = by_actor[owner][index]
            cast.update(ability=ability, hitEventIndices=indices)
            if ability in (PYKE_ULTIMATE, SETT_HAYMAKER):
                cast["skillshot"] = True


def replay_casts(document, root, *, heavy_hitter_attacks=None):
    source = document["source"]
    relative = source.get("archivePath")
    digest = source.get("archiveSha256")
    if (
        source.get("build") != BUILD
        or not isinstance(relative, str)
        or not relative
        or not isinstance(digest, str)
        or not digest
        or source.get("replaySha256", digest) != digest
    ):
        return None
    archive_root = (root / "replays").resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(archive_root):
        return None
    roster = tuple(
        (p["id"], p["team"], p["champion"], p["summonerName"])
        for p in document["summary"]["participants"]
    )
    provenance = document.get("analysis", {}).get("augmentTrackers", {}).get("provenance", {})
    acquisitions = (
        *provenance.get("augmentAcquisitions", ()),
        *(
            row
            for row in provenance.get("soulGrants", ())
            if row["augmentId"] in (CLOUD_SOUL, HEXTECH_SOUL, OCEAN_SOUL)
        ),
    )
    snowball_ownership = defaultdict(list)
    for row in acquisitions:
        if row["augmentId"] == BIGGEST_SNOWBALL_EVER or row["augmentId"] in PANDORA_IDS:
            snowball_ownership[row["participantId"]].append(
                (row["firstObservedAt"], row["augmentId"])
            )
    try:
        stat = path.stat()
        collect_cooldowns = any(
            row["augmentId"] in (ARCANE_AXIOM, ULTIMATE_REVOLUTION) for row in acquisitions
        ) or any(
            ARCANE_AXIOM in (row.get("augments") or ())
            for row in document["summary"].get("details", {}).get("players", [])
        )
        mark_availability = mark_windows(document)
        periodic_item_inventory = {
            item: history
            for item, *_ in PERIODIC_ITEM_EFFECTS.values()
            if (history := item_inventory_changes(document, item))
        }
        shadowflame_inventory = (
            item_inventory_changes(document, SHADOWFLAME)
            if periodic_item_inventory
            or any(row["augmentId"] == BEES for row in acquisitions)
            or any(
                champion == "Velkoz" or champion in SHADOWFLAME_PERIODIC_SPELLS
                for _, _, champion, _ in roster
            )
            else {}
        )
        echo_ludens_items = ()
        if any(champion == "TwistedFate" for _, _, champion, _ in roster) and any(
            row["augmentId"] == 2062 for row in acquisitions
        ):
            echo_ludens_items = tuple(
                (item, owner, tuple(windows))
                for item in (6655, SHADOWFLAME, 3143)
                for owner, windows in item_inventory_changes(document, item).items()
            )
        energized_inventory = {
            item: history
            for item in ENERGIZED_ITEMS
            if (history := item_inventory_changes(document, item))
        }
        eclipse_inventory = item_inventory_changes(document, ECLIPSE)
        rageblade_inventory = item_inventory_changes(document, RAGEBLADE)
        serylda_inventory = item_inventory_changes(document, SERYLDA_GRUDGE)
        peak_stat_inventory = {
            item: history
            for item in ITEM_PEAK_STATS
            if (history := item_inventory_changes(document, item))
        }
        rageblade_rivals = {
            item: item_inventory_changes(document, item)
            for item in RAGEBLADE_WRATH_RIVALS
            if rageblade_inventory
        }
        sunfire_inventory = item_inventory_changes(document, SUNFIRE_AEGIS)
        unending_inventory = item_inventory_changes(document, UNENDING_DESPAIR)
        vow_inventory = item_inventory_changes(document, KNIGHTS_VOW)
        stormsurge_inventory = item_inventory_changes(document, STORMSURGE)
        attacks = heavy_hitter_attacks or {}
        boom_windows = boom_bass_windows(document)
        big_brain_owners = (
            {entry["participantId"] for entry in acquisitions if entry["augmentId"] == BIG_BRAIN}
            if document["summary"].get("mapId") == 12
            else set()
        )
        combat_players = set(attacks) | {target for hits in attacks.values() for _, target in hits}
        recursion_champions = {
            owner for owner, _, champion, _ in roster if champion in RECURSION_PROFILES
        }
        recursion_players = {
            row["participantId"] for row in acquisitions if row["augmentId"] == RECURSION
        } & recursion_champions
        combat_players.update(recursion_players)
        muramana_owners = {
            row["id"]
            for row in (document["summary"].get("details") or {}).get("players", ())
            if 3042 in (row.get("items") or ())
        }
        combat_players.update(muramana_owners)
        for owners in peak_stat_inventory.values():
            combat_players.update(owners)
        combat_players.update(
            entry["participantId"]
            for entry in acquisitions
            if entry["augmentId"] in AUGMENT_SHIELD_RATIOS
        )
        combat_players.update(boom_windows)
        combat_players.update(big_brain_owners)
        goliath_owners = {
            row["participantId"] for row in acquisitions if row["augmentId"] == GOLIATH
        }
        combat_players.update(goliath_owners)
        combat_players.update(
            row["participantId"] for row in acquisitions if row["augmentId"] == WEAPON_OF_DESTINY
        )
        if goliath_owners:
            combat_players.update(
                hit["target"]
                for hit in document["damage"]["events"]
                if hit["source"] in goliath_owners
                and hit.get("instanceKind") == "attack"
                and hit.get("relation") == "enemy"
            )
        hit_healing_owners = {
            entry["participantId"]
            for entry in acquisitions
            if entry["augmentId"] in CHAMPION_HIT_HEALING_AUGMENTS
        }
        combat_players.update(hit_healing_owners)
        mad_scientist_owners = {
            row["participantId"] for row in acquisitions if row["augmentId"] == MAD_SCIENTIST
        }
        combat_players.update(mad_scientist_owners)
        steadfaster_owners = {
            row["participantId"] for row in acquisitions if row["augmentId"] == STEADFASTER_PRESENCE
        }
        combat_players.update(steadfaster_owners)
        blue_barrier_owners = (
            {row["participantId"] for row in acquisitions if row["augmentId"] == BLUE_BARRIER}
            & {pid for pid, _, champion, _ in roster if champion == "Xerath"}
            if document["summary"].get("mapId") == 12
            else set()
        )
        combat_players.update(blue_barrier_owners)
        ap_scaling_owners = (
            {
                row["participantId"]
                for row in acquisitions
                if row["augmentId"] in AP_SCALING_COEFFICIENTS
            }
            if document["summary"].get("mapId") == 12
            else set()
        )
        combat_players.update(ap_scaling_owners)
        combat_players.update(pid for pid, _, champion, _ in roster if champion == "Thresh")
        combat_players.update(eclipse_inventory)
        if (
            energized_inventory
            or rageblade_inventory
            or sunfire_inventory
            or unending_inventory
            or vow_inventory
            or shadowflame_inventory
            or echo_ludens_items
        ):
            combat_players.update(pid for pid, _, _, _ in roster)
        combat_players.update(
            pid for pid, _, champion, _ in roster if champion in RANGED_WINDUP_PROFILES
        )
        heartsteel_inventory = item_inventory_changes(document, HEARTSTEEL)
        if heartsteel_inventory:
            combat_players.update(pid for pid, _, _, _ in roster)
        titanic_inventory = item_inventory_changes(document, TITANIC_HYDRA)
        blade_inventory = item_inventory_changes(document, BLADE_OF_THE_RUINED_KING)
        spellblade_inventory = {
            item: history
            for item in SPELLBLADE_ITEMS
            if (history := item_inventory_changes(document, item))
        }
        if spellblade_inventory:
            combat_players.update(pid for pid, _, _, _ in roster)
        if blade_inventory:
            combat_players.update(blade_inventory)
            combat_players.update(
                hit["target"]
                for hit in document["damage"]["events"]
                if hit["source"] in blade_inventory and hit.get("effectHash") == 1782721020
            )
        if titanic_inventory:
            combat_players.update(pid for pid, _, _, _ in roster)
        frozen_heart_inventory = item_inventory_changes(document, FROZEN_HEART)
        bloodthirster_inventory = item_inventory_changes(document, BLOODTHIRSTER)
        combat_players.update(bloodthirster_inventory)
        collector_lifesteal_owners = (
            bloodthirster_inventory.keys() & item_inventory_changes(document, THE_COLLECTOR).keys()
            if bloodthirster_inventory
            else set()
        )
        if collector_lifesteal_owners:
            combat_players.update(
                hit["target"]
                for hit in document["damage"]["events"]
                if hit["source"] in collector_lifesteal_owners
                and hit.get("effectHash") == 1782721020
            )
        en_passant_players = tuple(
            sorted({row["participantId"] for row in acquisitions if row["augmentId"] == EN_PASSANT})
        )
        collect_en_passant = bool(en_passant_players)
        if collect_en_passant:
            combat_players.update(pid for pid, _, _, _ in roster)
        if frozen_heart_inventory:
            combat_players.update(
                pid for pid, _, champion, _ in roster if champion in WINDUP_PROFILES
            )
        elixir_owners = tuple(
            sorted(
                {
                    hit["source"]
                    for hit in document["damage"]["events"]
                    if hit.get("effectHash") in (SORCERY_ELIXIR_EFFECT, WRATH_ELIXIR_EFFECT)
                }
            )
        )
        witchful_annie = {
            row["participantId"] for row in acquisitions if row["augmentId"] == WITCHFUL_THINKING
        } & {owner for owner, _, champion, _ in roster if champion == "Annie"}
        for hit in document["damage"]["events"]:
            if hit.get("effectHash") == WRATH_ELIXIR_EFFECT:
                combat_players.update((hit["source"], hit["target"]))
            if hit["source"] in witchful_annie and hit.get("effectName") in WITCHFUL_ANNIE_SPELLS:
                combat_players.update((hit["source"], hit["target"]))
        final_items = {
            row["id"]: row.get("items") or []
            for row in (document["summary"].get("details") or {}).get("players", ())
        }
        records = _cast_rows(
            path,
            (stat.st_size, stat.st_mtime_ns),
            digest,
            roster,
            collect_cooldowns=collect_cooldowns,
            recursion_players=tuple(sorted(recursion_players)),
            mystic_punch_players=tuple(
                sorted(
                    {
                        row["participantId"]
                        for row in acquisitions
                        if row["augmentId"] == MYSTIC_PUNCH
                    }
                )
            ),
            item_loadouts=tuple(
                (player, tuple(items)) for player, items in sorted(final_items.items())
            ),
            awakening_players=tuple(
                sorted({row["participantId"] for row in acquisitions if row["augmentId"] == 1349})
            ),
            combat_players=tuple(sorted(combat_players)),
            collect_current_health=bool(
                blade_inventory
                or collect_en_passant
                or unending_inventory
                or vow_inventory
                or hit_healing_owners
                or mad_scientist_owners
                or steadfaster_owners
                or shadowflame_inventory
                or echo_ludens_items
                or bloodthirster_inventory
            ),
            bloodthirster_players=tuple(sorted(bloodthirster_inventory)),
            echo_ludens_items=echo_ludens_items,
            collect_heartsteel=bool(heartsteel_inventory),
            collect_boom_bass=bool(boom_windows),
            collect_frozen_heart=bool(frozen_heart_inventory),
            collect_big_brain=bool(big_brain_owners),
            collect_mark=bool(mark_availability),
            elixir_owners=elixir_owners,
            collect_snowball=any(row["augmentId"] == BIGGEST_SNOWBALL_EVER for row in acquisitions),
            collect_knights_vow=bool(vow_inventory)
            or any(
                event.get("effectHash") == KNIGHTS_VOW_DAMAGE
                for event in document["damage"]["events"]
            ),
            collect_timed_augments=bool(blue_barrier_owners)
            or collect_en_passant
            or any(
                row["augmentId"] in (BEES, HEXTECH_SOUL)
                or row["augmentId"] in TIMED_AUGMENT_BUFFS.values()
                for row in acquisitions
            ),
            collect_periodic_items=bool(
                eclipse_inventory
                or rageblade_inventory
                or energized_inventory
                or periodic_item_inventory
                or serylda_inventory
                or sunfire_inventory
                or spellblade_inventory
            ),
            collect_stormsurge=bool(stormsurge_inventory)
            and any(row["augmentId"] == STORMSURGE_UPGRADE for row in acquisitions),
            en_passant_players=en_passant_players,
        )
    except OSError, ValueError, RuntimeError, KeyError, struct.error, IndexError:
        return None
    if records is None:
        return None
    (
        rows,
        impacts,
        projectiles,
        expiries,
        observations,
        mark_impacts,
        mark_release_evidence,
        echoes,
        non_champion_damage,
        item_trackers,
    ) = records
    (
        control,
        cooldowns,
        combat,
        heartsteel,
        heartsteel_health,
        boom_bass,
        frozen_heart,
        auto_attacks,
        varus_charge_ends,
        varus_terminals,
        zap_reveals,
        knights_vow_snapshots,
        elixir_buffs,
        big_brain_markers,
        timed_augment_buffs,
        periodic_item_buffs,
        release_candidates,
        squall_marks,
        revolution_windows,
        revolution_timers,
        karthus_passive_windows,
        pyke_recast_events,
        zap_pairs,
        zap_cast_counts,
        zap_flights,
        awakening_refunds,
        mystic_cooldowns,
        xerath_casts,
        nidalee_flights,
        thresh_flights,
        mundo_flights,
        thresh_q_timers,
        cassiopeia_upgrades,
        pyke_casts,
        paired_en_passant,
        vital_markers,
        native_damage_types,
        native_wooglet,
        recursion_timers,
        recursion_choices,
        recursion_charge_frames,
    ) = observations
    duration = document["summary"]["durationSeconds"]
    muramana_awe = []
    for owner, _, champion, _ in roster:
        if owner not in muramana_owners or CHAMPIONS.get(champion, {}).get("partype") != "Mana":
            continue
        for observed_at, mana in combat.get((owner, "maxMana"), ()):
            if observed_at > duration or mana is None or mana < 1000:
                continue
            muramana_awe.append(
                {
                    "participantId": owner,
                    "time": observed_at,
                    "maxMana": mana,
                    "bonusAD": 0.02 * mana,
                }
            )
    control_damage_effects = {
        PROJECTILE_ABILITIES["Xerath"].effect: XERATH_SHOCKING_ORB,
        "ThreshQMissile": THRESH_DEATH_SENTENCE,
        "DrMundoQ": MUNDO_INFECTED_BONESAW,
    }
    corroborated_abilities = {interval[2] for interval in control}.intersection(
        control_damage_effects.values()
    )
    impact_frames = defaultdict(set)
    if (
        corroborated_abilities
        and document["damage"].get("validation", {}).get("status") == "passed"
    ):
        for hit in document["damage"]["events"]:
            ability = control_damage_effects.get(hit.get("effectName"))
            if (
                ability in corroborated_abilities
                and hit.get("relation") == "enemy"
                and hit["amount"] > 0
            ):
                impact_frames[ability, hit["source"], hit["target"]].add(hit["time"])
    corroborated_control = defaultdict(list)
    xerath_slows = []
    verified_control = []
    for interval in control:
        caster, target, ability, _, start, end = interval
        if end > duration:
            continue
        if ability == XERATH_EYE_OF_DESTRUCTION:
            xerath_slows.append(interval)
            continue
        if ability in control_damage_effects.values():
            minimum, maximum = (
                (-0.034, 0.067) if ability == THRESH_DEATH_SENTENCE else (-0.034, 0.034)
            )
            matches = [
                time
                for time in impact_frames.get((ability, caster, target), ())
                if minimum <= start - time <= maximum
            ]
            if len(matches) == 1:
                corroborated_control[ability, caster, target, matches[0]].append(interval)
            continue
        if ability == SNOWBALL_KNOCKUP:
            ownership = snowball_ownership[caster]
            recent = max((row for row in ownership if row[0] <= start), default=None)
            if (
                recent is None
                or recent[1] != BIGGEST_SNOWBALL_EVER
                or any(
                    start < time <= end and augment in PANDORA_IDS for time, augment in ownership
                )
            ):
                continue
        verified_control.append(interval)
    verified_control.extend(
        matches[0] for matches in corroborated_control.values() if len(matches) == 1
    )
    control = sorted(verified_control, key=lambda interval: interval[4])
    echo_owners = {
        player["id"]
        for player in (document["summary"].get("details") or {}).get("players", ())
        if ECHO_CAST in (player.get("augments") or ())
    }
    echo_by_owner = defaultdict(list)
    for row in acquisitions:
        if row["augmentId"] in PANDORA_IDS or row["augmentId"] == ECHO_CAST:
            echo_by_owner[row["participantId"]].append((row["firstObservedAt"], row["augmentId"]))
    ludens_inventory = (
        item_inventory_changes(document, 6655)
        if any(
            echo.get("ludensDamage") or echo.get("ludensPrimaryDamage") for echo in echoes.values()
        )
        else {}
    )
    casts = []
    for identifier, time, owner, ability in rows:
        if time <= duration:
            entry = {"id": identifier, "time": time, "participantId": owner}
            if ability:
                entry["ability"] = ability
                if ability not in ECHO_AREA_ABILITIES and ability not in (
                    KARTHUS_REQUIEM,
                    IVERN_TRIGGERSEED,
                ):
                    entry["skillshot"] = True
            echo = echoes.get(identifier)
            if echo and echo["time"] <= duration:
                ownership = echo_by_owner[owner]
                latest = max((row for row in ownership if row[0] <= time), default=None)
                if (latest is not None and latest[1] == ECHO_CAST) or (
                    latest is None
                    and owner in echo_owners
                    and all(augment != ECHO_CAST for _, augment in ownership)
                ):
                    echo_damage = (
                        [hit for hit in echo["damage"] if hit["time"] <= duration]
                        if document["damage"].get("validation", {}).get("status") == "passed"
                        else []
                    )
                    if echo["kind"] in ("volley", "area-activation") or echo_damage:
                        view = {**echo, "damage": echo_damage}
                        if "secondaryDamage" in view:
                            view["secondaryDamage"] = [
                                hit
                                for hit in view["secondaryDamage"]
                                if echo_damage and hit["time"] <= duration
                            ]
                        if "ludensDamage" in view or "ludensPrimaryDamage" in view:
                            history = ludens_inventory.get(owner, ())
                            owned = bisect_left(history, echo["time"], key=lambda row: row[0]) - 1
                            next_change = (
                                history[owned + 1][0] if owned + 1 < len(history) else math.inf
                            )
                            for field in ("ludensDamage", "ludensPrimaryDamage"):
                                if field not in view:
                                    continue
                                view[field] = [
                                    hit
                                    for hit in view[field]
                                    if echo_damage
                                    and owned >= 0
                                    and history[owned][1]
                                    and hit["time"] < next_change
                                    and hit["time"] <= duration
                                ]
                            if inferred := view.get("ludensPrimaryDamage"):
                                view["secondaryDamage"] = [
                                    hit for hit in view["secondaryDamage"] if hit not in inferred
                                ]
                        if "hemorrhageDamage" in view:
                            view["hemorrhageDamage"] = [
                                hit for hit in view["hemorrhageDamage"] if hit["time"] <= duration
                            ]
                        entry["echoCast"] = view
            charge = varus_charge_ends.get((owner, round(time, 3)))
            if ability == VARUS_PIERCING_ARROW and charge is not None:
                entry["chargeSeconds"] = charge
            if identifier in xerath_casts:
                entry["chargeSeconds"] = xerath_casts[identifier][0]
            if identifier in pyke_casts:
                entry["chargeSeconds"] = pyke_casts[identifier]
            casts.append(entry)
    augment_activations = _timed_augment_activations(timed_augment_buffs, acquisitions, duration)
    for activation in augment_activations:
        if activation["augmentId"] == 1349:
            refund = awakening_refunds.get((activation["participantId"], activation["start"]))
            if refund:
                activation["cooldownRefund"] = refund
    _verify_homeguard_suppressions(augment_activations, document)
    _measure_augment_shields(augment_activations, combat)
    teams = {owner: team for owner, team, _, _ in roster}
    _link_hits(casts, roster, document["damage"])
    _link_bone_skewer(casts, document["damage"])
    bees_damage_indices, shadowflame_bees = matched_bees_and_shadowflame_damage(
        document["damage"]["events"],
        bees_damage_trains(document, acquisitions, timed_augment_buffs),
        shadowflame_inventory,
        combat,
    )
    _link_xerath_area_casts(casts, xerath_casts, document["damage"], bees_damage_indices, duration)
    _link_early_xerath_barrages(
        augment_activations, timed_augment_buffs, revolution_timers, document, casts
    )
    if xerath_slows:
        _link_xerath_w_slows(casts, xerath_slows, control, document["damage"]["events"])
    for spell, shots in projectiles.items():
        spell_impacts = impacts.get(spell, ())
        if spell.name == VARUS_PIERCING_ARROW and varus_terminals:
            spell_impacts = [
                *spell_impacts,
                *_varus_terminal_impacts(casts, spell_impacts, varus_terminals, document["damage"]),
            ]
        _link_projectiles(casts, spell_impacts, document["damage"], spell)
        _link_projectile_collisions(
            casts, shots, impacts.get(spell, ()), spell, teams, document["damage"]
        )
        _link_projectile_expiries(
            casts, shots, expiries.get(spell, ()), document["damage"], duration, spell
        )
        _link_projectile_control(casts, shots, control, spell)
    _link_mark_hits(casts, mark_impacts, document["damage"], mark_availability)
    _link_mark_releases(
        casts,
        mark_release_evidence,
        document["damage"],
        mark_availability,
        duration,
        non_champion_damage,
    )
    skillshot_hits = _confirmed_zap_hits(document["damage"], zap_reveals)
    _link_zap_casts(
        casts,
        zap_pairs,
        skillshot_hits,
        document,
        zap_reveals,
        zap_cast_counts,
        zap_flights,
        non_champion_damage,
    )
    _link_spawned_projectiles(
        casts,
        nidalee_flights,
        document["damage"],
        duration,
        NIDALEE_JAVELIN_TOSS,
        "JavelinToss",
        non_champion_damage,
    )
    _link_spawned_projectiles(
        casts,
        thresh_flights,
        document["damage"],
        duration,
        THRESH_DEATH_SENTENCE,
        "ThreshQMissile",
        non_champion_damage,
    )
    _link_spawned_projectiles(
        casts,
        mundo_flights,
        document["damage"],
        duration,
        MUNDO_INFECTED_BONESAW,
        "DrMundoQ",
        non_champion_damage,
    )
    thresh_control_indices = {
        interval: index
        for index, interval in enumerate(control)
        if interval[2] == THRESH_DEATH_SENTENCE
    }
    for cast in casts:
        if cast.get("ability") != THRESH_DEATH_SENTENCE:
            continue
        for index in cast.get("hitEventIndices", ()):
            impact = document["damage"]["events"][index]
            key = THRESH_DEATH_SENTENCE, impact["source"], impact["target"], impact["time"]
            matches = corroborated_control.get(key, ())
            if len(matches) == 1 and matches[0] in thresh_control_indices:
                cast.setdefault("controlEventIndices", []).append(
                    thresh_control_indices[matches[0]]
                )
    link_thresh_hook_refunds(document, casts, control, thresh_q_timers, combat)
    for cast in casts:
        ability = cast.get("ability")
        if (
            "projectileTravelUnits" in cast
            and (travel := PROJECTILE_TRAVEL.get(ability)) is not None
        ):
            cast["projectileParameters"] = {
                "speedUnitsPerSecond": travel.units_per_second,
                "rangeUnits": travel.range_units,
            }
        if ability == "Mark" and (indices := cast.get("hitEventIndices")):
            # A piercing or empowered Mark can have multiple damage records for one throw.
            skillshot_hits.append({"eventIndex": indices[0], "ability": "Mark"})
    frozen_heart_hits = linked_frozen_heart_hits(document, frozen_heart, frozen_heart_inventory)
    auto_attack_starts = linked_auto_attack_starts(document, auto_attacks)
    model_ranged_attack_releases(document, auto_attack_starts, release_candidates, combat)
    model_frozen_heart_windup(document, frozen_heart_hits, auto_attack_starts, combat)
    unending_healing, unending_damage = matched_unending_pulses(
        document, unending_inventory, combat
    )
    vow_allies = knights_vow_protected_allies(document, knights_vow_snapshots)
    periodic_damage, shadowflame_damage = estimated_periodic_item_damage(
        document, periodic_item_buffs, periodic_item_inventory, shadowflame_inventory, combat
    )
    goliath_channels = observed_goliath_channels(acquisitions, combat, duration)
    brain_breaks = big_brain_shield_breaks(document, big_brain_markers)
    brain_grants = (
        big_brain_shield_grants(acquisitions, combat, duration) if big_brain_owners else []
    )
    paired_vitals, marked_vitals, vital_incoming = paired_en_passant
    matched_vitals = matched_en_passant_damage(
        document, acquisitions, timed_augment_buffs, combat, paired_vitals, marked_vitals
    )
    shielded_vitals = matched_vital_shield_damage(
        document, acquisitions, combat, marked_vitals, vital_incoming, matched_vitals
    )
    en_passant_indices = sorted(matched_vitals | shielded_vitals.keys())
    marker_activations = confirmed_vital_activations_without_damage(
        document, acquisitions, timed_augment_buffs, vital_markers, en_passant_indices
    )
    return {
        "status": "available",
        "recordedItemTrackers": item_trackers,
        "events": casts,
        "skillshotHits": skillshot_hits,
        "elixirDamage": observed_sorcery_elixir_damage(document, elixir_buffs)
        | matched_wrath_circle_damage(document, elixir_buffs, combat, acquisitions),
        "ragebladeWindows": observed_rageblade_windows(
            periodic_item_buffs, rageblade_inventory, duration, combat
        ),
        "seryldaSlows": observed_serylda_slows(document, periodic_item_buffs, serylda_inventory),
        "hextechSoulSlows": observed_hextech_soul_slows(
            document, timed_augment_buffs, acquisitions
        ),
        "itemStatPeaks": observed_item_stat_peaks(peak_stat_inventory, combat),
        "bloodthirsterHealing": matched_bloodthirster_healing(
            document, bloodthirster_inventory, combat, non_champion_damage
        ),
        "enPassantIndices": en_passant_indices,
        "enPassantMarkerActivations": marker_activations,
        "enPassantHealing": estimated_en_passant_healing(
            document, en_passant_indices, combat, non_champion_damage, marker_activations
        ),
        "enPassantShieldDamage": [
            {
                "participantId": document["damage"]["events"][index]["source"],
                "time": document["damage"]["events"][index]["time"],
                "amount": amount,
            }
            for index, amount in sorted(shielded_vitals.items())
        ],
        "muramanaAwe": muramana_awe,
        "goliathAdaptive": observed_goliath_adaptive(goliath_channels, combat),
        "witchfulAnnieDamage": matched_witchful_annie_damage(document, acquisitions, combat),
        "goliathAttackDamage": matched_goliath_attacks(
            document, acquisitions, goliath_channels, combat
        ),
        "eclipseShields": observed_eclipse_shields(
            document, periodic_item_buffs, eclipse_inventory, combat
        ),
        "periodicItemDamage": periodic_damage,
        "shadowflameDamage": [
            row
            for row in shadowflame_damage
            + shadowflame_spell_damage(document, shadowflame_inventory, combat)
            + shadowflame_velkoz_passive_damage(document, shadowflame_inventory, combat)
            if row["eventIndex"] not in bees_damage_indices
        ]
        + shadowflame_bees,
        "titanicDamage": matched_titanic_cleave(document, titanic_inventory, combat),
        "bladeDamage": matched_blade_damage(document, blade_inventory, combat),
        "spellbladeDamage": {
            index: attribution
            for item, inventory in spellblade_inventory.items()
            for index, attribution in matched_spellblade_damage(
                document, item, inventory, periodic_item_buffs, combat
            ).items()
        },
        "unendingHealing": unending_healing,
        "augmentHitHealing": matched_augment_hit_healing(document, acquisitions, combat),
        "unendingDamage": unending_damage,
        "energizedDamage": matched_energized_damage(
            document, periodic_item_buffs, energized_inventory, combat
        ),
        "ragebladeDamage": matched_rageblade_wrath(
            document, rageblade_inventory, rageblade_rivals, combat
        ),
        "sunfireDamage": matched_sunfire_damage(
            document, periodic_item_buffs, sunfire_inventory, combat
        ),
        "knightsVowAllies": vow_allies,
        "knightsVowImpact": matched_knights_vow_impact(
            document, vow_inventory, combat, knights_vow_snapshots, vow_allies, native_damage_types
        ),
        "mysticPunchRefunds": observed_mystic_punch_refunds(
            document, acquisitions, mystic_cooldowns, non_champion_damage
        ),
        "recursionCooldowns": observed_recursion_cooldowns(
            document,
            acquisitions,
            recursion_timers,
            recursion_choices,
            recursion_charge_frames,
            combat,
            casts,
        ),
        "arcaneAxiom": observed_axiom_cooldowns(
            document,
            cooldowns,
            casts=casts,
            revolution_windows=revolution_windows,
            pyke_recast_events=pyke_recast_events,
            karthus_passive_windows=karthus_passive_windows,
            cassiopeia_upgrades=cassiopeia_upgrades,
        ),
        "squallSpreads": observed_squall_spreads(
            document, acquisitions, stormsurge_inventory, squall_marks, native_damage_types
        ),
        "squallCounterBoundaries": observed_squall_counter_boundaries(
            document,
            acquisitions,
            stormsurge_inventory,
            squall_marks,
            native_damage_types,
            item_trackers,
        ),
        "heavyHitter": heavy_hitter_damage(attacks, combat, document["damage"]["events"]),
        "heartsteel": observed_heartsteel_procs(document, heartsteel, heartsteel_inventory, combat),
        "heartsteelHealth": observed_heartsteel_health(
            document, heartsteel_health, heartsteel_inventory
        ),
        "weaponDestiny": weapon_destiny_stats(document, combat, native_wooglet),
        "boomBassHits": linked_boom_bass_hits(
            document,
            boom_bass,
            boom_windows,
            combat,
            attack_starts=auto_attack_starts,
            frozen_heart_hits=frozen_heart_hits,
            release_candidates=release_candidates,
        ),
        "frozenHeartHits": frozen_heart_hits,
        "autoAttackStarts": auto_attack_starts,
        "bigBrainBreaks": brain_breaks,
        "bigBrainGrants": brain_grants,
        "bigBrainAbsorption": estimated_big_brain_absorption(
            document, combat, brain_grants, brain_breaks, big_brain_markers
        ),
        "augmentActivations": augment_activations,
        "madScientistForms": observed_mad_scientist_forms(document, acquisitions, combat),
        "steadfasterEntries": observed_steadfaster_entries(acquisitions, combat),
        "blueBarrierShields": matched_blue_barrier_shields(
            document, blue_barrier_owners, acquisitions, timed_augment_buffs, combat
        ),
        "apScaling": observed_ap_scaling(document, ap_scaling_owners, acquisitions, combat),
        "beesDamageIndices": sorted(bees_damage_indices),
        "crowdControl": [
            {
                "participantId": caster,
                "targetId": target,
                "ability": ability,
                "kind": kind,
                "start": start,
                "end": end,
            }
            for caster, target, ability, kind, start, end in control
        ],
    }
