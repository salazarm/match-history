import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "metadata", HERE / "desktop/tools/prepare_augment_tracker_metadata.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class MetadataTests(unittest.TestCase):
    def test_only_resolved_full_tooltip_proves_no_declared_counter(self):
        source = {"augments": [], "sources": [], "stringTableSha256": "b"}
        definitions = {
            "A": {"__type": "AugmentData", "AugmentPlatformId": 1, "AugmentTooltipTra": "full"},
            "B": {"__type": "AugmentData", "AugmentPlatformId": 2, "AugmentTooltipTra": "missing"},
            "C": {"__type": "AugmentData", "AugmentPlatformId": 3, "AugmentTooltipTra": "dynamic"},
        }

        def lookup(key):
            return {"full": "Gain movement speed.", "dynamic": "Damage: @f1@"}.get(key)

        rows = module.prepare(source, definitions, lookup)["augments"]
        self.assertEqual(rows["1"]["metadataStatus"], "verified")
        self.assertEqual(rows["2"]["metadataStatus"], "unverified")
        self.assertEqual(rows["3"]["metadataStatus"], "unverified")
        self.assertEqual(rows["2"]["counters"], [])

    def test_bundled_labels_preserve_scope_and_distinguish_percent_and_prevention(self):
        data = json.loads(
            (HERE / "assets/augment-tracker-metadata-16.23.json").read_text(encoding="utf8")
        )
        rows = data["augments"]
        self.assertEqual(data["builds"], module.VERIFIED_BUILDS)
        self.assertEqual(len(data["builds"]), 5)
        self.assertTrue(all(build.startswith("16.23.") for build in data["builds"]))
        self.assertNotIn("16.15.802.4387", data["builds"])
        self.assertGreaterEqual(len(rows), 270)
        self.assertEqual(sum(bool(r["counters"]) for r in rows.values()), 106)
        self.assertEqual(
            sum(any(c["kind"].startswith("damage-") for c in r["counters"]) for r in rows.values()),
            48,
        )
        self.assertEqual(rows["1005"]["counters"][0]["label"], "Bonus Healing")
        healing = next(c for c in rows["2007"]["counters"] if c["kind"] == "healing")
        self.assertEqual(healing["variable"], "f5")
        self.assertEqual(healing["unit"], "healing")
        self.assertFalse(any(c["kind"] == "healing" for c in rows["1353"]["counters"]))
        counters = [c for r in rows.values() for c in r["counters"]]
        self.assertEqual(len(counters), 150)
        self.assertTrue(any(c["unit"] == "count" and c["label"] == "Stacks" for c in counters))
        self.assertTrue(
            any(c["unit"] == "shielding" and c["label"] == "Bonus Shielding" for c in counters)
        )
        self.assertTrue(
            any(c["unit"] == "seconds" and c["label"] == "Seconds Saved" for c in counters)
        )
        self.assertEqual(rows["1048"]["counters"][0]["scope"], "champions")
        self.assertEqual(rows["1133"]["counters"][0]["scope"], "reported-unspecified")
        self.assertEqual(rows["3018"]["counters"][0]["unit"], "percent")
        self.assertEqual(rows["3018"]["counters"][0]["kind"], "damage-modifier")
        self.assertEqual(rows["1080"]["counters"][0]["kind"], "damage-prevented")
        self.assertTrue(
            all(
                a["binding"] == "unverified-child"
                for r in rows.values()
                for a in r["alternateSpells"]
            )
        )
        self.assertNotIn("C:/", json.dumps(data))

    def test_declared_index_validation_and_determinism(self):
        variable = {
            "variable": "@f2@",
            "label": "Damage Dealt",
            "isDamageLabel": True,
            "variableNumber": 2,
            "line": "Damage Dealt: @f2@",
            "displayDecimals": None,
        }
        row = {
            "augmentId": 1,
            "augmentDefinition": "Augment",
            "rootScriptName": "Root",
            "rootSpellHash": module.spell_hash("Root"),
            "tooltipKey": "Tooltip",
            "variables": [variable],
            "expandedTooltip": "Damage Dealt: @f2@",
        }
        source = {"augments": [row], "sources": [{"sha256": "a"}], "stringTableSha256": "b"}
        result = module.prepare(source, {})
        self.assertEqual(result, module.prepare(source, {}))
        self.assertEqual(result["augments"]["1"]["counters"][0]["index"], 1)
        variable["variableNumber"] = 17
        with self.assertRaises(ValueError):
            module.prepare(source, {})


if __name__ == "__main__":
    unittest.main()
