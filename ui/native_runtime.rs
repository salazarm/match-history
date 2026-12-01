fn ui_spec() -> &'static serde_json::Value {
    static SPEC: std::sync::OnceLock<serde_json::Value> = std::sync::OnceLock::new();
    SPEC.get_or_init(|| serde_json::from_str(SPEC_JSON).expect("generated shared UI must be valid JSON"))
}

fn path_value<'a>(root: &'a serde_json::Value, path: &str, label: &str) -> Result<&'a serde_json::Value, String> {
    let mut value = root;
    for part in path.split('.') {
        value = value.get(part).ok_or_else(|| format!("Missing {label}: {path}"))?;
    }
    Ok(value)
}

fn resolve_value(value: &serde_json::Value, context: &serde_json::Value, scope: &serde_json::Map<String, serde_json::Value>) -> Result<serde_json::Value, String> {
    use serde_json::Value;
    match value {
        Value::Array(items) => items.iter().map(|item| resolve_value(item, context, scope)).collect::<Result<Vec<_>, _>>().map(Value::Array),
        Value::Object(object) if object.len() == 1 && object.contains_key("bind") => {
            let path = object["bind"].as_str().ok_or("Binding path must be a string")?;
            let first = path.split('.').next().ok_or("Empty binding")?;
            if scope.contains_key(first) {
                path_value(&Value::Object(scope.clone()), path, "binding").cloned()
            } else { path_value(context, path, "binding").cloned() }
        }
        Value::Object(object) if object.len() == 1 && object.contains_key("token") => {
            let path = object["token"].as_str().ok_or("Token path must be a string")?;
            path_value(&ui_spec()["tokens"], path, "token").cloned()
        }
        Value::Object(object) => object.iter().map(|(key, item)| Ok((key.clone(), resolve_value(item, context, scope)?))).collect::<Result<serde_json::Map<_,_>, String>>().map(Value::Object),
        _ => Ok(value.clone()),
    }
}

fn resolve_nodes(node: &serde_json::Value, context: &serde_json::Value, scope: &serde_json::Map<String, serde_json::Value>, keys: &[String]) -> Result<Vec<serde_json::Value>, String> {
    use serde_json::Value;
    let kind = node["kind"].as_str().ok_or("Node requires a primitive kind")?;
    if keys.len()>64 { return Err("Shared component nesting exceeds limit".into()); }
    if kind == "component" {
        let name=node["component"].as_str().ok_or("Component reference needs name")?;
        let target=ui_spec()["components"].get(name).ok_or("Unknown component reference")?;
        let mut path=keys.to_vec();path.push(node["id"].as_str().ok_or("Component reference needs ID")?.into());
        return resolve_nodes(target,context,scope,&path);
    }
    if kind == "conditional" {
        let enabled = resolve_value(&node["when"], context, scope)?.as_bool().ok_or("Conditional requires a boolean")?;
        return match node.get(if enabled {"then"} else {"else"}) {
            Some(chosen) => resolve_nodes(chosen, context, scope, keys),
            None => Ok(Vec::new()),
        };
    }
    if kind == "repeat" {
        let items = resolve_value(&node["items"], context, scope)?;
        let items = items.as_array().ok_or("Repeat requires an array")?;
        if items.len() > 10_000 { return Err("Repeat exceeds item limit".into()); }
        let alias = node["as"].as_str().ok_or("Repeat requires an alias")?;
        let mut output = Vec::new();
        let mut seen = std::collections::HashSet::new();
        for item in items {
            let mut local = scope.clone();
            local.insert(alias.into(), item.clone());
            let key = resolve_value(&node["key"], context, &local)?;
            let encoded = match key { Value::String(text) => text, Value::Number(number) => number.to_string(), _ => return Err("Invalid repeat key".into()) };
            if !seen.insert(encoded.clone()) { return Err("Duplicate repeat key".into()); }
            let mut path = keys.to_vec();
            path.push(format!("{}:{encoded}", node["id"].as_str().ok_or("Node requires an ID")?));
            output.extend(resolve_nodes(&node["template"], context, &local, &path)?);
        }
        return Ok(output);
    }
    if !RESOLVED_PRIMITIVES.contains(&kind) { return Err(format!("Unknown primitive {kind}")); }
    let mut output = serde_json::Map::new();
    for (key, value) in node.as_object().ok_or("Node must be an object")? {
        if key != "children" { output.insert(key.clone(), resolve_value(value, context, scope)?); }
    }
    let mut identity = keys.to_vec();
    identity.push(output["id"].as_str().ok_or("Node requires a string ID")?.to_string());
    output.insert("instanceId".into(), Value::String(identity.join("/")));
    let mut children = Vec::new();
    if let Some(items) = node.get("children") {
        for child in items.as_array().ok_or("Children must be an array")? { children.extend(resolve_nodes(child, context, scope, keys)?); }
    }
    output.insert("children".into(), Value::Array(children));
    Ok(vec![Value::Object(output)])
}

pub fn resolve_component(name: &str, context: &serde_json::Value) -> Result<serde_json::Value, String> {
    let component = ui_spec()["components"].get(name).ok_or_else(|| format!("Unknown component {name}"))?;
    let mut nodes = resolve_nodes(component, context, &serde_json::Map::new(), &[])?;
    if nodes.len() != 1 { return Err("Component requires exactly one root".into()); }
    Ok(nodes.remove(0))
}

#[derive(Clone, Debug, serde::Deserialize)]
pub struct ResolvedNode {
    pub kind: PrimitiveKind,
    pub id: String,
    #[serde(rename = "instanceId")]
    pub instance_id: String,
    #[serde(default)]
    pub style: serde_json::Value,
    #[serde(default)]
    pub children: Vec<ResolvedNode>,
    #[serde(flatten)]
    pub attributes: serde_json::Map<String, serde_json::Value>,
}

pub fn resolve_typed_component(name: &str, context: &serde_json::Value) -> Result<ResolvedNode, String> {
    serde_json::from_value(resolve_component(name, context)?).map_err(|error| error.to_string())
}

#[derive(Clone,Debug,serde::Serialize)]
pub struct AxisScale {pub maximum:f64,pub ticks:Vec<f64>}
pub fn axis_scale(value_mode:&str,y_max:f64,requested_ticks:u32,max_padding:f64)->AxisScale {
    let count=requested_ticks.clamp(1,100);
    let observed=if y_max.is_finite()&&y_max>0.0{y_max}else{0.0};
    if value_mode=="count" {
        let ceiling=observed.ceil().max(1.0);let step=(ceiling/f64::from(count)).ceil().max(1.0);
        let maximum=(ceiling/step).ceil()*step;
        return AxisScale{maximum,ticks:(0..=(maximum/step) as u32).map(|index|f64::from(index)*step).collect()};
    }
    let maximum=if observed>0.0{observed*max_padding}else{1.0};
    AxisScale{maximum,ticks:(0..=count).map(|index|f64::from(index)/f64::from(count)*maximum).collect()}
}

pub fn format_axis_tick(value:f64,value_mode:&str)->String {
    let safe=if value.is_finite()&&value>0.0{value}else{0.0};
    if value_mode!="count"&&safe>=1000.0{format!("{:.0}k",(safe/1000.0+0.5).floor())}else{format!("{:.0}",safe.floor())}
}

pub fn axis_caption(metric:&str,interval:u32)->String {
    ui_spec()["tokens"]["chart"]["axisCaptions"][metric].as_str().expect("Shared axis caption metric").replace("{interval}",&interval.to_string())
}
