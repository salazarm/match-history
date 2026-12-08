import unittest

from match_history.league.match_details import (
    merge_details,
    normalize_details,
    normalize_footer_details,
    remap_details,
)


class MatchDetailsTests(unittest.TestCase):
    def test_backend_summary_keeps_loadout_and_explicit_zeros(self):
        raw = {
            "gameId": 10,
            "gameVersion": "16.23.841.8428",
            "mapId": 12,
            "queueId": 2400,
            "gameMode": "KIWI",
            "gameCreation": 1760000000000,
            "participants": [
                {
                    "participantId": 1,
                    "item0": 1037,
                    "item1": 0,
                    "item6": 220013,
                    "spell1Id": 4,
                    "goldEarned": 0,
                    "neutralMinionsKilled": float("nan"),
                    "summonerId": 9001,
                    "unknownPrivateNumber": 123,
                    "riotIdGameName": "A name",
                    "perks": {
                        "styles": [
                            {"style": 8000, "selections": [{"perk": 8005, "var1": 0}, {"perk": 0}]}
                        ],
                        "statPerks": {"offense": 5005, "defense": 0},
                    },
                }
            ],
            "teams": [
                {
                    "teamId": 100,
                    "win": False,
                    "bans": [{"championId": 103}, {"championId": -1}],
                    "objectives": {"tower": {"kills": 0, "first": False}},
                }
            ],
        }
        result = normalize_details(raw)
        self.assertEqual(result["match"]["patch"], "16.23")
        self.assertEqual(
            result["players"],
            [
                {
                    "id": 1,
                    "items": [1037, 0, None, None, None, None, 220013],
                    "spells": [4, None],
                    "values": {"goldEarned": 0},
                    "runes": {
                        "styles": [
                            {"id": 8000, "selections": [{"id": 8005, "values": [0, None, None]}]}
                        ],
                        "shards": {"offense": 5005},
                    },
                }
            ],
        )
        self.assertEqual(
            result["teams"],
            [
                {
                    "id": 100,
                    "win": False,
                    "bans": [103],
                    "objectives": {"tower": {"kills": 0, "first": False}},
                }
            ],
        )
        self.assertNotIn("events", result)

    def test_client_and_footer_normalize_their_native_fields(self):
        raw = {
            "participants": [
                {
                    "participantId": 7,
                    "spell2Id": 4,
                    "timeline": {"lane": "BOTTOM", "role": "DUO_SUPPORT"},
                    "stats": {"item3": 1234, "perk4": 8106, "perkSubStyle": 8100, "perk4Var2": 3},
                }
            ],
            "teams": [{"teamId": 100, "win": "Win", "firstDargon": False, "dragonKills": 0}],
        }
        player = normalize_details(raw)["players"][0]
        self.assertEqual(player["role"], "UTILITY")
        self.assertEqual(player["items"][3], 1234)
        self.assertEqual(player["spells"], [None, 4])
        self.assertEqual(
            player["runes"]["styles"][0]["selections"], [{"id": 8106, "values": [None, 3, None]}]
        )
        team = normalize_details(raw)["teams"][0]
        self.assertEqual(team["objectives"]["dragon"], {"kills": 0, "first": False})

        result = normalize_footer_details(
            [
                {
                    "ITEM0": "0",
                    "ITEM6": "1234",
                    "SUMMONER_SPELL_1": "4",
                    "GOLD_EARNED": "19",
                    "STAT_PERK_1": "5008",
                    "PERK_PRIMARY_STYLE": "8100",
                    "PERK0": "8112",
                }
            ],
            "16.23.841.8428",
        )
        self.assertEqual(
            result["players"][0],
            {
                "id": 1,
                "items": [0, None, None, None, None, None, 1234],
                "spells": [4, None],
                "values": {"goldEarned": 19},
                "runes": {
                    "styles": [{"id": 8100, "selections": [{"id": 8112}]}],
                    "shards": {"flex": 5008},
                },
            },
        )

    def test_only_verified_progression_events_become_details(self):
        raw = {"gameId": 10, "participants": [{"participantId": 2}]}
        timeline = {
            "gameId": 10,
            "participants": [{"participantId": 2}],
            "frames": [
                {
                    "events": [
                        {
                            "type": "ITEM_UNDO",
                            "timestamp": 2050,
                            "participantId": 2,
                            "beforeId": 1037,
                            "afterId": 0,
                        },
                        {
                            "type": "ITEM_SOLD",
                            "timestamp": 1200,
                            "participantId": 2,
                            "itemId": 1001,
                            "privacyField": "secret",
                        },
                        {
                            "type": "SKILL_LEVEL_UP",
                            "timestamp": 2050,
                            "participantId": 2,
                            "skillSlot": 1,
                            "levelUpType": "NORMAL",
                        },
                        {
                            "type": "ITEM_SOLD",
                            "timestamp": 1300,
                            "participantId": 99,
                            "itemId": 1001,
                        },
                        {
                            "type": "ITEM_DESTROYED",
                            "timestamp": 1300,
                            "participantId": 2,
                            "itemId": True,
                        },
                        {
                            "type": "SKILL_LEVEL_UP",
                            "timestamp": 1300,
                            "participantId": 2,
                            "skillSlot": 9,
                        },
                    ]
                }
            ],
        }
        self.assertEqual(
            normalize_details(raw, timeline)["events"],
            [
                {"type": "ITEM_SOLD", "time": 1.2, "participantId": 2, "itemId": 1001},
                {
                    "type": "ITEM_UNDO",
                    "time": 2.05,
                    "participantId": 2,
                    "beforeId": 1037,
                    "afterId": 0,
                },
                {
                    "type": "SKILL_LEVEL_UP",
                    "time": 2.05,
                    "participantId": 2,
                    "skillSlot": 1,
                    "levelUpType": "NORMAL",
                },
            ],
        )
        timeline["participants"] = [{"participantId": 4}]
        with self.assertRaisesRegex(ValueError, "participant map"):
            normalize_details(raw, timeline)

    def test_remaps_by_verified_roster_before_merging_partial_observations(self):
        partial = normalize_details(
            {"participants": [{"participantId": 7, "item0": 1001, "item1": 1002}]}
        )
        source = {
            "id": 7,
            "champion": "Anivia",
            "summonerName": "Player#NA1",
            "team": 100,
            "kills": 1,
            "deaths": 2,
            "championDamage": 110,
        }
        target = {**source, "id": 1, "summonerName": "Player"}
        other_player = {**source, "summonerName": "Other"}
        mapped = remap_details(partial, [source], [target, other_player])
        fresh = normalize_details(
            {"participants": [{"participantId": 1, "item0": 0, "item6": 2002}]}
        )
        self.assertEqual(
            merge_details(mapped, fresh)["players"],
            [
                {"id": 1, "items": [0, 1002, None, None, None, None, 2002]},
            ],
        )
        duplicate = {**target, "id": 2}
        self.assertEqual(remap_details(partial, [source], [target, duplicate])["players"], [])


if __name__ == "__main__":
    unittest.main()


class AugmentDetailsTests(unittest.TestCase):
    def test_footer_augments_keep_slot_order_and_empty_slots(self):
        details = normalize_footer_details(
            [{"PLAYER_AUGMENT_1": "3176", "PLAYER_AUGMENT_2": "0", "PLAYER_AUGMENT_3": "2087"}],
            "16.23.841.8428",
        )
        self.assertEqual(details["players"][0]["augments"], [3176, 0, 2087, None, None, None])
        self.assertNotIn("augments", normalize_footer_details([{}], "16.23.841.8428")["players"][0])
