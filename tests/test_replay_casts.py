import unittest

from match_history.replay.replay_casts import (
    MARK_DAMAGE_HASH,
    PROJECTILE_ABILITIES,
    PROJECTILE_DESTROY_PACKET,
    PYKE_Q_CHARGE,
    _cast_ability,
    _link_hits,
    _link_mark_releases,
    _link_projectile_collisions,
    _link_projectile_control,
    _link_projectile_expiries,
    _link_projectiles,
    _link_spawned_projectiles,
    _link_zap_casts,
    _paired_control_events,
    _pyke_charge_releases,
    _spawned_projectile_flight,
    _varying_ludens_repeats,
)


class ReplayCastTests(unittest.TestCase):
    def test_ludens_repeat_chain_survives_observed_resistance_and_crit_changes(self):
        damage = (100, 20, 20, 16, 16 / 1.14, 16 / 1.14)
        hits = [{"time": 10 + index / 5, "amount": amount} for index, amount in enumerate(damage)]
        frames = [[hit] for hit in hits]
        combat = {
            (1, "unscaledAbilityPower"): [(9, 100)],
            (1, "abilityPowerMultiplierBonus"): [(9, 0)],
            (1, "flatMagicPen"): [(9, 0)],
            (1, "magicResistanceRemaining"): [(9, 1)],
            (2, "magicResistance"): [(9, 100), (10.5, 150)],
            (2, "maxHealth"): [(9, 1000)],
            (2, "currentHealth"): [
                (10.15, 350),
                (10.25, 340),
                (10.35, 330),
                (10.45, 320),
                (10.55, 310),
                (10.65, 300),
                (10.75, 290),
                (10.85, 490),
                (10.95, 500),
                (11.05, 510),
            ],
        }
        items = {(6655, 1): [(9, True)], (4645, 1): [(9, True)], (3143, 2): [(9, True)]}
        self.assertEqual(_varying_ludens_repeats(frames, combat, items, 1, 2), hits)
        self.assertEqual(_varying_ludens_repeats(frames, combat, items | {(3143, 2): []}, 1, 2), [])
        frames[4].append(dict(hits[4]))
        self.assertEqual(_varying_ludens_repeats(frames, combat, items, 1, 2), [])

    def test_mark_releases_count_as_skillshots_with_only_unobstructed_expiries_missed(self):
        casts = [
            {"participantId": 1, "time": 10},
            {"participantId": 1, "time": 20},
            {"participantId": 2, "time": 30},
        ]
        evidence = ([(1, 300), (1, 600), (2, 900)], {300: [11.3], 600: [21.3], 900: [31.3]}, {})
        damage = {
            "validation": {"status": "passed"},
            "events": [{"source": 1, "time": 21, "effectHash": MARK_DAMAGE_HASH}],
        }
        _link_mark_releases(casts, evidence, damage, {1: [(0, 100)]}, 100)
        self.assertTrue(casts[0]["skillshot"])
        self.assertEqual(casts[0]["outcome"], "missed")
        self.assertEqual(casts[1]["ability"], "Mark")
        self.assertNotIn("outcome", casts[1])
        self.assertNotIn("ability", casts[2])

    def test_mark_requires_a_unique_projectile_and_native_non_champion_damage(self):
        for competing, recorded, outcome in (
            (False, True, "non-champion"),
            (True, True, None),
            (False, False, None),
        ):
            with self.subTest(competing=competing, recorded=recorded):
                cast = {"participantId": 1, "time": 10}
                terminal = (10.2, PROJECTILE_DESTROY_PACKET, False)
                evidence = ([(1, 300)], {}, {300: [terminal] * (2 if competing else 1)})
                damage = {"validation": {"status": "passed"}, "events": []}
                hits = [
                    {"source": 1, "time": 10.2, "effectHash": MARK_DAMAGE_HASH, "relation": "enemy"}
                ]
                _link_mark_releases(
                    [cast], evidence, damage, {1: [(0, 100)]}, 100, hits if recorded else []
                )
                self.assertEqual(cast.get("outcome"), outcome)

    def test_bone_skewer_groups_only_the_verified_charge_release(self):
        sender = 11
        time = 25.5
        packets = {
            (24, sender, b"opener"): 1,
            (time, sender, b"\x5d" + bytes(108)): 2,
            (time, sender, b"\x5f\x01" + bytes(113)): 3,
            (time, sender, b"\x5f\x02" + bytes(113)): 4,
        }
        buffs = [(24, True, 1, 9, PYKE_Q_CHARGE, 1), (time, False, 1, 9, PYKE_Q_CHARGE, 0)]
        self.assertEqual(
            _pyke_charge_releases(packets, {sender: 1}, buffs, {1: "Pyke"}), ({2: 1.5}, {1, 3, 4})
        )
        self.assertEqual(
            _pyke_charge_releases(packets, {sender: 1}, buffs[1:], {1: "Pyke"}), ({}, set())
        )

    def test_nidalee_requires_unique_release_entity_and_matching_named_damage(self):
        owners = {57: 1, 58: 2}
        frames = {38: {(57, 257, b"rel"), (100, 66, b"ab"), (100, 682, b"abc")}}
        terminals = {100: {(55, 784, bytes(17)), (55, 479, b"")}}
        flight = _spawned_projectile_flight(38, 57, owners, frames, terminals, (35,))
        self.assertEqual(flight, (38, 55, 2))
        cast = {"id": "q", "participantId": 1}
        miss = {"id": "m", "participantId": 1}
        damage = {
            "validation": {"status": "passed"},
            "events": [
                dict(
                    time=55 / 30,
                    source=1,
                    target=2,
                    amount=100,
                    relation="enemy",
                    effectName="JavelinToss",
                ),
            ],
        }
        _link_spawned_projectiles(
            [cast, miss],
            {"q": flight, "m": (100, 135, None)},
            damage,
            10,
            "Javelin Toss",
            "JavelinToss",
        )
        self.assertEqual(cast["hitEventIndices"], [0])
        self.assertEqual(miss["outcome"], "missed")
        terminals[100].update({(73, 213, b"\x6a")})
        self.assertEqual(
            _spawned_projectile_flight(38, 57, owners, frames, terminals, (35,)), flight
        )
        frames[38].update({(101, 66, b"ab"), (101, 682, b"abc")})
        self.assertIsNone(_spawned_projectile_flight(38, 57, owners, frames, terminals, (35,)))

    def test_thresh_full_range_expiry_is_distinct_from_nidalee(self):
        owners = {57: 1, 58: 2}
        frames = {45: {(57, 257, b"rel"), (100, 66, b"ab"), (100, 682, b"abc")}}
        terminals = {100: {(64, 213, bytes([106]))}}
        self.assertEqual(
            _spawned_projectile_flight(45, 57, owners, frames, terminals, (18, 19)),
            (45, 64, None),
        )
        self.assertIsNone(_spawned_projectile_flight(45, 57, owners, frames, terminals, (35,)))

    def test_zap_pairs_require_matching_postgame_count_and_unique_verified_links(self):
        document = {
            "summary": {"details": {"players": [{"id": 1, "values": {"spell2Casts": 2}}]}},
            "damage": {"events": [{"time": 2.6, "source": 1}]},
        }
        pairs = {1: [("a", "b"), ("c", "d")]}
        hits = [{"eventIndex": 0, "ability": "Zap!"}]
        for later, expected in ((4.0, 2), (2.2, 4)):
            casts = [
                {"id": key, "participantId": 1, "time": stamp}
                for key, stamp in (("a", 2), ("b", 2), ("c", later), ("d", later))
            ]
            _link_zap_casts(casts, pairs, hits, document)
            self.assertEqual(len(casts), expected)
            if expected == 2:
                self.assertEqual(casts[0]["hitEventIndices"], [0])
                self.assertEqual(casts[1]["ability"], "Zap!")
                self.assertNotIn("outcome", casts[1])
            else:
                self.assertNotIn("ability", casts[0])

    def test_zap_can_link_an_enemy_reveal_without_a_damage_event_or_postgame_count(self):
        document = {
            "summary": {"participants": [{"id": 1, "team": 100}, {"id": 2, "team": 200}]},
            "damage": {"validation": {"status": "passed"}, "events": []},
        }
        casts = [{"id": key, "participantId": 1, "time": 2} for key in ("a", "b")]
        _link_zap_casts(casts, {1: [("a", "b")]}, [], document, {(1, 2, 2.7), (1, 1, 2.7)})
        self.assertEqual(
            casts,
            [
                {
                    "id": "a",
                    "participantId": 1,
                    "time": 2,
                    "ability": "Zap!",
                    "skillshot": True,
                    "targetReveal": {"targetId": 2, "time": 2.7},
                }
            ],
        )

    def test_zap_requires_a_unique_non_champion_impact_without_a_champion_reveal(self):
        document = {
            "summary": {"participants": [{"id": 1, "team": 100}, {"id": 2, "team": 200}]},
            "damage": {"validation": {"status": "passed"}, "events": []},
        }
        impact = {
            "source": 1,
            "target": 123,
            "time": 2.7,
            "amount": 75,
            "effectName": "JinxWMissile",
        }
        for impacts, reveals, expected in (
            ([impact], (), "non-champion"),
            ([impact, {**impact, "target": 456}], (), None),
            ([impact], ((1, 2, 2.7),), None),
        ):
            casts = [{"id": key, "participantId": 1, "time": 2.0} for key in ("a", "b")]
            _link_zap_casts(
                casts, {1: [("a", "b")]}, [], document, reveals, non_champion_damage=impacts
            )
            self.assertEqual(casts[0].get("outcome"), expected)
            if reveals:
                self.assertEqual(casts[0]["targetReveal"]["targetId"], 2)

    def test_zap_collision_can_confirm_an_enemy_without_fabricating_damage(self):
        document = {
            "summary": {
                "participants": [
                    {"id": 1, "team": 100},
                    {"id": 2, "team": 200},
                    {"id": 3, "team": 100},
                ]
            },
            "damage": {"validation": {"status": "passed"}, "events": []},
        }
        for target, expected in ((2, {"targetId": 2, "time": 2.7}), (3, None), (None, None)):
            casts = [{"id": key, "participantId": 1, "time": 2.0} for key in ("a", "b")]
            _link_zap_casts(
                casts,
                {1: [("a", "b")]},
                [],
                document,
                projectile_flights=({}, {"a": (75, 81, target)}),
            )
            self.assertEqual(casts[0].get("projectileCollision"), expected)
            self.assertNotIn("hitEventIndices", casts[0])

    def test_projectile_impact_must_fit_the_ability_flight_window(self):
        spell = PROJECTILE_ABILITIES["Ezreal"]
        for flight, expected in ((-0.001, False), (20 / 30, True), (21 / 30, False)):
            with self.subTest(flight=flight):
                launch = 2 + spell.windup
                impact = launch + flight
                impacts = [(7, launch, impact, 2)]
                cast = {"time": 2, "participantId": 1, "ability": spell.name}
                damage = {"validation": {"status": "passed"}, "events": []}
                _link_projectile_collisions(
                    [cast], [(7, launch)], impacts, spell, {1: 100, 2: 200}, damage
                )
                self.assertEqual("projectileCollision" in cast, expected)

                damage["events"].append(
                    {
                        "time": impact,
                        "effectName": spell.effect,
                        "source": 1,
                        "target": 2,
                        "relation": "enemy",
                    }
                )
                _link_projectiles([cast], impacts, damage, spell)
                self.assertEqual("hitEventIndices" in cast, expected)

    def test_control_can_confirm_a_hit_only_when_the_launch_and_caster_are_unambiguous(self):
        spell = PROJECTILE_ABILITIES["Lux"]
        casts = [
            {"time": time, "participantId": 1, "ability": spell.name} for time in (2, 4, 4.4, 6)
        ]
        projectiles = [
            (pair * 2 + member, cast["time"] + spell.windup)
            for pair, cast in enumerate(casts[:-1])
            for member in range(2)
        ]
        control = [
            (1, 2, spell.name, "root", 2.6, 4.6),
            (1, 3, spell.name, "root", 4.8, 6.8),
            (2, 3, spell.name, "root", 2.7, 4.7),
            (1, 3, spell.name, "root", 6.7, 8.7),
        ]
        _link_projectile_control(casts, projectiles, control, spell)
        self.assertEqual(casts[0]["controlEventIndices"], [0])
        self.assertAlmostEqual(casts[0]["projectileFlightSeconds"], 0.6 - spell.windup)
        self.assertTrue(all("controlEventIndices" not in cast for cast in casts[1:]))

    def test_crowd_control_pairs_only_unambiguous_enemy_buff_lifetimes(self):
        roster = {1: (100, "Morgana"), 2: (200, "Ahri"), 3: (100, "Lux")}
        root = 109937601
        events = [
            (1, True, 2, 0, root, 1),
            (3, False, 2, 0, root, 0),
            (4, True, 2, 0, root, 1),
            (5, True, 2, 0, root, 1),
            (6, False, 2, 0, root, 0),
            (7, True, 3, 0, root, 1),
            (9, False, 3, 0, root, 0),
            (10, True, 2, 0, root, 3),
            (12, False, 2, 0, root, 0),
            (13, True, 2, 0, root, 1),
            (13, False, 2, 0, root, 0),
            (16, False, 2, 0, root, 0),
        ]
        self.assertEqual(
            _paired_control_events(events, roster), [(1, 2, "Dark Binding", "root", 1, 3)]
        )

    def test_pyke_signature_needs_both_cast_fields_and_the_matching_champion(self):
        for spacing in (40, 46):
            payload = bytes(60) + bytes.fromhex("e39ce303") + bytes(spacing)
            payload += bytes.fromhex("dcec04dd0000")
            self.assertEqual(_cast_ability("Pyke", payload), "Death from Below")
            self.assertIsNone(_cast_ability("Viktor", payload))
            self.assertIsNone(_cast_ability("Pyke", payload + b"\x00"))
        self.assertIsNone(_cast_ability("Pyke", bytes(116) + bytes.fromhex("dcec04dd0000")))

    def test_haymaker_requires_all_three_fields_and_the_matching_champion(self):
        payload = bytearray(150)
        payload[-110:-106] = bytes.fromhex("cf610a1c")
        payload[-88:-84] = bytes.fromhex("475e45dc")
        payload[-5:-1] = bytes.fromhex("87868d00")
        self.assertEqual(_cast_ability("Sett", bytes(payload)), "Haymaker")
        self.assertIsNone(_cast_ability("Pyke", bytes(payload)))
        payload[-88] = 0
        self.assertIsNone(_cast_ability("Sett", bytes(payload)))

    def test_haymaker_links_multiple_targets_to_one_identified_cast(self):
        casts = [
            {"time": 7.25, "participantId": 1},
            {"time": 7.26, "participantId": 1, "ability": "Haymaker", "skillshot": True},
        ]
        damage = {
            "validation": {"status": "passed"},
            "events": [
                {
                    "time": 8.03,
                    "effectName": "SettW",
                    "source": 1,
                    "target": target,
                    "relation": "enemy",
                }
                for target in (2, 3)
            ],
        }
        _link_hits(casts, [(1, 100, "Sett", "One")], damage)
        self.assertNotIn("hitEventIndices", casts[0])
        self.assertEqual(casts[1]["hitEventIndices"], [0, 1])

    def test_void_seeker_links_by_launch_and_victim_across_variable_flight_times(self):
        casts = [
            {"time": time, "participantId": 1, "ability": "Void Seeker"} for time in (10, 20, 30)
        ]
        damage = {
            "validation": {"status": "passed"},
            "events": [
                {
                    "time": time,
                    "effectName": "KaisaW",
                    "source": 1,
                    "target": 2,
                    "relation": "enemy",
                }
                for time in (10.5, 21.4, 31.4)
            ],
        }
        _link_projectiles(
            casts,
            [(200, 10.4, 10.5, 2), (300, 20.4, 21.4, 2), (400, 30.4, 31.4, 3)],
            damage,
            PROJECTILE_ABILITIES["Kaisa"],
        )
        self.assertEqual(casts[0]["hitEventIndices"], [0])
        self.assertAlmostEqual(casts[0]["projectileFlightSeconds"], 0.1)
        self.assertAlmostEqual(casts[0]["projectileTravelUnits"], 175)
        self.assertEqual(casts[1]["hitEventIndices"], [1])
        self.assertAlmostEqual(casts[1]["projectileFlightSeconds"], 1.0)
        self.assertAlmostEqual(casts[1]["projectileTravelUnits"], 1750)
        self.assertNotIn("hitEventIndices", casts[2])

    def test_projectile_distance_uses_collision_time_instead_of_rounded_damage_time(self):
        spell = PROJECTILE_ABILITIES["Kaisa"]
        cast = {"time": 10, "participantId": 1, "ability": spell.name}
        damage = {
            "validation": {"status": "passed"},
            "events": [
                {
                    "time": 10.3998,
                    "effectName": spell.effect,
                    "source": 1,
                    "target": 2,
                    "relation": "enemy",
                }
            ],
        }
        _link_projectiles([cast], [(7, 10.4, 10.4002, 2)], damage, spell)
        self.assertEqual(cast["hitEventIndices"], [0])
        self.assertAlmostEqual(cast["projectileFlightSeconds"], 0.0002)
        self.assertAlmostEqual(cast["projectileTravelUnits"], 0.35)

    def test_void_seeker_only_scores_a_miss_for_unique_uncontradicted_full_range_expiry(self):
        casts = [
            {"time": time, "participantId": 1, "ability": "Void Seeker"}
            for time in (10, 20, 30, 40, 50)
        ]
        damage = {
            "validation": {"status": "passed"},
            "events": [{"time": 21.4, "effectName": "KaisaW", "source": 1}],
        }
        _link_projectile_expiries(
            casts,
            [(1, 10.4), (2, 20.4), (3, 30.4), (4, 30.41), (5, 40.4), (6, 50.4)],
            [(1, 10.4, 12.1), (2, 20.4, 22.1), (3, 30.4, 32.1), (6, 50.4, 52.1)],
            damage,
            51,
            PROJECTILE_ABILITIES["Kaisa"],
        )
        self.assertEqual(casts[0]["outcome"], "missed")
        self.assertAlmostEqual(casts[0]["projectileFlightSeconds"], 1.7)
        self.assertEqual(casts[0]["projectileTravelUnits"], 3000)
        self.assertTrue(all("outcome" not in cast for cast in casts[1:]))

    def test_mystic_shot_uses_own_windup_and_does_not_credit_essence_flux(self):
        spell = PROJECTILE_ABILITIES["Ezreal"]
        payload = bytearray(130)
        payload[-92:-88] = bytes.fromhex("25f9169b")
        payload[-5:-1] = bytes.fromhex("fedfed19")
        self.assertEqual(_cast_ability("Ezreal", bytes(payload)), spell.name)
        self.assertIsNone(_cast_ability("Kaisa", bytes(payload)))
        casts = [{"time": 5, "participantId": 1, "ability": spell.name}]
        damage = {
            "validation": {"status": "passed"},
            "events": [
                {"time": 5.6, "effectName": effect, "source": 1, "target": 2, "relation": "enemy"}
                for effect in ("EzrealW", "EzrealQ")
            ],
        }
        _link_projectiles(casts, [(7, 5 + 8 / 30, 5.6, 2)], damage, spell)
        self.assertEqual(casts[0]["hitEventIndices"], [1])

    def test_baleful_strike_records_two_champion_hits_as_one_cast(self):
        spell = PROJECTILE_ABILITIES["Veigar"]
        casts = [{"time": 2, "participantId": 1, "ability": spell.name}]
        launch = 2 + spell.windup
        damage = {
            "validation": {"status": "passed"},
            "events": [
                {
                    "time": time,
                    "effectName": spell.effect,
                    "source": 1,
                    "target": target,
                    "relation": "enemy",
                }
                for time, target in ((2.4, 2), (2.6, 3))
            ],
        }
        _link_projectiles(casts, [(7, launch, 2.4, 2), (7, launch, 2.6, 3)], damage, spell)
        self.assertEqual(casts[0]["hitEventIndices"], [0, 1])
        self.assertAlmostEqual(casts[0]["projectileFlightSeconds"], 2.4 - launch)

    def test_rocket_grab_end_area_damage_prevents_miss_classification(self):
        spell = PROJECTILE_ABILITIES["Blitzcrank"]
        casts = [{"time": 2, "participantId": 1, "ability": spell.name}]
        launch = 2 + spell.windup
        end = launch + 0.6
        damage = {
            "validation": {"status": "passed"},
            "events": [{"time": end, "effectName": "RocketGrab", "source": 1}],
        }
        _link_projectile_expiries(casts, [(7, launch)], [(7, launch, end)], damage, 20, spell)
        self.assertNotIn("outcome", casts[0])

    def test_light_binding_needs_both_projectile_records_to_expire(self):
        spell = PROJECTILE_ABILITIES["Lux"]
        casts = [{"participantId": 1, "time": time, "ability": spell.name} for time in (2, 4, 6)]
        a, b, c = (time + spell.windup for time in (2, 4, 6))
        projectiles = [(1, a), (2, a), (3, b), (4, b), (5, c)]
        expiries = [(1, a, a + 1.1), (3, b, b + 1.1), (4, b, b + 1.1), (5, c, c + 1.1)]
        damage = {"validation": {"status": "passed"}, "events": []}
        _link_projectile_expiries(casts, projectiles, expiries, damage, 10, spell)
        self.assertNotIn("outcome", casts[0])
        self.assertEqual(casts[1]["outcome"], "missed")
        self.assertNotIn("outcome", casts[2])

    def test_only_links_unambiguous_named_hits_to_the_correct_caster(self):
        casts = [
            {"time": 8.5, "participantId": 1},
            {"time": 8.5, "participantId": 2},
            {"time": 9.5, "participantId": 1},
            {"time": 9.51, "participantId": 1},
        ]
        roster = [(1, 100, "Pyke", "One"), (2, 200, "Malphite", "Two")]
        hits = [
            dict(time=time, effectName=effect, source=source, relation=relation)
            for time, effect, source, relation in [
                (9, "PykeR", 1, "enemy"),
                (9, "PykeR", 1, "enemy"),
                (9, "PykeR", 2, "enemy"),
                (10, "PykeR", 1, "enemy"),
                (8.75, "Landslide", 2, "ally"),
            ]
        ]
        _link_hits(casts, roster, {"validation": {"status": "passed"}, "events": hits})
        self.assertEqual(casts[0]["ability"], "Death from Below")
        self.assertEqual(casts[0]["hitEventIndices"], [0, 1])
        self.assertTrue(all("hitEventIndices" not in cast for cast in casts[1:]))
