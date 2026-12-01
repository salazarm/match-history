/* Match state and data transforms. All screen composition belongs to shared-ui.json. */
(async () => {
  'use strict';
  let data=JSON.parse(document.getElementById('dataset').textContent);
  const root=document.getElementById('application');
  const colors=SharedUI.spec.tokens.colors;
  const players=new Map(),enabled=new Set(),series=new Map();
  const instanceKinds=['all','attack','spell','unknown'];
  const instanceLabels={all:'Damage Instances',attack:'Auto Attack Instances',spell:'Spell Effect Instances',unknown:'Unknown Damage Instances'};
  const instanceSeries=new Map(),instanceCounts={};
  function indexData(){
    players.clear();series.clear();instanceSeries.clear();
    Object.assign(instanceCounts,{all:data.events.length,attack:0,spell:0,unknown:0});
    for(const p of data.players){players.set(p.id,p);series.set(p.id,[[0,0]]);}
    for(const kind of instanceKinds)instanceSeries.set(kind,new Map(data.players.map(p=>[p.id,[[0,0]]])));
    for(const [time,source,,,,rawKind]of data.events){const kind=['attack','spell'].includes(rawKind)?rawKind:'unknown';instanceCounts[kind]++;for(const selected of ['all',kind]){const points=instanceSeries.get(selected).get(source);if(points)points.push([time,points[points.length-1][1]+1]);}}
    for(const rows of instanceSeries.values())for(const points of rows.values())points.push([data.duration,points[points.length-1][1]]);
    const palettes={'100':SharedUI.spec.tokens.palettes.blue,'200':SharedUI.spec.tokens.palettes.red};
    for(const team of ['100','200'])data.players.filter(p=>p.team===team).forEach((p,i)=>{p.color=palettes[team][i];});
    for(const [t,source,target,amount]of data.events){const s=series.get(source);if(s)s.push([t,Math.fround(s[s.length-1][1]+amount)]);}
    if(data.damageSamples?.length){for(const s of series.values())s.length=0;for(const sample of data.damageSamples)series.get(sample.participantId)?.push([sample.time,sample.cumulativeDamage]);}
    for(const s of series.values()){if(!s.length)s.push([0,0]);s.push([data.duration,s[s.length-1][1]]);}
  }
  indexData();for(const id of players.keys())enabled.add(id);
  const clock=t=>`${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,'0')}`;
  const number=n=>Math.floor(n).toLocaleString();
  const teamColor=team=>team==='100'?colors.blue:colors.red;
  const tabIds=['overview','graphs','stats','spikes','killmap','actions'];
  let analysisReady=data.analysisReady!==false;
  const initialTab=typeof location.hash==='string'?location.hash.slice(1).replace('analysis/',''):'';
  const state={tab:tabIds.includes(initialTab)?initialTab:'overview',metric:'cumulative',instanceKind:'all',interval:60,start:0,end:data.duration,showEliminations:true,hover:null,pin:null,locked:false};
  if(!analysisReady&&!['overview','stats'].includes(state.tab))state.tab='overview';
  const tabScroll=new Map();
  const refreshKey='match-refresh:'+data.matchId;
  let restoredRefresh=null;
  try{
    restoredRefresh=JSON.parse(sessionStorage.getItem(refreshKey)||'null');
    sessionStorage.removeItem(refreshKey);
    if(restoredRefresh){
      Object.assign(state,restoredRefresh.state,{hover:null,pin:null,locked:false});
      state.end=Math.min(state.end,data.duration);
      enabled.clear();for(const id of restoredRefresh.enabled)if(players.has(id))enabled.add(id);
      for(const [tab,top]of restoredRefresh.scroll)tabScroll.set(tab,top);
    }
  }catch{restoredRefresh=null;}
  function measuredPoints(id,metric){return(data.advancedStats?.snapshots||[]).flatMap(frame=>{
    const v=frame.players.find(p=>p.id===id)?.values||{};
    const amount=metric==='gold'?v.totalGold:Number.isFinite(v.minionsKilled)&&Number.isFinite(v.jungleMinionsKilled)?v.minionsKilled+v.jungleMinionsKilled:null;
    return Number.isFinite(amount)?[[frame.time,amount]]:[];
  });}
  const measuredReady=metric=>data.players.every(p=>measuredPoints(p.id,metric).length>0);
  function measuredValue(id,time){const list=measuredPoints(id,state.metric);let result=null;for(const [at,value]of list){if(at>time)break;result=value;}return result;}
  let segments=new Map(),targetSegments=new Map(),plotPacket,screenContext;
  function value(id,t){const s=series.get(id);let lo=0,hi=s.length;while(lo<hi){const mid=(lo+hi)>>1;if(s[mid][0]<=t)lo=mid+1;else hi=mid;}return s[Math.max(0,lo-1)][1];}
  function instanceValue(id,t){const points=instanceSeries.get(state.instanceKind).get(id);let lo=0,hi=points.length;while(lo<hi){const mid=(lo+hi)>>1;if(points[mid][0]<=t)lo=mid+1;else hi=mid;}return points[Math.max(0,lo-1)][1];}
  function ksValue(id,t){return(data.ks?.events||[]).filter(e=>e.killer===id&&e.time<=t&&e.classification==='ks').length;}
  function ksLabel(id,t){if(!['available','partial'].includes(data.ks?.status))return 'KS —';return `KS ${(data.ks.events||[]).some(e=>e.killer===id&&e.time<=t&&e.classification==='unknown')?'≥':''}${ksValue(id,t)}`;}
  function kda(id,t){let kills=0,deaths=0,assists=0,known=true;for(const e of data.eliminations){if(e.time>t)continue;if(e.killer===id)kills++;if(e.victim===id)deaths++;if(e.assists?.includes(id))assists++;if(!e.assists)known=false;}return `${kills}/${deaths}/${known?assists:'—'}`;}
  function rebuildSegments(){
    segments=new Map(data.players.map(p=>[p.id,[]]));
    targetSegments=new Map(data.players.map(p=>[p.id,new Map()]));
    if(data.damageSamples?.length){for(const p of data.players){const observations=series.get(p.id);let start=observations[0];for(let i=1;i<observations.length;i++){const point=observations[i];if(point[0]===start[0])continue;if(point[0]-start[0]>=state.interval||i===observations.length-1){segments.get(p.id).push({start:start[0],end:point[0],value:point[1]-start[1]});start=point;}}}}
    else{const bins=new Map(data.players.map(p=>[p.id,new Map()]));for(const [t,id,target,amount]of data.events){const bin=Math.floor(t/state.interval),map=bins.get(id);map.set(bin,(map.get(bin)||0)+amount);const byTime=targetSegments.get(id);if(!byTime.has(bin*state.interval))byTime.set(bin*state.interval,new Map());const victims=byTime.get(bin*state.interval);victims.set(target,(victims.get(target)||0)+amount);}for(const [id,binsByTime]of bins)for(let start=0;start<data.duration;start+=state.interval)segments.get(id).push({start,end:Math.min(data.duration,start+state.interval),value:binsByTime.get(Math.floor(start/state.interval))||0});}
  }
  function metricValue(id,t){if(['gold','cs'].includes(state.metric))return measuredValue(id,t);if(state.metric==='instances')return instanceValue(id,t);if(state.metric==='ks')return ksValue(id,t);if(state.metric==='interval'){const list=segments.get(id);return(list.find(s=>s.start<=t&&t<s.end)||list[list.length-1]||{value:0}).value;}return value(id,t);}
  function rebuildPlot(){
    const curves=data.players.map(p=>{let points;
      if(['gold','cs'].includes(state.metric)){points=[];const samples=measuredPoints(p.id,state.metric);for(let i=0;i<samples.length;i++){const [time,value]=samples[i];if(i)points.push({time,value:samples[i-1][1]});points.push({time,value});}}
      else if(state.metric==='interval')points=segments.get(p.id).flatMap(s=>[{time:s.start,value:s.value},{time:s.end,value:s.value}]);
      else if(state.metric==='ks'){points=[{time:0,value:0}];let count=0;for(const e of data.ks?.events||[])if(e.killer===p.id&&e.classification==='ks'){points.push({time:e.time,value:count},{time:e.time,value:++count});}points.push({time:data.duration,value:count});}
      else{points=[];let previous=0;for(const [time,value]of (state.metric==='instances'?instanceSeries.get(state.instanceKind):series).get(p.id)){points.push({time,value:previous},{time,value});previous=value;}}
      return{id:p.id,color:p.color,teamColor:teamColor(String(p.team)),points};
    });
    let yMax=1;for(const curve of curves)if(enabled.has(curve.id)){yMax=Math.max(yMax,metricValue(curve.id,state.start),metricValue(curve.id,state.end));for(const point of curve.points)if(point.time>=state.start&&point.time<=state.end)yMax=Math.max(yMax,point.value);}
    plotPacket={valueMode:['ks','instances'].includes(state.metric)?'count':'damage',curves,rangeStart:state.start,rangeEnd:state.end,yMax,enabledIds:[...enabled],showEliminations:state.showEliminations,eliminations:data.eliminations.filter(e=>enabled.has(e.killer))};
  }
  function snapshotContext(){
    const at=state.pin??state.hover,open=state.pin!==null,time=at??0;
    const people=data.players.filter(p=>enabled.has(p.id)).sort((a,b)=>value(b.id,time)-value(a.id,time)).map(p=>({id:p.id,champion:p.champion,summonerName:p.summoner,color:p.color,damageLabel:number(value(p.id,time)),kdaKsLabel:`${kda(p.id,time)} · ${ksLabel(p.id,time)}`}));
    const bucket=Math.floor((state.pin??0)/30),events=state.pin===null?[]:data.eliminations.filter(e=>enabled.has(e.killer)&&Math.floor(e.time/30)===bucket);
    return{open,timeLabel:clock(time),damageColumns:[{id:0,players:people.slice(0,Math.ceil(people.length/2))},{id:1,players:people.slice(Math.ceil(people.length/2))}],eliminationTitle:`${events.length} ${events.length===1?'ELIMINATION':'ELIMINATIONS'}`,windowLabel:`${clock(bucket*30)}–${clock(Math.min(data.duration,(bucket+1)*30))}`,eliminations:events.map((e,i)=>{const killer=players.get(e.killer),victim=players.get(e.victim);return{id:data.eliminations.indexOf(e),timeLabel:clock(e.time),killerChampion:killer?.champion||'',killerName:killer?.summoner||'',killerColor:killer?.color||teamColor(killer?.team),victimChampion:victim?.champion||'',victimName:victim?.summoner||'',victimColor:victim?.color||teamColor(victim?.team),hasContribution:!!data.ks?.events?.find(k=>k.time===e.time&&k.victim===e.victim),contributionLabel:contributionLabel(e)};})};
  }
  function contributionLabel(event){
    const entry=data.ks?.events?.find(k=>k.time===event.time&&k.victim===event.victim);
    if(!entry)return '';
    const label=entry.classification==='unknown'?'KS unclassified':entry.classification==='not-applicable'?'KS not applicable':`${entry.classification==='ks'?'KS':'No KS'} · killer ${Math.round(entry.killerShare*100)}%`;
    return label+(entry.contributions.length?' · '+entry.contributions.map(c=>`${players.get(c.participantId)?.summoner||c.participantId} ${number(c.damage)} (${Math.round(c.share*100)}%)`).join(' · '):'');
  }
  function targetBreakdown(id,t){
    if(state.metric!=='interval'||data.damageSamples?.length)return {showTargets:false,targetsLabel:''};
    const list=segments.get(id),segment=list.find(s=>s.start<=t&&t<s.end)||list[list.length-1];
    const victims=segment?targetSegments.get(id).get(segment.start):null;
    const rows=[...(victims||[])].filter(([target,amount])=>amount>0&&players.has(target)).sort((a,b)=>b[1]-a[1]);
    return{showTargets:rows.length>0,targetsLabel:'→ '+rows.map(([target,amount])=>`${players.get(target).champion} ${number(amount)}`).join(' · ')};
  }
  function hoverContext(){
    const t=state.hover??0;
    return{width:state.metric==='interval'?460:340,targetsUnavailable:state.metric==='interval'&&!!data.damageSamples?.length,open:state.hover!==null&&state.pin===null,title:state.metric==='gold'?'RECORDED GOLD':state.metric==='cs'?'RECORDED CS':state.metric==='instances'?instanceLabels[state.instanceKind].toUpperCase():state.metric==='ks'?'DETECTED KS':state.metric==='interval'?'DAMAGE PER INTERVAL':'CHAMPION DAMAGE',timeLabel:clock(t),showKda:state.metric!=='interval',players:data.players.filter(p=>enabled.has(p.id)).sort((a,b)=>metricValue(b.id,t)-metricValue(a.id,t)).map(p=>({id:p.id,label:`${p.champion} · ${p.summoner}`,color:p.color,valueLabel:state.metric==='ks'?ksLabel(p.id,t):(metricValue(p.id,t)===null?'—':number(metricValue(p.id,t))),kdaKsLabel:`${kda(p.id,t)} · ${ksLabel(p.id,t)}`,...targetBreakdown(p.id,t)}))};
  }
  function context(){
    const ksAvailable=['available','partial'].includes(data.ks?.status);
    const teams=['100','200'].map(id=>{const members=data.players.filter(p=>p.team===id),count=members.filter(p=>enabled.has(p.id)).length;return{id:Number(id),label:id==='100'?'BLUE TEAM':'RED TEAM',color:teamColor(id),checked:count===members.length,mixed:count>0&&count<members.length,killsLabel:`${members.reduce((n,p)=>n+p.kills,0)} KILLS`,participants:members.map(p=>({id:p.id,champion:p.champion,summonerName:p.summoner,color:teamColor(p.team),enabled:enabled.has(p.id),opacity:enabled.has(p.id)?1:0.35,background:p.isSelf?colors.selfBackground:colors.transparent,portraitBorderColor:p.isSelf?colors.gold:teamColor(p.team),portraitBorderWidth:p.isSelf?2:1,nameColor:p.color,fontWeight:p.isSelf?700:400,subLabel:`${kda(p.id,data.duration)} · ${ksLabel(p.id,data.duration)}`,damageLabel:number(p.decoded)}))};});
    const cards=[...(data.spikes||[])].sort((a,b)=>a.start-b.start||a.end-b.end||a.participantId-b.participantId).map((s,id)=>{const p=players.get(s.participantId),events=data.eliminations.filter(e=>s.start<=e.time&&e.time<=s.end&&(e.killer===p.id||e.assists?.includes(p.id))),kills=events.filter(e=>e.killer===p.id).length,assists=events.length-kills;return{id,participantId:p.id,champion:p.champion,summonerName:p.summoner,playerLabel:`${p.champion} · ${p.summoner}`,color:p.color,start:s.start,end:s.end,windowLabel:`${clock(s.start)}–${clock(s.end)}`,damageLabel:`${number(s.damage)} damage`,dpsLabel:`${number(s.dps)} DPS`,ratioLabel:s.ratio?`${s.ratio.toFixed(1)}× baseline`:'No damage in baseline',outcomesLabel:`${kills} ${kills===1?'kill':'kills'} · ${data.eliminations.every(e=>Array.isArray(e.assists))?assists:'—'} ${assists===1?'assist':'assists'}`,levelLabel:s.progression?.level?`Level ${s.progression.level}`:'Level unavailable',purchasesLabel:s.recentPurchases?.length?'Recent purchases: '+s.recentPurchases.map(e=>`${data.itemNames?.[String(e.itemId)]||e.itemId} (${clock(e.time)})`).join(', '):'No recent purchases observed',noOutcomes:!events.length,outcomes:events.map((e,id)=>{const victim=players.get(e.victim);return{id:data.eliminations.indexOf(e),timeLabel:clock(e.time),kindLabel:e.killer===p.id?'KILL':'ASSIST',champion:victim.champion,color:teamColor(victim.team),label:`${victim.champion} · ${victim.summoner}`};})};});
    const matched=data.players.filter(p=>Math.floor(p.decoded)===p.expected).length;
    return{...data.ui,summary:data.ui.summary||{open:false,note:'',teams:[]},historyStatus:{show:false,message:'',detail:''},applicationStatus:{show:false,message:''},hover:hoverContext(),view:{selected:true,isOverview:state.tab==='overview',isGraphs:state.tab==='graphs',isStats:state.tab==='stats',isSpikes:state.tab==='spikes',isKillmap:state.tab==='killmap',isActions:state.tab==='actions'},tabs:Object.fromEntries(tabIds.flatMap(tab=>[[tab+'Color',state.tab===tab?colors.cream:colors.gold],[tab+'Underline',state.tab===tab?1:0]])),metrics:{selected:state.metric,goldDisabled:!measuredReady('gold'),csDisabled:!measuredReady('cs'),ksDisabled:!ksAvailable,instancesDisabled:!data.events.length,instanceSelected:state.instanceKind,instanceTypesUnavailable:instanceCounts.attack+instanceCounts.spell===0,showInstanceKinds:state.metric==='instances',intervalSelected:state.interval,intervalDisabled:state.metric!=='interval',disabledIntervals:Object.fromEntries(SharedUI.spec.intervals.map(n=>[n,n<(data.sampleIntervalSeconds||0)]))},graph:{instanceQuality:(instanceCounts.attack+instanceCounts.spell===0?'Attack/spell classification unavailable for this replay. ':'')+`${number(instanceCounts.attack)} attacks · ${number(instanceCounts.spell)} spell effects · ${number(instanceCounts.unknown)} unknown. Spell effects include passives and damage ticks. Each damage event counts once.`,axisCaption:SharedUI.axisCaption(state.metric,state.interval)+(state.metric==='cumulative'&&data.damageSamples?.length?` · Recorded every ${data.sampleIntervalSeconds}s`:''),title:state.metric==='gold'?'RECORDED GOLD':state.metric==='cs'?'RECORDED CS':state.metric==='instances'?(instanceLabels[state.instanceKind]+' over Time'):state.metric==='ks'?'KS over Time':state.metric==='interval'?'Champion Damage per Interval':'Champion Damage',showEliminations:state.showEliminations,blueChecked:teams[0].checked,blueMixed:teams[0].mixed,redChecked:teams[1].checked,redMixed:teams[1].mixed,ksQuality:ksAvailable?`KS: killer dealt ≤${Math.round(data.ks.threshold*100)}% of opposing champion damage during the victim’s life.`:'KS unavailable: full-life victim damage has not been decoded.',eliminationQuality:`${data.eliminations.length} eliminations · ${data.eliminationValidation?.kdaVerified===false?'Timeline KDA differs from final summary':'all K/D totals verified'}`,quality:`${data.damageSamples?.length?Math.round(data.damageSamples.length/data.players.length)+' measured damage snapshots per player':data.events.length.toLocaleString()+' damage events'}. ${matched}/${data.players.length} damage totals verified.`,minimum:0,startMaximum:state.end-.001,endMinimum:state.start+.001,duration:data.duration,start:state.start,end:state.end,startLabel:clock(state.start),endLabel:clock(state.end)},legend:{teams},stats:{teams:teams.map(team=>({...team,participants:data.players.filter(p=>Number(p.team)===team.id).map(p=>({id:p.id,champion:p.champion,label:`${p.champion} · ${p.summoner}`,nameColor:p.isSelf?colors.cream:colors.muted,fontWeight:p.isSelf?700:400,background:p.isSelf?colors.selfBackground:colors.transparent,portraitBorderColor:p.isSelf?colors.gold:teamColor(p.team),portraitBorderWidth:p.isSelf?2:1,kdaLabel:(data.ui?.summary?.teams||[]).flatMap(t=>t.players).find(player=>player.id===p.id)?.kdaLabel||`${p.kills}/${p.deaths}/—`,ksLabel:ksLabel(p.id,data.duration).replace(/^KS /,''),kills:String(p.kills),deaths:String(p.deaths),recordedDamageLabel:number(p.expected),decodedDamageLabel:number(p.decoded)}))}))},spikes:{cards,empty:!cards.length},snapshot:snapshotContext()};
  }
  let graphWindow=null,analysisProgress=null;
  function paintAnalysisProgress(){MatchProgress.banner(root,analysisProgress);}

  function render(){
    const focusedTab=document.activeElement?.dataset?.uiNode;
    const scroll=root.querySelector('[data-ui-node="selected-scroll"]'),top=scroll?.scrollTop||0;
    screenContext=context();
    const nextApplication=SharedDOM.render('Application',screenContext,actions,{resources:{activePlot:plotPacket}});
    const previousHeader=root.querySelector('[data-ui-node="header"]');
    const nextHeader=nextApplication.querySelector('[data-ui-node="header"]');
    if(previousHeader&&nextHeader){previousHeader.remove();nextHeader.replaceWith(previousHeader);}
    graphWindow?.dispose();graphWindow=null;
    MatchTimeWindow.dispose(root);
    globalThis.DamageTimeline?.dispose(root);
    SharedDOM.dispose(root);
    root.replaceChildren(nextApplication);
    const tabs=root.querySelector('[data-ui-node="tabs"]');
    if(tabs){
      tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Match analysis');
      const buttons=[...tabs.querySelectorAll('button')];
      for(const [index,button]of buttons.entries()){
        const id=button.dataset.uiNode.slice(4);button.disabled=!analysisReady&&!['overview','stats'].includes(id);button.id='analysis-tab-'+id;
        button.setAttribute('role','tab');button.setAttribute('aria-selected',String(state.tab===id));
        button.setAttribute('aria-controls','analysis-panel');button.tabIndex=state.tab===id?0:-1;
        button.addEventListener('keydown',event=>{
          const destination=event.key==='ArrowRight'?(index+1)%buttons.length:event.key==='ArrowLeft'?(index+buttons.length-1)%buttons.length:event.key==='Home'?0:event.key==='End'?buttons.length-1:null;
          if(destination!==null){event.preventDefault();buttons[destination].focus();}
        });
      }
      const panel=root.querySelector('[data-ui-node="selected-scroll"]');
      if(panel){panel.id='analysis-panel';panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby','analysis-tab-'+state.tab);panel.tabIndex=0;}
    }
    const next=root.querySelector('[data-ui-node="selected-scroll"]');if(next)next.scrollTop=tabScroll.get(state.tab)||0;
    paintAnalysisProgress();
    const overview=root.querySelector('[data-ui-node="match-overview-mount"]');
    if(overview)MatchOverview.mount(overview,data,{
      ...(analysisReady?{inspectPlayer:({id})=>{enabled.clear();enabled.add(id);actions.selectTab({value:'graphs'});}}:/^[A-Z0-9]+_[0-9]+$/.test(data.matchId||'')?{requestAnalysis:async()=>{
        const button=overview.querySelector('.mo-header button:last-child');if(button){button.disabled=true;button.textContent='Queuing…';}
        try{const response=await fetch(`/api/matches/${encodeURIComponent(data.matchId)}/analyze`,{method:'POST'});const result=await response.json();if(!response.ok)throw Error(result.error||'Could not queue analysis');if(button)button.textContent='Queued · see progress in History';}
        catch(error){globalThis.AppDiagnostics?.report(error,{phase:'request-analysis'});if(button){button.disabled=false;button.textContent=error.message+' · Retry';}}
      }}:{})
    });
    const graphWindowMount=root.querySelector('[data-ui-node="graph-window-mount"]');
    if(graphWindowMount)graphWindow=MatchTimeWindow.mount(graphWindowMount,{duration:data.duration,from:state.start,until:state.end,label:'Graph time window',onChange:(from,until)=>{
      state.start=from;state.end=until;state.hover=null;state.pin=null;state.locked=false;rebuildPlot();
      const previous=root.querySelector('[data-ui-node="damage-plot"]');
      if(previous){SharedDOM.dispose(previous);previous.replaceWith(SharedDOM.render('DamagePlot',context(),actions,{resources:{activePlot:plotPacket}}));}
      renderSnapshot();
    }});
    const map=root.querySelector('[data-ui-node="killmap-mount"]');if(map)KillMap.mount(map,data);
    const stats=root.querySelector('[data-ui-node="stats-explorer-mount"]');if(stats)StatsExplorer.mount(stats,data);
    const timeline=root.querySelector('[data-ui-node="damage-timeline-mount"]');if(timeline)DamageTimeline.mount(timeline,data);
    const spikeTimelines=[...root.querySelectorAll('[data-ui-node="spike-timeline-mount"]')];
    for(const [index,target] of spikeTimelines.entries()){
      const card=screenContext.spikes.cards[index];
      if(card)DamageTimeline.mount(target,data,{from:card.start,until:card.end,participantIds:[card.participantId],compact:true,opponentsOnly:true});
    }
    if(focusedTab?.startsWith('tab-'))root.querySelector('[data-ui-node="'+focusedTab+'"]')?.focus();
  }
  function renderSnapshot(){
    const stack=root.querySelector('[data-ui-node="plot-stack"]');if(!stack)return;
    const snapshot=SharedDOM.render('SnapshotDialog',{snapshot:snapshotContext()},actions);
    const hover=SharedDOM.render('HoverReadout',{hover:hoverContext()},actions);
    const oldSnapshot=stack.querySelector('[data-ui-node="snapshot-overlay"]');
    const oldHover=stack.querySelector('[data-ui-node="hover-readout"]');
    if(oldSnapshot)oldSnapshot.replaceWith(snapshot);else stack.append(snapshot);
    if(oldHover)oldHover.replaceWith(hover);else stack.append(hover);
  }

  function update(){state.hover=null;state.pin=null;state.locked=false;rebuildPlot();render();}
  const actions={
    navigateHistory:()=>{location.href='../history.html';},
    selectInstanceKind:a=>{if(!instanceKinds.includes(a.value))throw Error('Invalid instance kind');state.instanceKind=a.value;update();},
    selectMetric:a=>{if(['gold','cs'].includes(a.value)&&!measuredReady(a.value))return;state.metric=a.value;update();},setInterval:a=>{state.interval=a.value;rebuildSegments();update();},
    selectTab:a=>{if(!tabIds.includes(a.value)||(!analysisReady&&!['overview','stats'].includes(a.value)))return;tabScroll.set(state.tab,root.querySelector('[data-ui-node="selected-scroll"]')?.scrollTop||0);state.tab=a.value;if(typeof history!=='undefined'&&history.replaceState)history.replaceState(null,'','#'+state.tab);MatchMotion.change(update);},
    toggleParticipant:a=>{a.value.enabled?enabled.add(a.value.participantId):enabled.delete(a.value.participantId);update();},
    toggleTeam:a=>{for(const p of data.players)if(Number(p.team)===a.value.teamId)a.value.enabled?enabled.add(p.id):enabled.delete(p.id);update();},
    toggleEliminations:a=>{state.showEliminations=a.value;update();},
    setRangeStart:a=>{state.start=Math.max(0,Math.min(state.end-.001,a.value));update();},setRangeEnd:a=>{state.end=Math.min(data.duration,Math.max(state.start+.001,a.value));update();},
    resetRange:()=>{state.start=0;state.end=data.duration;update();},
    inspectSpike:a=>{enabled.clear();enabled.add(a.value.participantId);state.start=Math.max(0,a.value.start-45);state.end=Math.min(data.duration,a.value.end+45);state.tab='graphs';state.metric='interval';state.interval=Math.max(5,data.sampleIntervalSeconds||0);rebuildSegments();update();},
    hoverPlot:a=>{if(state.pin!==null)return;state.hover=a.value;renderSnapshot();},pinSnapshot:a=>{if(state.locked)return;state.pin=a.value;state.hover=null;renderSnapshot();},lockSnapshot:a=>{state.pin=a.value;state.locked=true;state.hover=null;renderSnapshot();},closeDialog:()=>{state.hover=null;state.pin=null;state.locked=false;renderSnapshot();}
  };
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&(state.pin!==null||state.hover!==null)){event.preventDefault();actions.closeDialog();}});
  rebuildSegments();rebuildPlot();
  render();
  MatchOverview.prepare(data).catch(error=>globalThis.AppDiagnostics?.report(error,{phase:'preload-match-assets'}));
  document.getElementById('match-load-status')?.remove?.();
  if(restoredRefresh)MatchFeedback.toast('Analysis updated · You’re viewing the latest results');
  let refreshing=false,pendingRevision=null;
  async function receiveRevision(latest){
    analysisProgress=latest.progress;paintAnalysisProgress();
    if(!latest.revision||latest.revision===data.revision)return;
    pendingRevision=latest.revision;
    if(refreshing)return;
    refreshing=true;
    try{
      while(pendingRevision&&pendingRevision!==data.revision){
        pendingRevision=null;
        const response=await fetch(location.pathname,{cache:'no-store'});if(!response.ok)throw Error('Could not load updated analysis');
        const html=await response.text(),match=html.match(/<script id="dataset" type="application\/json">([\s\S]*?)<\/script>/);
        if(!match)throw Error('Updated analysis is missing its dataset');
        const next=JSON.parse(match[1]);if(next.matchId!==data.matchId)throw Error('Updated analysis has the wrong match');
        if(next.revision===data.revision)break;
        tabScroll.set(state.tab,root.querySelector('[data-ui-node="selected-scroll"]')?.scrollTop||0);
        data=next;analysisReady=data.analysisReady!==false;indexData();
        state.end=Math.min(state.end,data.duration);rebuildSegments();rebuildPlot();render();
        MatchOverview.prepare(data).catch(error=>globalThis.AppDiagnostics?.report(error,{phase:'preload-match-assets'}));
        MatchFeedback.toast('Analysis updated · You’re viewing the latest results');
      }
    }catch(error){globalThis.AppDiagnostics?.report(error,{phase:'apply-analysis-update'});}
    finally{refreshing=false;}
  }
  if(data.revision)MatchLive.watch(`/api/matches/${encodeURIComponent(data.matchId)}/events`,receiveRevision);
})();
