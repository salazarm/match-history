const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function harness(failFirst=false){
 const batches=[],reports=[];let requests=0;
 const context={window:{},SharedDOM:{async preloadImages(sources){batches.push(sources);}},AppDiagnostics:{report(error){reports.push(error.message);}},fetch:async()=>{requests++;return{ok:!(failFirst&&requests===1),status:503,json:async()=>({items:{1001:{icon:'/assets/loadouts/boots.png'}},spells:{4:{icon:'assets/loadouts/flash.png'}},augments:{99:{icon:'https://external.invalid/no.png'},100:{icon:'/assets/loadouts/augment.png'}}})};}};
 vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../match_overview.js'),'utf8'),context);
 return{api:context.window.MatchOverview,batches,reports,requests:()=>requests};
}
const fixture=()=>({players:[{champion:'Ahri'},{champion:'Lux'}],matchDetails:{players:[{items:[1001,0],spells:[4],augments:[99,100],skinId:34}]}});
test('preparation shares catalog and warms only current match bundled portraits/loadouts/metrics',async()=>{
 const h=harness();await Promise.all([h.api.prepare(fixture()),h.api.prepare(fixture())]);assert.equal(h.requests(),1);
 const paths=h.batches[0];assert.ok(paths.includes('/assets/champions/Ahri.png'));assert.ok(paths.includes('/assets/champions/Lux.png'));assert.ok(paths.includes('/assets/loadouts/boots.png'));assert.ok(paths.includes('/assets/loadouts/flash.png'));assert.ok(paths.includes('/assets/loadouts/augment.png'));assert.equal(paths.filter(p=>p.startsWith('/assets/metrics/')).length,8);assert.ok(paths.every(p=>p.startsWith('/assets/')));assert.ok(!paths.some(p=>p.includes('artwork')));
 await h.api.prepare({players:[{champion:'Garen'}]});assert.equal(h.requests(),1);assert.ok(!h.batches[2].includes('/assets/champions/Ahri.png'));
});
test('advanced details take priority and failed catalogs are logged and retried',async()=>{
 const h=harness(true),data=fixture();data.advancedStats={details:{players:[{items:[],spells:[],augments:[]}]}};
 await h.api.prepare(data);assert.equal(h.requests(),1);assert.equal(h.reports.length,1);assert.ok(!h.batches[0].includes('/assets/loadouts/boots.png'));
 await h.api.prepare(data);assert.equal(h.requests(),2);assert.equal(h.reports.length,1);assert.ok(h.batches[1].every(p=>p.startsWith('/assets/champions/')||p.startsWith('/assets/metrics/')));
});
