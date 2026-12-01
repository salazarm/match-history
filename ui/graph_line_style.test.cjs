const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
class Element{
 constructor(tag){this.tagName=tag;this.children=[];this.style={};this.dataset={};this.attributes={};}
 appendChild(child){this.children.push(child);return child;}append(...children){this.children.push(...children);}replaceChildren(...children){this.children=children;}setAttribute(k,v){this.attributes[k]=String(v);}getAttribute(k){return this.attributes[k];}addEventListener(){}querySelectorAll(){return[];}
}
function render(curves,enabledIds){
 const geometry=JSON.parse(fs.readFileSync(path.join(__dirname,'shared-ui.json'),'utf8')).tokens.chart;
 const head=new Element('head'),context={document:{head,createElement:tag=>new Element(tag),createElementNS:(_,tag)=>new Element(tag),getElementById:id=>head.children.find(n=>n.id===id)},SharedUI:{axisScale:()=>({maximum:100,ticks:[0,100]}),formatAxisTick:String,renderComponent:(_n,_c,{primitives})=>primitives.plot({id:'plot',kind:'plot',style:{},geometry,dataResource:'plot'},[],()=>{},{})}};
 vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../shared_dom.js'),'utf8'),context);
 const result=context.SharedDOM.render('plot',{}, {},{resources:{plot:{rangeStart:0,rangeEnd:60,yMax:100,curves,enabledIds}}});return result.children[0].children.filter(n=>n.tagName==='path');
}
test('each player has one solid player-colored line and respects toggles',()=>{
 const curves=[{id:1,color:'#fedcba',points:[{time:0,value:0},{time:60,value:100}]},{id:2,color:'#bada55',points:[{time:0,value:0},{time:60,value:50}]}];
 const paths=render(curves,[1,2]);assert.equal(paths.length,2);
 const width=JSON.parse(fs.readFileSync(path.join(__dirname,'shared-ui.json'),'utf8')).tokens.chart.strokeWidth;
 for(let i=0;i<2;i++){assert.equal(paths[i].getAttribute('stroke'),curves[i].color);assert.equal(paths[i].getAttribute('stroke-width'),String(width));assert.equal(paths[i].getAttribute('vector-effect'),'non-scaling-stroke');}
 assert.equal(render(curves,[1]).length,1);
});
