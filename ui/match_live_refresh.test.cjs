const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('match_controller.js','utf8').split('  let refreshing=false,pendingRevision=null;')[1].split('  if(data.revision)MatchLive.watch')[0];
test('progress only binds widget; completion updates results once without navigation',async()=>{
 let renders=0,paints=0,toasts=0,fetches=0;
 const next={matchId:'NA1_123',revision:'new',analysisReady:true,duration:120};
 const context={data:{matchId:'NA1_123',revision:'old'},analysisProgress:null,analysisReady:false,state:{tab:'stats',metric:'gold',end:100},root:{querySelector:()=>({scrollTop:345})},tabScroll:new Map(),paintAnalysisProgress:()=>paints++,indexData(){},rebuildSegments(){},rebuildPlot(){},render:()=>renders++,MatchOverview:{prepare:async()=>{}},MatchFeedback:{toast:()=>toasts++},location:{pathname:'/matches/NA1_123.html',reload(){throw Error('Must not navigate')}},fetch:async()=>{fetches++;return{ok:true,text:async()=>'<script id="dataset" type="application/json">'+JSON.stringify(next)+'</script>'}}};
 vm.createContext(context);vm.runInContext('let refreshing=false,pendingRevision=null;'+source,context);
 for(let i=0;i<10;i++)await context.receiveRevision({revision:'old',progress:{status:'analyzing',elapsedSeconds:i}});
 assert.equal(renders,0);assert.equal(fetches,0);assert.equal(paints,10);
 await context.receiveRevision({revision:'new',progress:{status:'ready'}});
 await context.receiveRevision({revision:'new',progress:{status:'ready'}});
 assert.equal(renders,1);assert.equal(fetches,1);assert.equal(toasts,1);assert.equal(context.data.revision,'new');assert.equal(context.state.tab,'stats');assert.equal(context.state.metric,'gold');assert.equal(context.tabScroll.get('stats'),345);
});
