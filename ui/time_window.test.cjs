const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function fixture(){
 const frames=new Map();let sequence=0;
 class Element{constructor(tag){this.tagName=tag;this.children=[];this.style={};this.attributes={};this.capture=false;}append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=[...nodes];}setAttribute(k,v){this.attributes[k]=String(v);}getBoundingClientRect(){return{width:800};}focus(){}setPointerCapture(){this.capture=true;}hasPointerCapture(){return this.capture;}releasePointerCapture(){this.capture=false;}}
 const document={head:new Element('head'),createElement:t=>new Element(t),getElementById:id=>document.head.children.find(e=>e.id===id)};
 const context={document,window:{},requestAnimationFrame:fn=>{frames.set(++sequence,fn);return sequence;},cancelAnimationFrame:id=>frames.delete(id)};vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../time_window.js'),'utf8'),context);
 const target=new Element('main'),changes=[],api=context.window.MatchTimeWindow.mount(target,{duration:120,from:30,until:90,label:'Test window',onChange:(...range)=>changes.push(range)});
 const root=target.children.at(-1),rail=root.children[1],[band,left,right]=rail.children;
 return{api,target,changes,frames,band,left,right,context,flush(){const pending=[...frames.values()];frames.clear();pending.forEach(fn=>fn());},pointer:x=>({clientX:x,pointerId:1,preventDefault(){}})};
}
test('shared rail pans a fixed width and emits latest range only once each frame',()=>{
 const h=fixture();h.band.onpointerdown(h.pointer(0));h.band.onpointermove(h.pointer(100));h.band.onpointermove(h.pointer(200));assert.equal(h.frames.size,1);assert.equal(h.changes.length,0);h.flush();assert.deepEqual(h.changes,[[60,120]]);h.band.onpointerup(h.pointer(200));assert.equal(h.band.capture,false);
});
test('handles resize without crossing; keyboard and silent external ranges stay bounded',()=>{
 const h=fixture();h.left.onpointerdown(h.pointer(0));h.left.onpointermove(h.pointer(800));h.flush();assert.deepEqual(h.changes.at(-1),[89,90]);h.left.onpointerup(h.pointer(800));h.flush();
 h.api.setRange(20,40);assert.equal(h.frames.size,0);const count=h.changes.length;h.flush();assert.equal(h.changes.length,count);
 h.right.onkeydown({key:'End',preventDefault(){}});h.flush();assert.deepEqual(h.changes.at(-1),[20,120]);h.band.onkeydown({key:'Home',preventDefault(){}});h.flush();assert.deepEqual(h.changes.at(-1),[0,100]);h.left.onkeydown({key:'ArrowRight',shiftKey:true,preventDefault(){}});h.flush();assert.deepEqual(h.changes.at(-1),[30,100]);assert.equal(h.right.attributes['aria-valuetext'],'1:40');
});
test('dispose cancels queued callbacks and handlers; repeated mount replaces previous owner',()=>{
 const h=fixture();h.band.onkeydown({key:'ArrowRight',preventDefault(){}});h.api.dispose();assert.equal(h.frames.size,0);assert.equal(h.band.onpointerdown,null);h.flush();assert.equal(h.changes.length,0);
 const api=h.context.window.MatchTimeWindow.mount(h.target,{duration:120,from:0,until:120});api.dispose();
});
test('disposing a parent root cancels nested pending changes without affecting other roots',()=>{
 const h=fixture(),other=fixture();h.band.onkeydown({key:'ArrowRight',preventDefault(){}});
 const parent={contains:node=>node===h.target};h.context.window.MatchTimeWindow.dispose(parent);assert.equal(h.frames.size,0);assert.equal(h.band.onkeydown,null);h.flush();assert.equal(h.changes.length,0);
 other.band.onkeydown({key:'ArrowRight',preventDefault(){}});other.flush();assert.equal(other.changes.length,1);other.api.dispose();
});
