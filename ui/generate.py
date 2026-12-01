"""Generate both renderer contracts from the authoritative component hierarchy."""

import argparse
import hashlib
import json
import re
from pathlib import Path


HERE = Path(__file__).resolve().parent


def identifier(value):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value):
        raise ValueError(f"Invalid generated identifier: {value}")
    return value


def load_spec(path=None):
    spec = json.loads((path or HERE / "shared-ui.json").read_text(encoding="utf-8"))
    if spec.get("schema") != "rift-shared-ui/v1":
        raise ValueError("Unsupported shared presentation schema")
    if set(spec["resolvedPrimitives"]) != set(spec["primitives"]) - {"repeat", "conditional", "component"}:
        raise ValueError("Primitive grammar and resolved primitive list differ")
    if spec["defaultInterval"] not in spec["intervals"]:
        raise ValueError("Default interval is not selectable")

    def check(node):
        kind = node.get("kind")
        if kind not in spec["primitives"]:
            raise ValueError(f"Unknown primitive: {kind}")
        if not isinstance(node.get("id"), str):
            raise ValueError("Each node needs a stable ID")
        if "action" in node and node["action"]["type"] not in spec["actions"]:
            raise ValueError("Node references an unknown typed action")
        if any(action.get("type") not in spec["actions"] for action in node.get("events", {}).values()):
            raise ValueError("Node event references an unknown typed action")
        if kind == "component":
            if node.get("component") not in spec["components"]:
                raise ValueError("Unknown shared component reference")
        elif kind == "repeat":
            for required in ("as", "items", "key", "template"):
                if required not in node:
                    raise ValueError(f"Repeat is missing {required}")
            check(node["template"])
        elif kind == "conditional":
            if "when" not in node or "then" not in node:
                raise ValueError("Conditional requires a predicate and true branch")
            check(node["then"])
            if "else" in node:
                check(node["else"])
        for child in node.get("children", []):
            check(child)

    for component in spec["components"].values():
        check(component)
    return spec


def rust_literal(value):
    return json.dumps(value, ensure_ascii=False)


def rust_action_code(spec):
    variants, arms = [], []
    for name, shape in spec["actions"].items():
        variant = identifier(shape["variant"])
        value_type = shape["valueType"]
        if value_type == "none":
            variants.append(variant)
            expression = f"Ok(UiAction::{variant})"
        elif value_type == "matchId":
            variants.append(variant + " { match_id: String }")
            expression = f"Ok(UiAction::{variant} {{ match_id: parse_match_id(&action[\"value\"])? }})"
        elif value_type == "metric":
            variants.append(variant + " { metric: MetricId }")
            expression = f"Ok(UiAction::{variant} {{ metric: serde_json::from_value(action[\"value\"].clone()).map_err(|_|\"Invalid metric action\".to_string())? }})"
        elif value_type == "interval":
            variants.append(variant + " { seconds: u32 }")
            expression = f"Ok(UiAction::{variant} {{ seconds: parse_interval(&action[\"value\"])? }})"
        elif value_type in ("tab", "participantToggle", "teamToggle", "time", "spike", "text", "page", "optionalTime", "availability", "bool", "id"):
            value = 'action["value"]'
            shapes = {
                "tab": ('tab: TabId', f'tab: serde_json::from_value({value}.clone()).map_err(|_|"Invalid tab")?'),
                "availability": ('availability: AvailabilityId', f'availability: serde_json::from_value({value}.clone()).map_err(|_|"Invalid availability")?'),
                "participantToggle": ('participant_id:u32,enabled:bool', f'participant_id:parse_u32(&{value}["participantId"])? ,enabled:parse_bool(&{value}["enabled"])?'),
                "teamToggle": ('team_id:u32,enabled:bool', f'team_id:parse_team(&{value}["teamId"])? ,enabled:parse_bool(&{value}["enabled"])?'),
                "time": ('time:f64', f'time:parse_time(&{value})?'),
                "spike": ('participant_id:u32,start:f64,end:f64', f'participant_id:parse_u32(&{value}["participantId"])? ,start:parse_time(&{value}["start"])? ,end:parse_range_end(&{value})?'),
                "text": ('text:String', f'text:{value}.as_str().ok_or("Invalid text")?.to_string()'),
                "page": ('page:u32', f'page:parse_u32(&{value})?'),
                "id": ('id:u32', f'id:parse_u32(&{value})?'),
                "bool": ('enabled:bool', f'enabled:parse_bool(&{value})?'),
                "optionalTime": ('time:Option<f64>', f'time:if {value}.is_null() {{None}} else {{Some(parse_time(&{value})?)}}'),
                "id": ('id:u32', f'id:parse_u32(&{value})?'),
                "bool": ('enabled:bool', f'enabled:parse_bool(&{value})?'),
                "optionalTime": ('time:Option<f64>', f'time:if {value}.is_null(){{None}}else{{Some(parse_time(&{value})?)}}'),
            }
            fields, assignments = shapes[value_type]
            variants.append(variant + ' {' + fields + '}')
            expression = f'Ok(UiAction::{variant} {{{assignments}}})'
        else:
            raise ValueError(f"Unsupported action payload type {value_type}")
        arms.append(f"{rust_literal(name)} => {expression},")
    return "\n".join([
        "#[derive(Clone, Debug, PartialEq)] pub enum UiAction {" + ",".join(variants) + "}",
        "pub fn parse_action(action:&serde_json::Value)->Result<UiAction,String>{match action[\"type\"].as_str().ok_or(\"UI action requires a type\")?{",
        *arms, '_=>Err("Unknown UI action".into()),}}',
        '#[derive(Clone,Copy,Debug,PartialEq,serde::Deserialize)] #[serde(rename_all="camelCase")] pub enum TabId {Overview,Graphs,Stats,Spikes,Killmap}',
        '#[derive(Clone,Copy,Debug,PartialEq,serde::Deserialize)] #[serde(rename_all="camelCase")] pub enum AvailabilityId {All,Ready,Instances,Summary}',
        'fn parse_u32(v:&serde_json::Value)->Result<u32,String>{v.as_u64().and_then(|n|u32::try_from(n).ok()).ok_or("Invalid unsigned integer".into())}',
        'fn parse_bool(v:&serde_json::Value)->Result<bool,String>{v.as_bool().ok_or("Invalid boolean".into())}',
        'fn parse_team(v:&serde_json::Value)->Result<u32,String>{let n=parse_u32(v)?;if n==100||n==200{Ok(n)}else{Err("Invalid team".into())}}',
        'fn parse_time(v:&serde_json::Value)->Result<f64,String>{v.as_f64().filter(|n|n.is_finite()&&*n>=0.0).ok_or("Invalid time".into())}',
        'fn parse_range_end(v:&serde_json::Value)->Result<f64,String>{let end=parse_time(&v["end"])?;if end>=parse_time(&v["start"])?{Ok(end)}else{Err("Invalid range".into())}}',
        "fn parse_match_id(value:&serde_json::Value)->Result<String,String>{let text=value.as_str().ok_or(\"Invalid match ID action\")?;let (platform,id)=text.split_once('_').ok_or(\"Invalid match ID action\")?;if !(2..=12).contains(&platform.len())||!(1..=20).contains(&id.len())||!platform.as_bytes()[0].is_ascii_uppercase()||!platform.bytes().all(|c|c.is_ascii_uppercase()||c.is_ascii_digit())||!id.bytes().all(|c|c.is_ascii_digit()){return Err(\"Invalid match ID action\".into())}Ok(text.into())}",
        "fn parse_interval(value:&serde_json::Value)->Result<u32,String>{let seconds=value.as_u64().or_else(||value.as_str().and_then(|s|s.parse::<u64>().ok())).ok_or(\"Invalid interval action\")?;let seconds=u32::try_from(seconds).map_err(|_|\"Invalid interval action\")?;if !INTERVALS.contains(&seconds){return Err(\"Invalid interval action\".into())}Ok(seconds)}",
    ])


