"""Checks the verified effect identity boundary, including unknown preservation."""

import unittest

from damage_origin import PROFILE, classify


class DamageOriginTests(unittest.TestCase):
    def packet(self, value):
        return {"fields": [{"offset": 44, "value": value, "category": "helper", "selector": 2}]}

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
