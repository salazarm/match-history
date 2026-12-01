function pathValue(root, path, label) {
  let value = root;
  for (const part of path.split('.')) {
    if (value === null || typeof value !== 'object' || !Object.prototype.hasOwnProperty.call(value, part)) {
      throw new Error(`Missing ${label}: ${path}`);
    }
    value = value[part];
  }
  return value;
}

function resolveValue(value, context, scope) {
  if (Array.isArray(value)) return value.map(item => resolveValue(item, context, scope));
  if (value === null || typeof value !== 'object') return value;
  const keys = Object.keys(value);
  if (keys.length === 1 && keys[0] === 'bind') {
    const first = value.bind.split('.')[0];
    return pathValue(Object.prototype.hasOwnProperty.call(scope, first) ? scope : context, value.bind, 'binding');
  }
  if (keys.length === 1 && keys[0] === 'token') return pathValue(SPEC.tokens, value.token, 'token');
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, resolveValue(item, context, scope)]));
}

function resolveNodes(node, context, scope = {}, keyPath = []) {
  if (keyPath.length > 64) throw new Error('Shared component nesting exceeds limit');
  if (node.kind === 'component') {
    const target = SPEC.components[node.component];
    if (!target) throw new Error('Unknown shared component reference');
    return resolveNodes(target, context, scope, [...keyPath, node.id]);
  }
  if (node.kind === 'conditional') {
    const condition = resolveValue(node.when, context, scope);
    if (typeof condition !== 'boolean') throw new Error(`Conditional ${node.id} requires a boolean`);
    const chosen = condition ? node.then : node.else;
    return chosen ? resolveNodes(chosen, context, scope, keyPath) : [];
  }
  if (node.kind === 'repeat') {
    const items = resolveValue(node.items, context, scope);
    if (!Array.isArray(items) || items.length > 10000) throw new Error(`Invalid repeat ${node.id}`);
    const seen = new Set();
    return items.flatMap(item => {
      const local = {...scope, [node.as]: item};
      const key = resolveValue(node.key, context, local);
      if (!['string', 'number'].includes(typeof key)) throw new Error(`Invalid repeat key ${node.id}`);
      const encoded = String(key);
      if (seen.has(encoded)) throw new Error(`Duplicate repeat key ${node.id}`);
      seen.add(encoded);
      return resolveNodes(node.template, context, local, [...keyPath, `${node.id}:${encoded}`]);
    });
  }
  if (!SPEC.resolvedPrimitives.includes(node.kind)) throw new Error(`Unknown primitive ${node.kind}`);
  const output = {};
  for (const [key, value] of Object.entries(node)) {
    if (key !== 'children') output[key] = resolveValue(value, context, scope);
  }
  output.instanceId = [...keyPath, output.id].join('/');
  output.children = (node.children || []).flatMap(child => resolveNodes(child, context, scope, keyPath));
  return [output];
}

function resolveComponent(name, context) {
  if (!Object.prototype.hasOwnProperty.call(SPEC.components, name)) throw new Error(`Unknown component ${name}`);
  const nodes = resolveNodes(SPEC.components[name], context);
  if (nodes.length !== 1) throw new Error(`Component ${name} requires one root`);
  return nodes[0];
}

function validateAction(action) {
  if (!action || typeof action.type !== 'string' || !Object.prototype.hasOwnProperty.call(SPEC.actions, action.type)) throw new Error('Unknown UI action');
  const kind = SPEC.actions[action.type].valueType;
  if (kind === 'none') return {type: action.type};
  if (kind === 'matchId') {
    if (typeof action.value !== 'string' || !/^[A-Z][A-Z0-9]{1,11}_[0-9]{1,20}$/.test(action.value)) throw new Error('Invalid match ID action');
  } else if (kind === 'metric') {
    if (!SPEC.metrics.includes(action.value)) throw new Error('Invalid metric action');
  } else if (kind === 'interval') {
    if (typeof action.value !== 'number' && (typeof action.value !== 'string' || !/^[0-9]+$/.test(action.value))) throw new Error('Invalid interval action');
    const seconds = Number(action.value);
    if (!Number.isInteger(seconds) || !SPEC.intervals.includes(seconds)) throw new Error('Invalid interval action');
    return {type: action.type, value: seconds};
  } else if (kind === 'tab' || kind === 'availability') {
    if (!(kind === 'tab' ? ['overview','graphs','stats','spikes','killmap','actions'] : ['all','ready','instances','summary']).includes(action.value)) throw new Error('Invalid enumeration action');
  } else if (kind === 'text') {
    if (typeof action.value !== 'string') throw new Error('Invalid text action');
  } else if (kind === 'bool') {
    if (typeof action.value !== 'boolean') throw new Error('Invalid boolean action');
  } else if (kind === 'page' || kind === 'id') {
    if (!uint(action.value)) throw new Error('Invalid unsigned integer action');
  } else if (kind === 'time' || kind === 'optionalTime') {
    if (!(kind === 'optionalTime' && action.value === null) && !time(action.value)) throw new Error('Invalid time action');
  } else if (kind === 'participantToggle' || kind === 'teamToggle') {
    const value = action.value;
    if (!value || typeof value.enabled !== 'boolean' || (kind === 'participantToggle' ? !uint(value.participantId) : ![100,200].includes(value.teamId))) throw new Error('Invalid toggle action');
  } else if (kind === 'spike') {
    const value = action.value;
    if (!value || !uint(value.participantId) || !time(value.start) || !time(value.end) || value.end < value.start) throw new Error('Invalid spike action');
  } else throw new Error('Unknown action payload type');
  return {type: action.type, value: action.value};
}

