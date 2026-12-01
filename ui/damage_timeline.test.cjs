const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function harness(data, options, module='DamageTimeline') {
  const frames = new Map(), observers = [], listeners = new Set();
  let sequence = 0;
  class Element {
    constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.style = {setProperty(key,value){this[key]=value;}}; this.attributes = {}; this.parentNode = null; this.clientWidth = 800; this.ownText = ''; this.capture = false; this.draws = []; }
    set textContent(text) { this.ownText = String(text); this.children = []; }
    get textContent() { return this.ownText + this.children.map(child => child.textContent).join(''); }
    get isConnected() { return this === document.body || this === document.head || !!this.parentNode?.isConnected; }
    append(...children) { for (const child of children) { child.remove(); child.parentNode = this; this.children.push(child); } }
    appendChild(child) { this.append(child); return child; }
    replaceChildren(...children) { for (const child of this.children) child.parentNode = null; this.children = []; this.ownText = ''; this.append(...children); }
    remove() { if (this.parentNode) { this.parentNode.children = this.parentNode.children.filter(child => child !== this); this.parentNode = null; } }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    getAttribute(name) { return this.attributes[name]; }
    contains(node) { return this === node || this.children.some(child => child.contains(node)); }
    getBoundingClientRect() { return { left: 0, top: 0, width: this.className === 'dt-tip' ? 390 : 800, height: this.className === 'dt-tip' ? 180 : parseInt(this.style.height || '45', 10) }; }
    focus() {}
    focus() {}
    setPointerCapture() { this.capture = true; }
    hasPointerCapture() { return this.capture; }
    releasePointerCapture() { this.capture = false; }
    getContext() {
      const draws = this.draws;
      this.draws.length = 0;
      return { fillStyle: '', strokeStyle: '', scale() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {}, fill() {},
        fillText(text, x, y) { draws.push({ text, x, y }); },
        fillRect(x, y, width, height) { draws.push({ x, y, width, height, color: this.fillStyle }); },
        arc(x, y, radius) { draws.push({ x, y, radius, color: this.fillStyle }); } };
    }
  }
  const document = { body: new Element('body'), head: new Element('head'), createElement: tag => new Element(tag), getElementById: id => find(document.head, node => node.id === id) };
  function find(root, predicate) { if (predicate(root)) return root; for (const child of root.children) { const result = find(child, predicate); if (result) return result; } return null; }
  function all(root, predicate) { return [...(predicate(root) ? [root] : []), ...root.children.flatMap(child => all(child, predicate))]; }
  const window = { addEventListener: (_kind, fn) => listeners.add(fn), removeEventListener: (_kind, fn) => listeners.delete(fn) };
  const context = { document, window, SharedDOM: { loadImage(image, source) { image.src = source; } }, devicePixelRatio: 1, innerWidth: 1280, innerHeight: 900,
    requestAnimationFrame(fn) { const id = ++sequence; frames.set(id, fn); return id; }, cancelAnimationFrame(id) { frames.delete(id); },
    ResizeObserver: class { constructor(callback) { this.callback = callback; this.disconnected = false; observers.push(this); } observe() {} disconnect() { this.disconnected = true; } } };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../time_window.js'), 'utf8'), context);
  context.MatchTimeWindow=window.MatchTimeWindow;
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../damage_timeline.js'), 'utf8'), context);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../killmap.js'), 'utf8'), context);
  const root = new Element('main'); document.body.append(root);
  function flush() { let passes = 0; while (frames.size) { if (++passes > 10) throw Error('Animation loop did not settle'); const pending = [...frames.values()]; frames.clear(); for (const fn of pending) fn(); } }
  function mount(nextOptions = options) { window[module].mount(root, data, nextOptions); flush(); }
  mount();
  return { root, document, find: predicate => find(root, predicate), all: predicate => all(root, predicate), flush, mount, api: window.DamageTimeline, observers, listeners, frames,
    tip: () => find(document.body, node => node.className === 'dt-tip'),
    pointer: (x, y) => ({ clientX: x, clientY: y, pointerId: 1, preventDefault() {} }) };
}
const fixture = () => ({ duration: 120, players: [
  { id: 1, champion: 'Ahri', summoner: 'Alice#NA1', team: '100' },
  { id: 2, champion: 'Lux', summoner: 'Luna#NA1', team: '100' },
  { id: 3, champion: 'Garen', summoner: 'Gary#NA1', team: '200' }
], events: [[10,1,3,123.4,null,'attack'],[10,1,3,80,null,'spell'],[10,1,2,5,null,'unknown'],[20,2,3,70,null,'spell'],[30,3,1,90,null,'unknown'],[119,1,3,500,null,'spell']] });

function readout(h) { return h.find(node => node.className === 'dt-readout').textContent; }

