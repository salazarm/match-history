import copy
import unittest

from desktop.tools.audit_augment_trackers import inventory
from desktop.tools.prepare_augment_tracker_metadata import spell_hash


class AugmentAuditTests(unittest.TestCase):
    def fixture(self):
        augment = {
            "__type": "AugmentData",
            "AugmentPlatformId": 42,
            "RootSpell": "root",
            "AdditionalSpells": ["root", "child"],
            "AugmentTooltipTra": "root-tooltip",
        }
        definitions = {
            "augment": augment,
            "alias": dict(augment),
            "root": {
                "mScriptName": "Augment_Public",
                "mBuff": {"mTooltipData": {"mLocKeys": {"keyTooltip": "root-tooltip"}}},
            },
            "child": {
                "mScriptName": "Augment_Public_Counter",
                "mBuff": {"mTooltipData": {"mLocKeys": {"keyTooltip": "child-tooltip"}}},
            },
            "dynamic": {
                "__type": "AugmentData",
                "AugmentPlatformId": 43,
                "AugmentTooltipTra": "dynamic-tooltip",
            },
        }
        metadata = {
            "augments": {
                "42": {
                    "rootSpellHash": spell_hash("Augment_Public"),
                    "counters": [{"index": 0}],
                    "additionalTrackers": [
                        {
                            "spellHash": spell_hash("Augment_Public_Counter"),
                            "counters": [{"index": 0}],
                        }
                    ],
                },
                "43": {"counters": []},
            }
        }
        translations = {
            "root-tooltip": "Armor: @f1@",
            "child-tooltip": "Health: @f1@",
            "dynamic-tooltip": "{{MissingVariant@f6@}}",
        }
        return definitions, translations.get, metadata

    def test_quest_progress_cannot_disappear_behind_root_only_coverage(self):
        definitions, lookup, metadata = self.fixture()
        definitions["augment"]["QuestData"] = {"Quest": "quest"}
        definitions["quest"] = {
            "QuestId": "{12345678}",
            "Milestones": [{"MilestoneDescriptionTra": "quest-tooltip"}],
        }

        def translated(key):
            return (
                "Damage Dealt: @QuestProgress@ / @QuestRequirement@"
                if key == "quest-tooltip"
                else lookup(key)
            )

        report = inventory(definitions, translated, metadata)
        self.assertEqual(report["summary"]["missingRootDeclarations"], 0)
        self.assertEqual(report["summary"]["missingQuestDeclarations"], 1)
        self.assertEqual(report["questProgressDeclarations"][0]["augmentId"], 42)
        metadata["augments"]["42"]["questTracker"] = {"questId": 0x12345679}
        self.assertEqual(
            inventory(definitions, translated, metadata)["summary"]["missingQuestDeclarations"], 1
        )
        metadata["augments"]["42"]["questTracker"] = {"questId": 0x12345678}
        self.assertEqual(
            inventory(definitions, translated, metadata)["summary"]["missingQuestDeclarations"], 0
        )

    def test_counts_aliases_and_selectors_without_promoting_internal_tokens(self):
        definitions, lookup, metadata = self.fixture()
        report = inventory(definitions, lookup, metadata)
        self.assertEqual(report["summary"]["uniqueAugments"], 2)
        self.assertEqual(report["summary"]["duplicateAugmentIds"], 1)
        self.assertEqual(report["summary"]["childRootAliases"], 1)
        self.assertEqual(report["summary"]["unresolvedAugments"], 1)
        self.assertEqual(report["missingRootDeclarations"], [])
        self.assertEqual(report["summary"]["missingChildDeclarations"], 0)

    def test_missing_binding_and_orphan_counter_are_reported_not_guessed(self):
        definitions, lookup, metadata = self.fixture()
        metadata["augments"]["42"]["additionalTrackers"] = []
        report = inventory(definitions, lookup, metadata)
        self.assertEqual(report["summary"]["missingChildDeclarations"], 1)
        orphan = copy.deepcopy(definitions["child"])
        orphan["mScriptName"] = "Augment_Unowned_Counter"
        definitions["orphan"] = orphan
        report = inventory(definitions, lookup, metadata)
        self.assertEqual(report["summary"]["orphanedCounterBuffs"], 1)
        self.assertIn("No explicit augment ownership", report["orphanedCounterBuffs"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