function uint(value) { return Number.isInteger(value) && value >= 0 && value <= 4294967295; }
function time(value) { return typeof value === 'number' && Number.isFinite(value) && value >= 0; }

function axisScale(valueMode, yMax, requestedTicks, maxPadding) {
  const count=Math.max(1,Math.min(100,Math.floor(requestedTicks))),observed=Number.isFinite(yMax)&&yMax>0?yMax:0;
  if(valueMode==='count'){
    const ceiling=Math.max(1,Math.ceil(observed)),step=Math.max(1,Math.ceil(ceiling/count));
    const maximum=Math.ceil(ceiling/step)*step;
    return {maximum,ticks:Array.from({length:maximum/step+1},(_,index)=>index*step)};
  }
  const maximum=observed>0?observed*maxPadding:1;
  return {maximum,ticks:Array.from({length:count+1},(_,index)=>index/count*maximum)};
}

function formatAxisTick(value, valueMode) {
  const safe=Number.isFinite(value)&&value>0?value:0;
  return valueMode!=='count'&&safe>=1000?`${Math.floor(safe/1000+0.5)}k`:String(Math.floor(safe));
}

function axisCaption(metric, interval) {
  const template=SPEC.tokens.chart.axisCaptions?.[metric];
  if(typeof template!=='string')throw new Error(`Unknown axis caption metric ${metric}`);
  return template.replaceAll('{interval}',String(interval));
}

function assertAdapter(adapter, tree = null) {
  const requiredKinds = new Set(), requiredActions = new Set();
  function visit(node) {
    requiredKinds.add(node.kind);
    if (node.action) requiredActions.add(node.action.type);
    for (const action of Object.values(node.events || {})) requiredActions.add(action.type);
    for (const child of node.children || []) visit(child);
  }
  if (tree) visit(tree);
  else {
    SPEC.resolvedPrimitives.forEach(kind => requiredKinds.add(kind));
    Object.keys(SPEC.actions).forEach(action => requiredActions.add(action));
  }
  for (const kind of requiredKinds) if (typeof adapter.primitives?.[kind] !== 'function') throw new Error(`Adapter lacks primitive ${kind}`);
  for (const action of requiredActions) if (typeof adapter.actions?.[action] !== 'function') throw new Error(`Adapter lacks action ${action}`);
}

function renderComponent(name, context, adapter) {
  const tree = resolveComponent(name, context);
  assertAdapter(adapter, tree);
  function render(node) {
    const children = node.children.map(render);
    const dispatchAction = (definition, selection) => {
      if (node.disabled === true) return;
      const choice = node.options?.find(option => String(option.value) === String(selection));
      if (choice?.disabled === true) return;
      let value = definition?.value;
      if (definition?.valueFrom) value = definition.valueField ? {...value, [definition.valueField]: selection} : selection;
      const action = validateAction({...definition, value});
      return adapter.actions[action.type](action);
    };
    const events = Object.fromEntries(Object.entries(node.events || {}).map(([name,definition])=>[name,selection=>dispatchAction(definition,selection)]));
    const element = adapter.primitives[node.kind](node, children, node.action ? selection=>dispatchAction(node.action,selection) : null, events);
    if (element === null || element === undefined) throw new Error(`Adapter did not render ${node.instanceId}`);
    return element;
  }
  return render(tree);
}

const API = Object.freeze({spec: SPEC, resolveComponent, validateAction, assertAdapter, renderComponent, axisScale, formatAxisTick, axisCaption});
if (typeof module !== 'undefined' && module.exports) module.exports = API;
if (typeof globalThis !== 'undefined') globalThis.SharedUI = API;
