"""Checks the verified effect identity boundary, including unknown preservation."""

import unittest

from match_history.analysis.damage_origin import PROFILE, classify, refresh_cached_origins


class DamageOriginTests(unittest.TestCase):
    def test_summoner_damage_requires_the_reported_spell_slot(self):
        event = {"source": 1, "effectHash": 0x010EE3CC, "instanceKind": "unknown"}
        doc = {
            "source": {"build": "16.23.841.8428"},
            "summary": {
                "participants": [{"id": 1, "champion": "Ashe"}],
                "details": {"players": [{"id": 1, "spells": [4, 32]}]},
            },
            "damage": {"validation": {"status": "passed"}, "events": [event]},
        }
        with_mark = refresh_cached_origins(doc)["damage"]["events"][0]
        self.assertEqual(
            (with_mark["instanceKind"], with_mark["effectName"]), ("spell", "SummonerSnowball")
        )
        doc["summary"]["details"]["players"][0]["spells"] = [4, 6]
        self.assertEqual(refresh_cached_origins(doc)["damage"]["events"][0], event)

    def test_reviewed_origins_apply_to_current_decoder_and_saved_replays(self):
        build = "16.23.841.8428"
        event = {"source": 1, "effectHash": 0x06553002, "instanceKind": "unknown", "amount": 37}
        document = {
            "source": {"build": build},
            "summary": {"participants": [{"id": 1, "champion": "Fiddlesticks"}]},
            "damage": {"validation": {"status": "passed"}, "events": [event]},
        }
        new_event = refresh_cached_origins(document)["damage"]["events"][0]
        expected = classify(self.packet(event["effectHash"]), "Fiddlesticks", build)
        self.assertEqual(expected["effectName"], "FiddleSticksR")
        self.assertEqual(new_event, {**event, **expected})
        self.assertEqual(event["instanceKind"], "unknown")

    def packet(self, value):
        return {"fields": [{"offset": 44, "value": value, "category": "helper", "selector": 2}]}

    def test_cast_projectile_with_attack_in_its_name_keeps_the_spell_category(self):
        packet = self.packet(0x0FE90CBB)
        origin = classify(packet, "Smolder", "16.23.841.8428")
        self.assertEqual(
            (origin["instanceKind"], origin["effectName"]), ("spell", "SmolderEAttack")
        )
        self.assertEqual(classify(packet, "Akshan", "16.23.841.8428")["instanceKind"], "unknown")

    def test_card_damage_is_an_attack_and_is_bound_to_twisted_fate(self):
        for effect, name in (
            (0x02313F6B, "RedCardAttack"),
            (0x0930398B, "BlueCardAttack"),
            (0x0CA139FB, "GoldCardAttack"),
        ):
            packet = self.packet(effect)
            origin = classify(packet, "TwistedFate", "16.23.841.8428")
            self.assertEqual((origin["instanceKind"], origin["effectName"]), ("attack", name))
            self.assertEqual(classify(packet, "Sylas", "16.23.841.8428")["instanceKind"], "unknown")

    def test_known_attack_and_spell_effect(self):
        for name, kind in [
            ("TwitchBasicAttack", "attack"),
            ("TwitchCritAttack", "attack"),
            ("TwitchExpunge", "spell"),
        ]:
            effect = next(
                int(h) for h, e in PROFILE["champions"]["Twitch"].items() if e["name"] == name
            )
            result = classify(self.packet(effect), "Twitch", "16.23.841.8428")
            self.assertEqual((result["instanceKind"], result["effectName"]), (kind, name))

    def test_unknown_hash_and_source_are_not_guessed(self):
        self.assertEqual(
            classify(self.packet(0x6A4229FC), "Twitch", "16.23.841.8428")["instanceKind"], "unknown"
        )
        self.assertEqual(
            classify(self.packet(0x18CECB), "Lux", "16.23.841.8428")["instanceKind"], "unknown"
        )

    def test_dictionary_is_exact_build_only(self):
        self.assertEqual(
            classify(self.packet(0x18CECB), "Twitch", "16.22.834.8910"), {"instanceKind": "unknown"}
        )

    def test_missing_field_and_constants_stay_unknown(self):
        self.assertEqual(classify({}, "Twitch", "16.23.841.8428")["instanceKind"], "unknown")
        for selector, value in PROFILE["hashField"]["constants"].items():
            result = classify(
                {
                    "fields": [
                        {
                            "offset": 44,
                            "value": None,
                            "category": "constant",
                            "selector": int(selector),
                        }
                    ]
                },
                "Twitch",
                "16.23.841.8428",
            )
            self.assertEqual(result, {"instanceKind": "unknown", "effectHash": value})


if __name__ == "__main__":
    unittest.main()