def generate(spec):
    raw_spec = (HERE / "shared-ui.json").read_bytes().decode("utf-8")
    compact = json.dumps(spec, ensure_ascii=False, separators=(",", ":"))
    web = "// Generated by ui/generate.py. Edit shared-ui.json or the shared runtime source.\n(function(){\n'use strict';\nconst SPEC=" + compact + ";\n" + (HERE / "web_runtime.js").read_text(encoding="utf-8") + "\n})();\n"
    kinds = ",".join(kind[0].upper() + kind[1:] for kind in spec["resolvedPrimitives"])
    metrics = ",".join(metric[0].upper() + metric[1:] for metric in spec["metrics"])
    native = "\n".join([
        "// Generated by ui/generate.py. Edit shared-ui.json or the shared runtime source.",
        f'pub const RAW_SPEC:&str={rust_literal(raw_spec)};',
        f'pub const SPEC_FINGERPRINT:&str="{hashlib.sha256(raw_spec.encode("utf-8")).hexdigest()}";',
        f"pub const SPEC_JSON:&str=r###\"{compact}\"###;",
        f"pub const COMPONENTS_JSON:&str=r###\"{json.dumps(spec['components'],ensure_ascii=False,separators=(',',':'))}\"###;",
        f"pub const TOKENS_JSON:&str=r###\"{json.dumps(spec['tokens'],separators=(',',':'))}\"###;",
        "pub const RESOLVED_PRIMITIVES:&[&str]=&[" + ",".join(rust_literal(kind) for kind in spec["resolvedPrimitives"]) + "];",
        "pub const REQUIRED_ACTIONS:&[&str]=&[" + ",".join(rust_literal(kind) for kind in spec["actions"]) + "];",
        "pub const INTERVALS:&[u32]=&[" + ",".join(map(str, spec["intervals"])) + "];",
        f"pub const DEFAULT_INTERVAL:u32={spec['defaultInterval']};",
        '#[derive(Clone, Copy, Debug, PartialEq, serde::Deserialize)] #[serde(rename_all="camelCase")] pub enum PrimitiveKind {' + kinds + "}",
        '#[derive(Clone, Copy, Debug, PartialEq, serde::Deserialize)] #[serde(rename_all="camelCase")] pub enum MetricId {' + metrics + "}",
        "pub mod tokens {pub mod colors {" + "".join(f"pub const {identifier(key.upper())}:&str={rust_literal(value)};" for key, value in spec["tokens"]["colors"].items()) + "}",
        "".join(f"pub const FONT_{identifier(key.upper())}:&str={rust_literal(value)};" for key, value in spec["tokens"]["fonts"].items()),
        "".join(f"pub const {identifier(re.sub(r'(?<!^)(?=[A-Z])','_',key).upper())}:f64={float(value)};" for key, value in spec["tokens"]["spacing"].items()) + "}",
        rust_action_code(spec), (HERE / "native_runtime.rs").read_text(encoding="utf-8"), "",
    ])
    return {"web_ui.js": web, "native_ui.rs": native}


def run(check=False):
    outputs = generate(load_spec())
    stale = []
    for name, value in outputs.items():
        path = HERE / "generated" / name
        if check:
            if not path.exists() or path.read_bytes().decode("utf-8") != value:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value.encode("utf-8"))
    if stale:
        raise SystemExit("Shared UI generated output is stale: " + ", ".join(stale))
    print("Shared component tree: generated outputs are current" if check else "Generated web and native component contracts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    run(parser.parse_args().check)