test('full timeline counts every hit, separates classifications, and filters without inventing casts', () => {
  const h = harness(fixture());
  assert.equal(h.all(node => node.className === 'dt-label').length, 3);
  assert.match(readout(h), /^6 recorded damage instances/);
  assert.match(h.root.textContent, /Damage instance timeline/);
  const attack = h.all(node => node.tagName === 'INPUT' && node.type === 'checkbox')[0];
  attack.checked = false; attack.onchange(); h.flush();
  assert.match(readout(h), /^5 recorded damage instances/);
  const canvas = h.find(node => node.tagName === 'CANVAS');
  const markers = canvas.draws.filter(draw => ['#d9b866','#53d9cb','#a3a9b5'].includes(draw.color));
  const spell = markers.find(draw => draw.color === '#53d9cb' && Math.abs(draw.x - 72) < 2);
  const unknown = markers.find(draw => draw.color === '#a3a9b5' && Math.abs(draw.x - 72) < 2);
  assert.ok(spell && unknown); assert.notEqual(spell.y, unknown.y);
});

test('hover shows the real target, timestamp and amount and pointer updates coalesce', () => {
  const h = harness(fixture());
  const canvas = h.find(node => node.tagName === 'CANVAS');
  canvas.onpointermove(h.pointer(72, 41.5));
  canvas.onpointermove(h.pointer(72, 41.5));
  assert.equal(h.frames.size, 1); h.flush();
  assert.match(h.tip().textContent, /Auto-attack damage → Garen · Gary · 123 damage/);
  assert.match(h.tip().textContent, /0:10.000/);
  canvas.onpointerleave(); assert.equal(h.tip(), null);
});

test('draggable window resizes, pans live, clamps, and survives remount', () => {
  const data=fixture(),h=harness(data),zoom=h.find(node=>node.tagName==='SELECT');
  const controls=()=>({band:h.find(node=>node.className==='mtw-band'),handles:h.all(node=>node.className==='mtw-handle')});
  zoom.value='60';zoom.onchange();h.flush();assert.match(readout(h),/0:30–1:30/);
  let {band,handles}=controls();
  band.onpointerdown(h.pointer(400,0));band.onpointermove(h.pointer(600,0));
  assert.equal(h.frames.size,1);h.flush();assert.match(readout(h),/1:00–2:00/);
  band.onpointerup(h.pointer(600,0));h.flush();assert.equal(band.capture,false);
  handles[0].onpointerdown(h.pointer(400,0));handles[0].onpointermove(h.pointer(200,0));h.flush();assert.match(readout(h),/0:30–2:00/);
  handles[0].onpointerup(h.pointer(200,0));h.flush();assert.equal(zoom.value,'-1');
  handles[1].onpointerdown(h.pointer(800,0));handles[1].onpointermove(h.pointer(200,0));h.flush();assert.match(readout(h),/0:30–0:31/);
  handles[1].onpointerup(h.pointer(200,0));h.flush();
  band.onkeydown({key:'Home',preventDefault(){}});h.flush();assert.match(readout(h),/0:00–0:01/);
  band.onkeydown({key:'End',preventDefault(){}});h.flush();assert.match(readout(h),/1:59–2:00/);
  const attack=h.all(node=>node.tagName==='INPUT'&&node.type==='checkbox')[0];attack.checked=false;attack.onchange();h.flush();
  h.mount();assert.match(readout(h),/1:59–2:00/);assert.equal(h.all(node=>node.tagName==='INPUT'&&node.type==='checkbox')[0].checked,false);
  assert.equal(band.onpointerdown,null);assert.ok(h.observers[0].disconnected);assert.equal(h.listeners.size,1);
});

test('spike timeline includes only the selected player and opposing targets in the exact window', () => {
  const h = harness(fixture(), { compact: true, from: 10, until: 10.5, participantIds: [1], opponentsOnly: true });
  assert.match(readout(h), /^2 recorded damage instances/);
  assert.equal(h.all(node => node.tagName === 'SELECT').length,0);
  const canvas = h.find(node => node.tagName === 'CANVAS');
  canvas.onpointermove(h.pointer(6, 37.5));h.flush();
  assert.match(h.tip().textContent,/123 damage/);
  assert.doesNotMatch(h.tip().textContent,/Luna/);
  h.api.dispose(h.root);
  assert.equal(h.listeners.size,0);assert.equal(h.frames.size,0);assert.equal(h.tip(),null);assert.ok(h.observers.every(observer=>observer.disconnected));
});

test('real normalized cached match renders the exact event count and all players', t => {
  const folder=path.join(__dirname,'../cache/matches');
  if(!fs.existsSync(folder)){t.skip('No personal cache is bundled with source releases');return;}
  let raw;
  for(const name of fs.readdirSync(folder).filter(name=>name.endsWith('.json'))){const match=JSON.parse(fs.readFileSync(path.join(folder,name),'utf8'));if(match.damage?.events?.length){raw=match;break;}}
  if(!raw){t.skip('No decoded cached match is available');return;}
  const data={duration:raw.summary.durationSeconds,players:raw.summary.participants.map(p=>({...p,summoner:p.summonerName})),events:raw.damage.events.map(e=>[e.time,e.source,e.target,e.amount,e.kind,e.instanceKind])};
  const h=harness(data);
  assert.equal(h.all(node=>node.className==='dt-label').length,raw.summary.participants.length);
  assert.match(readout(h),new RegExp('^'+raw.damage.events.length.toLocaleString()+' recorded damage instances'));
});


