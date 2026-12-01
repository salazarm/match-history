const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const all=(node,predicate)=>[...(predicate(node)?[node]:[]),...node.children.flatMap(child=>all(child,predicate))];
const find=(node,predicate)=>all(node,predicate)[0]||null;
class Element{
 constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.style={};this.attributes={};this.dataset={};this.listeners=new Map();this.parentNode=null;this.ownText='';this.className='';this.classList={add:(value)=>{this.className+=(this.className?' ':'')+value;}};}
 get childNodes(){return this.children;}
 get textContent(){return this.ownText+this.children.map(child=>child.textContent).join('');}
 set textContent(value){this.ownText=String(value);this.children=[];}
 get isConnected(){return this===document.body||this===document.head||!!this.parentNode?.isConnected;}
 append(...nodes){for(const node of nodes){node.remove();node.parentNode=this;this.children.push(node);}}
 appendChild(node){this.append(node);return node;}
 replaceChildren(...nodes){for(const child of this.children)child.parentNode=null;this.children=[];this.ownText='';this.append(...nodes);}
 remove(){if(this.parentNode){this.parentNode.children=this.parentNode.children.filter(child=>child!==this);this.parentNode=null;}}
 setAttribute(name,value){this.attributes[name]=String(value);}
 getAttribute(name){return this.attributes[name]??null;}
 removeAttribute(name){delete this.attributes[name];}
 contains(node){return this===node||this.children.some(child=>child.contains(node));}
 querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
 querySelectorAll(selector){return all(this,node=>{
  if(selector.startsWith('.'))return node.className.split(' ').includes(selector.slice(1));
  const attr=selector.match(/^\[([^=]+)="([^"]+)"\]$/);if(attr){if(attr[1].startsWith('data-'))return node.dataset[attr[1].slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]===attr[2];return node.getAttribute(attr[1])===attr[2];}
  return node.tagName===selector.toUpperCase();
 });}
 addEventListener(kind,fn){if(!this.listeners.has(kind))this.listeners.set(kind,[]);this.listeners.get(kind).push(fn);}
 trigger(kind){for(const fn of this.listeners.get(kind)||[])fn({target:this});this['on'+kind]?.({target:this});}
 focus(){document.activeElement?.trigger('blur');document.activeElement=this;this.trigger('focus');}
 click(){this.focus();this.trigger('click');}
 getBoundingClientRect(){return {left:100,top:300,bottom:325,width:310,height:this.id==='asset-tooltip'?260:25};}
 decode(){return Promise.resolve();}
}

let document;
async function render(){
 document={head:new Element('head'),body:new Element('body'),createElement:tag=>new Element(tag),createTextNode:text=>{const n=new Element('#text');n.textContent=text;return n;},getElementById:id=>find(document.head,n=>n.id===id)};
 const catalog={augments:{101:{name:'Test augment',description:'Real description',icon:'/assets/augment.svg'}}};
 const data={players:[{id:1,champion:'Ahri',summoner:'Alice#NA1',team:100},{id:2,champion:'Lux',summoner:'Bob#NA1',team:200}],matchDetails:{schema:'league-match-details/v1',players:[{id:1,augments:[101],items:[],spells:[],values:{}},{id:2,augments:[101],items:[],spells:[],values:{}}]},augmentTrackers:{players:[]},augmentDamage:{players:[{participantId:1,augments:[{augmentId:101,damage:99999,instances:4,metric:'associated'}]}]}};
 const context={document,fetch:async()=>({ok:true,json:async()=>catalog}),SharedDOM:{loadImage(){},bindTooltip(box,entry){box.tooltip=entry;}},window:{}};vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../match_overview.js'),'utf8'),context);
 const root=new Element('main');document.body.append(root);
 function mount(){context.window.MatchOverview.mount(root,data);}
 mount();await new Promise(resolve=>setImmediate(resolve));
 return{data,mount,entries:()=>all(root,n=>n.className==='mo-icon'&&n.tooltip?.name==='Test augment').map(n=>n.tooltip)};
}
test('recorded augment metrics preserve champion ownership, zeros, scope and observation time',async()=>{
 const h=await render();h.data.augmentTrackers.players=[{participantId:1,augments:[{augmentId:101,metrics:[{label:'Damage Dealt',value:3340,unit:'damage',scope:'unknown',lastObservedAt:854.456}]}]},{participantId:2,augments:[{augmentId:101,metrics:[{label:'Damage Dealt',value:0,unit:'damage',scope:'enemy-champions',lastObservedAt:100}]}]}];h.mount();
 const [a,b]=h.entries();assert.match(a.ownerLabel,/Ahri.*Alice/);assert.match(b.ownerLabel,/Lux.*Bob/);assert.equal(a.statistics[0].value,'3,340');assert.equal(b.statistics[0].value,'0');assert.match(a.statistics[0].detail,/Recorded.*14:14.*Targets not specified by Riot/);assert.match(b.statistics[0].detail,/Enemy champions/);assert.equal(a.statistics.length,1);assert.ok(!a.statistics.some(s=>s.value==='99,999'));
});
test('missing or untracked counters are hidden while available effect damage remains',async()=>{
 const h=await render();h.data.augmentTrackers.players=[{participantId:1,augments:[{augmentId:101,metrics:[{label:'Damage Dealt',value:null,unit:'damage'}],reason:'Counter absent in replay'}]},{participantId:2,augments:[{augmentId:101,status:'no-tracker',metrics:[],reason:'No damage counter is declared for this augment.'}]}];h.mount();
 const [a,b]=h.entries();assert.equal(a.statistics.length,1);assert.equal(a.statistics[0].label,'Associated effect damage');assert.equal(a.statistics[0].value,'99,999');assert.match(a.statistics[0].detail,/Reconstructed/);assert.equal(b.statistics.length,0);
 h.data.augmentTrackers=null;h.data.augmentDamage.players[0].augments[0].damage=null;h.mount();assert.ok(h.entries().every(e=>e.statistics.length===0));
});

test('recorded counter formatting preserves percentages and fractional damage without leaking metadata tags',async()=>{
 const h=await render();h.data.augmentTrackers.players=[{participantId:1,augments:[{augmentId:101,metrics:[{label:'Bonus Damage',value:1306.282470703125,unit:'damage',scope:'reported-unspecified',lastObservedAt:840},{label:'Current Critical Strike Damage',value:175,unit:'percent',decimals:0,scope:'reported-unspecified',lastObservedAt:840}]}]}];h.mount();
 const a=h.entries()[0];assert.equal(a.statistics[0].value,'1,306.28');assert.equal(a.statistics[1].value,'175%');assert.match(a.statistics[0].detail,/Targets not specified by Riot/);assert.ok(!a.statistics.some(s=>/reported-unspecified/.test(s.detail)));
});
