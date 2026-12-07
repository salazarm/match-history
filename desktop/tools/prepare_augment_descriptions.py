"""Build local augment descriptions from exported Riot BIN data and English RST strings."""

import argparse
import ast
import html
import json
import math
import re
import struct
from pathlib import Path

from xxhash import xxh3_64_intdigest

ROOT = Path(__file__).resolve().parents[2]


def strings(path):
    data = Path(path).read_bytes()
    if data[:4] != b"RST\x05":
        raise ValueError("Expected current Riot string table")
    count = struct.unpack_from("<I", data, 4)[0]
    start = 8 + count * 8
    mask = (1 << 38) - 1
    result = {}
    for index in range(count):
        packed = struct.unpack_from("<Q", data, 8 + index * 8)[0]
        at = start + (packed >> 38)
        end = data.index(0, at)
        result[packed & mask] = data[at:end].decode("utf-8", "replace")
    return lambda key: result.get(xxh3_64_intdigest(key.lower().encode()) & mask)


def fixed_calculations(spell):
    """Read literal tooltip calculations without evaluating stat-dependent parts."""
    result = {}
    for name, calculation in spell.get("mSpellCalculations", {}).items():
        if calculation.get("__type") != "GameCalculation" or any(
            field in calculation for field in ("mMultiplier", "mRangedMultiplier")
        ):
            continue
        parts = calculation.get("mFormulaParts", ())
        if len(parts) != 1 or parts[0].get("__type") != "NumberCalculationPart":
            continue
        number = parts[0].get("mNumber")
        if type(number) in (float, int) and math.isfinite(number):
            result[name.lower()] = (number, calculation.get("mDisplayAsPercent") is True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--strings", required=True)
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--definitions", action="append", required=True)
    args = parser.parse_args()
    lookup = strings(args.strings)
    definitions = {}
    for source in args.definitions:
        definitions.update(json.loads(Path(source).read_text(encoding="utf-8")))
    source_catalog = json.loads((ROOT / "assets/augments.json").read_text(encoding="utf-8"))
    client_rows = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    known = {
        str(value.get("AugmentPlatformId"))
        for value in definitions.values()
        if isinstance(value, dict) and value.get("__type") == "AugmentData"
    }
    for row in client_rows:
        if str(row["id"]) in known:
            continue
        name = row["augmentNameId"]
        stem = name.removeprefix("ARAM_")
        candidates = [
            f"Kiwi_{name}_Summary",
            f"Cherry_{stem}_Tooltip",
            f"Cherry_{stem}_Summary",
            f"Kiwi_{stem}_Summary",
            f"Kiwi_{name}_Description",
            f"Cherry_{stem}_Description",
        ]
        candidates += [
            prefix + identifier + suffix
            for prefix in ["Kiwi_", "Cherry_", "Augment_", ""]
            for identifier in [name, stem, "ARAM_" + stem]
            for suffix in ["_Description", "_Tooltip", "_Summary", "_ExtendedDescription", "_Desc"]
        ]
        key = next((key for key in candidates if lookup(key)), None)
        if key:
            definitions["description-" + str(row["id"])] = {
                "__type": "AugmentData",
                "AugmentPlatformId": row["id"],
                "DescriptionTra": key,
                "NameTra": "",
            }
    descriptions = {}
    for value in definitions.values():
        if not isinstance(value, dict) or value.get("__type") != "AugmentData":
            continue
        identity = str(value.get("AugmentPlatformId"))
        entry = source_catalog.get(identity)
        if not entry:
            continue
        raw = lookup(value.get("DescriptionTra", "")) or lookup(value.get("AugmentTooltipTra", ""))
        if not raw:
            continue
        spell = definitions.get(value.get("RootSpell"), {}).get("mSpell", {})
        numbers = {
            row["name"].lower(): row["values"][0]
            for row in spell.get("DataValues", [])
            if row.get("values") and all(v == row["values"][0] for v in row["values"])
        }
        fixed = fixed_calculations(spell)
        unresolved = set()

        def localize(match):
            key = match[1].strip()
            return lookup(key) or ("your ability" if key == "SpellName" else key)

        for _ in range(5):
            updated = re.sub(r"\{\{([^{}]+)\}\}", localize, raw)
            if updated == raw:
                break
            raw = updated

        def variable(match):
            if match[1].lower() == "spellname":
                return "your ability"
            expression = match[1].split(".0")[0]
            if expression.lower() in fixed and expression.lower() not in numbers:
                number, percent = fixed[expression.lower()]
                suffix = "%" if percent and not match.string[match.end() :].startswith("%") else ""
                return f"{number * (100 if percent else 1):.5g}{suffix}"
            try:
                tree = ast.parse(expression, mode="eval")

                def calculate(node):
                    if isinstance(node, ast.Expression):
                        return calculate(node.body)
                    if isinstance(node, ast.Constant) and type(node.value) in (float, int):
                        return node.value
                    if isinstance(node, ast.Name):
                        return numbers[node.id.lower()]
                    if isinstance(node, ast.BinOp):
                        left, right = calculate(node.left), calculate(node.right)
                        if isinstance(node.op, ast.Mult):
                            return left * right
                        if isinstance(node.op, ast.Add):
                            return left + right
                        if isinstance(node.op, ast.Sub):
                            return left - right
                        if isinstance(node.op, ast.Div):
                            return left / right
                    raise ValueError("Dynamic expression")

                return f"{calculate(tree):.5g}"
            except SyntaxError, KeyError, ValueError, ZeroDivisionError:
                unresolved.add(match[1])
                return "(scales)"

        raw = re.sub(r"@([^@]+)@", variable, raw)
        raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
        raw = re.sub(r"(?i)%i:goldCoins%\s*(\d+(?:\.\d+)?)(?=\s*</gold>)", r"\1 Gold", raw)
        raw = re.sub(r"%i:[^%]+%", "", raw)
        text = html.unescape(re.sub("<[^>]+>", "", raw)).strip()
        text = re.sub(r"[ \t]+", " ", text)
        if identity == "2132" and text == "Gain (scales) Omnivamp.":
            text = "Gain 10% omnivamp plus 3.5 percentage points per 100 ability power."
            unresolved.discard("Calc_Vamp")
        name = lookup(value.get("NameTra", ""))
        descriptions[identity] = {
            "description": text,
            "descriptionSource": "installed-game-16.23",
            "dynamicValues": sorted(unresolved),
        }
        if name and name.strip():
            descriptions[identity]["name"] = name.strip()
    (ROOT / "assets/augment-descriptions.json").write_text(
        json.dumps(descriptions, ensure_ascii=False), encoding="utf-8"
    )
    for identity, description in descriptions.items():
        source_catalog[identity].update(description)
    (ROOT / "assets/augments.json").write_text(
        json.dumps(source_catalog, ensure_ascii=False), encoding="utf-8"
    )
    path = ROOT / "assets/match-catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    catalog["augments"] = source_catalog
    path.write_text(
        json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(f"Bundled real descriptions for {len(descriptions)} augment definitions.")


if __name__ == "__main__":
    main()