test('top champion legend removes complete rows, restores them, and persists on remount', () => {
  const data=fixture(),h=harness(data);
  const toggles=()=>h.all(node=>node.tagName==='INPUT'&&String(node.getAttribute('aria-label')||'').startsWith('Show '));
  assert.equal(toggles().length,3);
  const legend=h.find(node=>node.className==='dt-champions'),grid=h.find(node=>node.className==='dt-grid');
  assert.ok(legend);assert.ok(h.root.children[0].children.indexOf(legend)<h.root.children[0].children.indexOf(grid));
  const ahri=toggles()[0];ahri.checked=false;ahri.onchange();h.flush();
  assert.match(readout(h),/^2 recorded damage instances/);
  assert.equal(h.all(node=>node.className==='dt-label').length,2);
  assert.ok(!h.all(node=>node.className==='dt-label').some(node=>node.textContent.includes('Ahri')));
  const canvas=h.find(node=>node.tagName==='CANVAS');assert.equal(canvas.style.height,'118px');canvas.onpointermove(h.pointer(138,50.5));h.flush();assert.match(h.tip().textContent,/Lux/);canvas.onpointerleave();
  h.mount();assert.equal(toggles()[0].checked,false);assert.match(readout(h),/^2 recorded damage instances/);
  toggles()[0].checked=true;toggles()[0].onchange();h.flush();assert.match(readout(h),/^6 recorded damage instances/);assert.equal(h.all(node=>node.className==='dt-label').length,3);
  for(const check of toggles()){check.checked=false;check.onchange();}h.flush();assert.match(readout(h),/^0 recorded damage instances/);assert.equal(h.all(node=>node.className==='dt-label').length,0);assert.equal(h.find(node=>node.tagName==='CANVAS').style.height,'28px');
  h.mount({compact:true,participantIds:[1],from:0,until:120,opponentsOnly:true});
  assert.equal(toggles().length,0);assert.match(readout(h),/^3 recorded damage instances/);
});

test('team legend toggles complete teams and reflects individual partial selections',()=>{
 const h=harness(fixture());
 const team=name=>h.find(n=>n.getAttribute('aria-label')==='Toggle '+name+' team');
 const champion=()=>h.all(n=>n.tagName==='INPUT'&&String(n.getAttribute('aria-label')||'').startsWith('Show '));
 assert.equal(team('Blue').checked,true);assert.equal(team('Red').checked,true);
 team('Blue').checked=false;team('Blue').onchange();h.flush();
 assert.equal(h.all(n=>n.className==='dt-label').length,1);assert.equal(champion()[0].checked,false);assert.equal(champion()[1].checked,false);assert.equal(champion()[2].checked,true);
 champion()[0].checked=true;champion()[0].onchange();h.flush();assert.equal(team('Blue').indeterminate,true);assert.equal(team('Blue').checked,false);
 team('Blue').checked=true;team('Blue').onchange();h.flush();assert.equal(team('Blue').indeterminate,false);assert.equal(h.all(n=>n.className==='dt-label').length,3);
 team('Red').checked=false;team('Red').onchange();h.flush();h.mount();assert.equal(team('Red').checked,false);assert.equal(h.all(n=>n.className==='dt-label').length,2);
});

test('Kill map shares the window component and filters locations during dragging',()=>{
 const data={...fixture(),mapId:12,positionSource:'fixture',eliminations:[{time:10,killer:1,victim:2,assists:[],position:{x:2000,y:2000}},{time:80,killer:2,victim:1,assists:[],position:{x:4000,y:4000}}]};
 const h=harness(data,undefined,'KillMap'),preset=h.all(n=>n.tagName==='SELECT')[1];
 assert.equal(h.all(n=>n.className==='km-marker'&&!n.hidden).length,2);
 preset.value='30';preset.onchange();h.flush();assert.equal(h.all(n=>n.className==='km-marker'&&!n.hidden).length,0);
 const band=h.find(n=>n.className==='mtw-band');band.onpointerdown(h.pointer(600,0));band.onpointermove(h.pointer(200,0));h.flush();assert.equal(h.all(n=>n.className==='km-marker'&&!n.hidden).length,0);
 band.onpointerup(h.pointer(200,0));h.flush();band.onkeydown({key:'Home',preventDefault(){}});h.flush();assert.equal(h.all(n=>n.className==='km-marker'&&!n.hidden).length,1);
 h.mount();assert.equal(band.onpointerdown,null);assert.equal(h.all(n=>n.className==='km-marker'&&!n.hidden).length,1);
});

test('a pending canvas paint does not overwrite a new window gesture',()=>{
 const h=harness(fixture());
 const kind=h.all(n=>n.tagName==='INPUT'&&n.type==='checkbox')[0];kind.checked=false;kind.onchange();
 const left=h.all(n=>n.className==='mtw-handle')[0];left.onkeydown({key:'ArrowRight',shiftKey:true,preventDefault(){}});
 h.flush();assert.equal(Number(left.getAttribute('aria-valuenow')),30);assert.match(readout(h),/0:30/);
});
