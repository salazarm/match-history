/* Reconstruct time-indexed statistics from replay evidence, without interpolating counters. */
(() => {
  'use strict';
  const states=new WeakMap();
  const clock=t=>`${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,'0')}`;
  const number=n=>Math.floor(n).toLocaleString();
  const last=(points,time)=>{let lo=0,hi=points.length;while(lo<hi){const mid=(lo+hi)>>1;if(points[mid].time<=time)lo=mid+1;else hi=mid;}return points[Math.max(0,lo-1)];};
  const groups=[
    ['Combat',[
      ['Kills','kills',null,'kills'],['Deaths','deaths',null,'deaths'],['Assists','assists',null,'assists'],['KDA ratio',null,null,'kda','ratio'],['Kill participation',null,null,'participation','percent'],
      ['Largest killing spree','largestKillingSpree',null,'largestSpree'],['Killing sprees','killingSprees',null,'sprees'],['Largest multi-kill','largestMultiKill'],['Double kills','doubleKills'],['Triple kills','tripleKills'],['Quadra kills','quadraKills'],['Penta kills','pentaKills'],
      ['First blood kill','firstBloodKill',null,'firstBlood','bool'],['First blood assist','firstBloodAssist',null,'firstBloodAssist','bool'],['Crowd control score','totalTimeCCDealt','totalTimeCCDealt'],['Time crowd-controlling champions','timeCCingOthers',null,null,'seconds'],['Time spent dead','totalTimeSpentDead',null,null,'seconds'],['Longest time alive','longestTimeSpentLiving',null,null,'seconds']]],
    ['Damage dealt',[
      ['Damage to champions','totalDamageDealtToChampions','totalDamageDoneToChampions','out'],['Physical damage to champions','physicalDamageDealtToChampions','physicalDamageDoneToChampions'],['Magic damage to champions','magicDamageDealtToChampions','magicDamageDoneToChampions'],['True damage to champions','trueDamageDealtToChampions','trueDamageDoneToChampions'],
      ['Champion damage / minute',null,null,'dpm'],['Share of team champion damage',null,null,'damageShare','percent'],['Total damage dealt','totalDamageDealt','totalDamageDone'],['Physical damage dealt','physicalDamageDealt','physicalDamageDone'],['Magic damage dealt','magicDamageDealt','magicDamageDone'],['True damage dealt','trueDamageDealt','trueDamageDone'],['Largest critical strike','largestCriticalStrike'],['Damage to turrets','damageDealtToTurrets'],['Damage to buildings','damageDealtToBuildings'],['Damage to objectives','damageDealtToObjectives']]],
    ['Damage taken & recovery',[
      ['Damage taken from champions',null,null,'incoming'],['Total damage taken','totalDamageTaken','totalDamageTaken'],['Physical damage taken','physicalDamageTaken','physicalDamageTaken'],['Magic damage taken','magicDamageTaken','magicDamageTaken'],['True damage taken','trueDamageTaken','trueDamageTaken'],['Damage self-mitigated','damageSelfMitigated'],['Healing done','totalHeal'],['Healing on teammates','totalHealsOnTeammates'],['Damage shielded on teammates','totalDamageShieldedOnTeammates'],['Units healed','totalUnitsHealed']]],
    ['Vision',[
      ['Vision score','visionScore'],['Wards placed','wardsPlaced'],['Wards destroyed','wardsKilled'],['Control wards purchased','visionWardsBoughtInGame'],['Control wards placed','detectorWardsPlaced'],['Sight wards purchased','sightWardsBoughtInGame']]],
    ['Income & objectives',[
      ['Gold earned','goldEarned','totalGold'],['Gold spent','goldSpent'],['Unspent gold',null,'currentGold'],['Gold / minute',null,null,'gpm'],['Minions killed','totalMinionsKilled','minionsKilled'],['Neutral minions killed','neutralMinionsKilled','jungleMinionsKilled'],['Allied jungle minions killed','totalAllyJungleMinionsKilled'],['Enemy jungle minions killed','totalEnemyJungleMinionsKilled'],['CS / minute',null,null,'cspm','ratio'],['Items purchased','itemsPurchased'],['Consumables purchased','consumablesPurchased'],['Turrets destroyed','turretKills'],['Turret takedowns','turretTakedowns'],['Inhibitors destroyed','inhibitorKills'],['Inhibitor takedowns','inhibitorTakedowns'],['Dragons killed','dragonKills'],['Barons killed','baronKills'],['Objectives stolen','objectivesStolen'],['Objective-steal assists','objectivesStolenAssists']]],
    ['Champion attributes',[
      ['Level','champLevel','level','level'],['Experience','champExperience','xp'],['Attack damage',null,'attackDamage'],['Ability power',null,'abilityPower'],['Armor',null,'armor'],['Magic resistance',null,'magicResist'],['Ability haste',null,'abilityHaste'],['Movement speed',null,'movementSpeed'],['Health',null,'health'],['Maximum health',null,'healthMax'],['Resource',null,'power'],['Maximum resource',null,'powerMax']]],
    ['Replay extras',[
      ['Champion damage instances',null,null,'instances'],['Auto-attack damage instances',null,null,'attacks'],['Spell-effect damage instances',null,null,'spells'],['Unclassified damage instances',null,null,'unknown'],['Auto-attack champion damage',null,null,'attackDamage'],['Spell-effect champion damage',null,null,'spellDamage'],['Unclassified champion damage',null,null,'unknownDamage'],['Largest champion damage instance',null,null,'largestHit'],['Recorded item purchases',null,null,'purchases'],['Detected KS',null,null,'ks'],['Q casts','spell1Casts'],['W casts','spell2Casts'],['E casts','spell3Casts'],['R casts','spell4Casts'],['Summoner spell 1 casts','summoner1Casts'],['Summoner spell 2 casts','summoner2Casts']]]
  ];
  function createModel(data){
    const ids=new Set(data.players.map(p=>p.id)),damage=new Map(),combat=new Map(),levels=new Map(),purchases=new Map();
    const assistsKnown=data.eliminations.every(e=>Array.isArray(e.assists));
    const haveCombat=data.eliminations.length>0||data.players.every(p=>p.kills===0);
    const haveDamage=data.events.length>0;
    for(const p of data.players){
      damage.set(p.id,[{time:0,out:0,incoming:0,instances:0,attacks:0,spells:0,unknown:0,attackDamage:0,spellDamage:0,unknownDamage:0,largestHit:0}]);
      combat.set(p.id,[{time:0,kills:0,deaths:0,assists:0,spree:0,largestSpree:0,sprees:0,firstBlood:0,firstBloodAssist:0}]);
      levels.set(p.id,[{time:0,value:null}]);purchases.set(p.id,[{time:0,value:0}]);
    }
    function push(map,id,time,change){if(!map.has(id))return;const list=map.get(id),next={...list[list.length-1],time};change(next);list.push(next);}
    for(const [time,source,target,amount,,kind]of [...data.events].sort((a,b)=>a[0]-b[0])){
      if(!ids.has(source)||!ids.has(target))continue;
      push(damage,source,time,p=>{p.out=Math.fround(p.out+amount);p.instances++;p.largestHit=Math.max(p.largestHit,amount);const key=kind==='attack'?'attacks':kind==='spell'?'spells':'unknown';p[key]++;const value=key==='attacks'?'attackDamage':key==='spells'?'spellDamage':'unknownDamage';p[value]+=amount;});
      push(damage,target,time,p=>{p.incoming+=amount;});
    }
    let firstBlood=true;
    for(const e of [...data.eliminations].sort((a,b)=>a.time-b.time)){
      const first=firstBlood&&ids.has(e.killer);
      push(combat,e.killer,e.time,p=>{p.kills++;p.spree++;p.largestSpree=Math.max(p.largestSpree,p.spree);if(p.spree===3)p.sprees++;if(first)p.firstBlood=1;});
      push(combat,e.victim,e.time,p=>{p.deaths++;p.spree=0;});
      for(const id of e.assists||[])push(combat,id,e.time,p=>{p.assists++;if(first)p.firstBloodAssist=1;});
      if(first)firstBlood=false;
    }
    for(const e of [...(data.progression?.events||[])].sort((a,b)=>a.time-b.time))if(Number.isFinite(e.level))push(levels,e.participantId,e.time,p=>{p.value=e.level;});
    for(const e of [...(data.progression?.purchases||[])].sort((a,b)=>a.time-b.time))push(purchases,e.participantId,e.time,p=>{p.value++;});
    const model={window(from,until,extra){
      const finish=model.at(until,extra);
      if(from<=0)return finish;
      const start=model.at(Math.max(0,from-.000001),extra),span=until-from;
      const attributes=new Set(groups.find(g=>g[0]==='Champion attributes')[1]);
      const maxima=new Set(['largestKillingSpree','largestMultiKill','largestCriticalStrike','longestTimeSpentLiving','totalUnitsHealed']);
      const delta=(p,d)=>{const a=finish.get(p,d).value,b=start.get(p,d).value;return Number.isFinite(a)&&Number.isFinite(b)?a-b:null;};
      const definition=key=>groups.flatMap(g=>g[1]).find(d=>d[1]===key||d[3]===key);
      const count=(p,key)=>delta(p,definition(key));
      return {...finish,get(player,d){
        const key=d[3],format=d[4];
        if(attributes.has(d)||d[2]==='currentGold')return finish.get(player,d);
        let value=null,source=`Counters within ${clock(from)}–${clock(until)}`;
        if(maxima.has(d[1])||key==='largestSpree')source='Unavailable for a partial window: whole-match maximum or distinct-unit count';
        else if(key==='largestHit')value=data.events.length?Math.max(0,...data.events.filter(e=>e[0]>=from&&e[0]<=until&&e[1]===player.id).map(e=>e[3])):null;
        else if(key==='kda'){const a=count(player,'kills'),b=count(player,'deaths'),c=count(player,'assists');if([a,b,c].every(Number.isFinite))value=(a+c)/Math.max(1,b);}
        else if(key==='participation'||key==='damageShare'){
          const totalKey=key==='participation'?'kills':'out',team=data.players.filter(p=>p.team===player.team).map(p=>count(p,totalKey));
          const own=key==='participation'?[count(player,'kills'),count(player,'assists')]:[count(player,'out')];
          if([...team,...own].every(Number.isFinite)){const total=team.reduce((a,b)=>a+b,0);value=total?own.reduce((a,b)=>a+b,0)/total*100:0;}
        }else if(['dpm','gpm','cspm'].includes(key)){
          const values=(key==='dpm'?['out']:key==='gpm'?['goldEarned']:['totalMinionsKilled','neutralMinionsKilled']).map(k=>count(player,k));
          if(values.every(Number.isFinite))value=values.reduce((a,b)=>a+b,0)*60/span;
        }else value=delta(player,d);
        if(value===null&&source.startsWith('Counters'))source='Unavailable within this window: both boundary observations are required';
        else if(value!==null&&!key)source+=`. ${start.get(player,d).source} → ${finish.get(player,d).source}`;
        return {value,source,text:value===null?'—':format==='bool'?(value?'Yes':'No'):format==='percent'?value.toFixed(1)+'%':format==='ratio'?value.toFixed(2):format==='seconds'?clock(value):number(value)};
      }};
    },at(time,extra){
      const end=time>=data.duration-.001,frames=extra?.snapshots||[];
      let frame=null;for(const candidate of frames){if(candidate.time>time)break;frame=candidate;}
      const observed=new Map((frame?.players||[]).map(p=>[p.id,p.values]));
      const finals=new Map((extra?.final||[]).map(p=>[p.id,p.values]));
      const values=new Map();
      for(const player of data.players){
        const d=last(damage.get(player.id),time),c=last(combat.get(player.id),time);
        const value={...d,...c,outTime:null,level:last(levels.get(player.id),time).value,purchases:Array.isArray(data.progression?.purchases)&&data.progression.status!=='unavailable'?last(purchases.get(player.id),time).value:null};
        if(!haveDamage)for(const key of ['out','incoming','instances','attacks','spells','unknown','attackDamage','spellDamage','unknownDamage','largestHit'])value[key]=null;
        if(!haveCombat)for(const key of ['kills','deaths','assists','largestSpree','sprees','firstBlood','firstBloodAssist'])value[key]=null;
        if(!assistsKnown)value.assists=null;
        if(end&&!haveCombat){for(const key of ['kills','deaths','assists'])if(Number.isFinite(player[key]))value[key]=player[key];}
        if(value.out===null){const samples=(data.damageSamples||[]).filter(p=>p.participantId===player.id&&p.time<=time);if(samples.length){value.out=samples[samples.length-1].cumulativeDamage;value.outTime=samples[samples.length-1].time;}}
        value.ks=['available','partial'].includes(data.ks?.status)?(data.ks.events||[]).filter(e=>e.killer===player.id&&e.time<=time&&e.classification==='ks').length:null;
        values.set(player.id,value);
      }
      const get=(player,definition)=>{
        const [,finalKey,snapshotKey,computedKey]=definition,p=values.get(player.id),snapshot=observed.get(player.id)||{},final=finals.get(player.id)||{};
        let value=null,source='Unavailable at this time';
        if(computedKey==='kda')value=[p.kills,p.deaths,p.assists].every(Number.isFinite)?(p.kills+p.assists)/Math.max(1,p.deaths):null;
        else if(computedKey==='participation'){const team=data.players.filter(q=>q.team===player.team),kills=team.map(q=>values.get(q.id).kills);value=Number.isFinite(p.kills)&&Number.isFinite(p.assists)&&kills.every(Number.isFinite)?(kills.reduce((a,b)=>a+b,0)?(p.kills+p.assists)/kills.reduce((a,b)=>a+b,0)*100:0):null;}
        else if(computedKey==='damageShare'){const total=data.players.filter(q=>q.team===player.team).reduce((n,q)=>n+(values.get(q.id).out||0),0);value=p.out===null?null:total?p.out/total*100:0;}
        else if(computedKey==='dpm')value=p.out===null?null:(p.outTime??time)>0?p.out*60/(p.outTime??time):0;
        else if(computedKey==='gpm'){const gold=end?final.goldEarned:snapshot.totalGold;value=Number.isFinite(gold)?(time>0?gold*60/time:0):null;source=end?'Final recorded total':frame?`Recorded at ${clock(frame.time)}`:source;}
        else if(computedKey==='cspm'){const a=end?final.totalMinionsKilled:snapshot.minionsKilled,b=end?final.neutralMinionsKilled:snapshot.jungleMinionsKilled;value=Number.isFinite(a)&&Number.isFinite(b)?(time>0?(a+b)*60/time:0):null;source=end?'Final recorded total':frame?`Recorded at ${clock(frame.time)}`:source;}
        else if(computedKey)value=p[computedKey]??null;
        if(value!==null&&source==='Unavailable at this time')source=end&&!haveCombat&&['kills','deaths','assists','kda','participation'].includes(computedKey)?'Final match summary':['out','dpm','damageShare'].includes(computedKey)&&p.outTime!==null?`Recorded at ${clock(p.outTime)}`:`Reconstructed through ${clock(time)}`;
        if(value===null&&end&&finalKey&&Object.hasOwn(final,finalKey)){value=final[finalKey];source='Final recorded total';}
        if(value===null&&snapshotKey&&Object.hasOwn(snapshot,snapshotKey)){value=snapshot[snapshotKey];source=`Recorded at ${clock(frame.time)}`;}
        if(value===null&&end){const basic={kills:player.kills,deaths:player.deaths,assists:player.assists,totalDamageDealtToChampions:player.expected};if(finalKey&&Number.isFinite(basic[finalKey])){value=basic[finalKey];source='Final match summary';}}
        if(value===null&&finalKey&&!snapshotKey&&!computedKey&&!end)source='Available at Final only; no time-indexed evidence yet';
        if(computedKey==='ks'&&value!==null&&(data.ks.events||[]).some(e=>e.killer===player.id&&e.time<=time&&e.classification==='unknown'))return{value,text:'≥'+value,source:'Some kills could not be classified'};
        return {value,text:value===null?'—':definition[4]==='percent'?value.toFixed(1)+'%':definition[4]==='ratio'?value.toFixed(2):definition[4]==='bool'?(value?'Yes':'No'):definition[4]==='seconds'?clock(value):number(value),source};
      };
      return {frameTime:frame?.time??null,get};
    }};
    return model;
  }
  function element(tag,text,className){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e;}
  function mount(root,data){
    if(!document.getElementById('advanced-stats-style')){
      const sheet=element('style');sheet.id='advanced-stats-style';sheet.textContent=`
      .as-title{font:700 22px 'Beaufort for LOL',Georgia;color:#f0e6d2;margin:0}.as-help{font-size:12px;color:#a09b8c;line-height:1.5;margin:5px 0 10px}.as-controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap;color:#c8aa6e;font-size:12px}.as-controls input[type=range]{flex:1;min-width:200px;accent-color:#c8aa6e}.as-controls select,.as-controls input[type=search],.as-controls button{background:#06151e;color:#f0e6d2;border:1px solid #785a28;padding:6px}.as-controls time{min-width:60px;font-variant-numeric:tabular-nums;color:#f0e6d2}.as-rail-row{display:flex;align-items:center;gap:10px;color:#c8aa6e;font-size:10px;letter-spacing:.5px}.as-timeline{flex:1;height:34px;position:relative;margin:8px 12px 4px;border-bottom:1px solid #785a28}.as-timeline button{position:absolute;bottom:0;width:24px;height:30px;border:0;background:transparent;transform:translateX(-50%);padding:0;cursor:pointer}.as-timeline button::before{content:'';position:absolute;width:var(--dot);height:var(--dot);border-radius:50%;background:#c8aa6e;left:50%;top:50%;transform:translate(-50%,-50%)}.as-cursor{position:absolute;top:0;bottom:0;width:1px;background:#f0e6d2;pointer-events:none}.as-table-scroll{min-height:230px;border:1px solid #263b43;margin-top:8px}.as-table{border-collapse:separate;border-spacing:0;table-layout:fixed;width:100%;min-width:1080px;font-size:12px;font-variant-numeric:tabular-nums}.as-table th,.as-table td{padding:7px 8px;border-bottom:1px solid #142732;text-align:right;vertical-align:middle}.as-table th[scope=row],.as-table th[rowspan]{width:215px;text-align:left;position:sticky;left:0;z-index:2;background:#05131d}.as-table thead th{position:sticky;top:0;z-index:4;background:#071923;text-align:center}.as-table thead tr:nth-child(2) th{top:29px}.as-table thead th[rowspan]{z-index:5}.as-player img{display:block;width:28px;height:28px;margin:0 auto 4px;border-radius:50%}.as-player span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.as-player small{display:block;font-weight:400;font-size:10px;color:#a09b8c;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.as-self{background:#0d1419;box-shadow:inset 1px 0 #c8aa6e44,inset -1px 0 #c8aa6e44}.as-table thead .as-self{background:#14242a}.as-table .as-group th{background:#0c202b;color:#c8aa6e;text-transform:uppercase;letter-spacing:1px;text-align:left;font-size:11px;padding-top:12px}.as-table td{color:#d3cbb9}.as-table td.as-best{color:#f0e6d2;font-weight:700}.as-table td.as-missing{color:#596c75}.as-table tbody tr:hover td,.as-table tbody tr:hover th{background:#102630}.as-foot{font-size:11px;color:#8c9898;margin-top:6px}.as-controls .as-search{width:155px}.as-team-blue{color:#0ac8b9}.as-team-red{color:#f05a78}.as-load{color:#a09b8c;font-size:11px}
      @media(max-width:1200px){.as-table-scroll{overflow-x:auto}}
      .as-compare{min-height:230px;border:1px solid #263b43;margin-top:8px;padding:10px 14px}.as-compare[hidden],.as-table-scroll[hidden],.as-controls [hidden]{display:none}.as-compare-team{margin:8px 0 14px}.as-compare-team h3{font-size:12px;margin:0 0 8px;color:#0ac8b9}.as-compare-team.as-red h3{color:#f05a78}.as-compare-row{display:grid;grid-template-columns:minmax(120px,200px) minmax(100px,1fr) minmax(60px,100px);align-items:center;gap:10px;padding:5px 7px;font-size:12px}.as-compare-row.as-self{box-shadow:inset 2px 0 #c8aa6e;background:#c8aa6e12}.as-compare-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.as-compare-track{height:13px;background:#172c35}.as-compare-bar{height:100%;background:#0a9991}.as-red .as-compare-bar{background:#d2667b}.as-compare-value{text-align:right;font-variant-numeric:tabular-nums}.as-compare-missing{color:#89999b}.as-controls select:focus-visible,.as-controls input:focus-visible,.as-controls button:focus-visible{outline:2px solid #c8aa6e;outline-offset:1px}
      `;document.head.appendChild(sheet);
    }
    let state=states.get(data);if(!state){state={from:0,time:data.duration,group:'All stats',search:'',view:'table',metric:'1:0',extra:data.advancedStats||null,loading:false,error:'',model:createModel(data)};states.set(data,state);}
    state.from??=0;state.windowControl?.dispose();
    if(data.advancedStats)state.extra=data.advancedStats;
    root.replaceChildren();root.append(element('h2','Advanced Statistics','as-title'),element('p','Compare all ten players. Drag a time window or select an elimination to compare that interval.','as-help'));
    const people=[...data.players].sort((a,b)=>Number(a.team)-Number(b.team));
    const controls=element('div',undefined,'as-controls'),time=element('time'),range=element('div');range.style.cssText='flex:1;min-width:240px';
    const final=element('button','FINAL');final.type='button';const filter=element('select');filter.setAttribute('aria-label','Statistics category');
    for(const name of ['All stats',...groups.map(g=>g[0])]){const option=element('option',name);option.value=name;filter.append(option);}filter.value=state.group;
    const search=element('input',undefined,'as-search');search.type='search';search.placeholder='Find a stat';search.setAttribute('aria-label','Find a stat');search.value=state.search;
    const view=element('select');view.setAttribute('aria-label','Statistics view');for(const [id,label]of [['table','Table'],['compare','Compare players']]){const option=element('option',label);option.value=id;view.append(option);}view.value=state.view;
    const metric=element('select');metric.setAttribute('aria-label','Comparison metric');for(const [groupIndex,[name,definitions]]of groups.entries()){const options=element('optgroup');options.label=name;for(const [index,definition]of definitions.entries()){const option=element('option',definition[0]);option.value=`${groupIndex}:${index}`;options.append(option);}metric.append(options);}metric.value=state.metric;
    controls.append(time,range,final,view,filter,search,metric);root.append(controls);
    const rail=element('div',undefined,'as-timeline');rail.setAttribute('aria-label','Eliminations timeline');const buckets=new Map();for(const e of data.eliminations){const key=Math.floor(e.time/30);if(!buckets.has(key))buckets.set(key,[]);buckets.get(key).push(e);}
    const player=id=>people.find(p=>p.id===id),who=id=>player(id)?.champion||'Environment';
    for(const [bucket,events]of buckets){const button=element('button');button.type='button';button.style.left=(Math.min(data.duration,bucket*30+15)/data.duration*100)+'%';button.style.setProperty('--dot',Math.min(20,5*Math.sqrt(events.length))+'px');const description=`${clock(bucket*30)}–${clock(Math.min(data.duration,bucket*30+30))}: ${events.length} eliminations\n`+events.map(e=>`${clock(e.time)} ${who(e.killer)} → ${who(e.victim)}`).join('\n');button.title=description;button.setAttribute('aria-label',description);button.onclick=()=>{const width=state.time-state.from,end=Math.max(width,events[events.length-1].time);state.time=Math.min(data.duration,end);state.from=Math.max(0,state.time-width);windowControl.setRange(state.from,state.time);queue();};rail.append(button);}
    const cursor=element('span',undefined,'as-cursor'),selection=element('span');selection.style.cssText='position:absolute;top:0;bottom:0;background:#c8aa6e18;border-left:1px solid #c8aa6e;pointer-events:none';rail.append(selection,cursor);const railRow=element('div',undefined,'as-rail-row');railRow.append(element('span','ELIMINATIONS'),rail);root.append(railRow);
    const notice=element('div',undefined,'as-load');notice.setAttribute('role','status');root.append(notice);
    const sourceReadout=element('div','Point to or select a value to see how it was obtained.','as-source');
    sourceReadout.style.cssText='padding:8px 10px;margin-top:8px;background:#071923;border-left:2px solid #c8aa6e;color:#d3cbb9;font-size:12px;min-height:32px';
    sourceReadout.setAttribute('aria-label','Selected statistic source');root.append(sourceReadout);
    let inspected=null;
    function inspect(event){const target=event.target.closest?.('[data-stat-source]');if(target&&root.contains(target)){inspected=target;sourceReadout.textContent=target.dataset.statSource;}}
    root.onmouseover=inspect;root.onfocusin=inspect;root.onclick=inspect;
    const wrap=element('div',undefined,'as-table-scroll'),table=element('table',undefined,'as-table');table.setAttribute('aria-label','Advanced match statistics');const head=element('thead'),teamRow=element('tr'),corner=element('th','STATISTIC');corner.rowSpan=2;corner.scope='col';teamRow.append(corner);
    for(const team of ['100','200']){const n=people.filter(p=>p.team===team).length;if(n){const th=element('th',team==='100'?'BLUE TEAM':'RED TEAM',team==='100'?'as-team-blue':'as-team-red');th.colSpan=n;th.scope='colgroup';teamRow.append(th);}}head.append(teamRow);const portraits=element('tr');
    for(const p of people){const th=element('th',undefined,'as-player'+(p.isSelf?' as-self':''));th.scope='col';const img=element('img');SharedDOM.loadImage(img,'/assets/champions/'+p.champion+'.png');img.alt='';th.title=`${p.champion} · ${p.summoner}`;th.append(img,element('span',p.champion),element('small',p.summoner));portraits.append(th);}head.append(portraits);table.append(head);
    const body=element('tbody'),rows=[];
    for(const [group,definitions]of groups){const groupRow=element('tr',undefined,'as-group'),th=element('th',group);th.colSpan=people.length+1;th.scope='rowgroup';groupRow.append(th);body.append(groupRow);const section={group,groupRow,rows:[]};
      for(const definition of definitions){const tr=element('tr'),label=element('th',definition[0]);label.scope='row';tr.append(label);const cells=people.map(p=>{const td=element('td','—',p.isSelf?'as-self':'');tr.append(td);return td;});body.append(tr);const record={definition,tr,cells};section.rows.push(record);}rows.push(section);
    }
    const emptyRow=element('tr'),emptyCell=element('td','No matching statistics. Try a different category or search.');emptyCell.colSpan=people.length+1;emptyRow.append(emptyCell);body.append(emptyRow);
    table.append(body);wrap.append(table);const compare=element('div',undefined,'as-compare');compare.setAttribute('aria-label','Player comparison');root.append(wrap,compare,element('div','— = no evidence for this time. Point to, focus or select a value to show its source above the table. Gold, attributes and other counters use the latest recorded snapshot; they are never interpolated.','as-foot'));
    function update(){
      const at=state.model.window(state.from||0,state.time,state.extra),end=state.time>=data.duration-.001;
      time.textContent=(state.from||0)>0?`${clock(state.from)}–${clock(state.time)}`:end?'Final':clock(state.time);cursor.style.left=Math.min(100,state.time/data.duration*100)+'%';selection.style.left=((state.from||0)/data.duration*100)+'%';selection.style.width=((state.time-(state.from||0))/data.duration*100)+'%';
      const comparing=state.view==='compare';wrap.hidden=comparing;compare.hidden=!comparing;filter.hidden=comparing;search.hidden=comparing;metric.hidden=!comparing;
      if(comparing){
        const [groupIndex,index]=state.metric.split(':').map(Number),definition=groups[groupIndex]?.[1][index]||groups[1][1][0];
        const results=people.map(p=>({player:p,result:at.get(p,definition)}));
        const maximum=Math.max(0,...results.map(row=>Number.isFinite(row.result.value)?row.result.value:0));
        compare.replaceChildren();
        for(const team of [...new Set(people.map(p=>String(p.team)))]){
          const section=element('section',undefined,'as-compare-team'+(team==='200'?' as-red':''));section.append(element('h3',team==='100'?'BLUE TEAM':team==='200'?'RED TEAM':`TEAM ${team}`));
          for(const {player:p,result}of results.filter(row=>String(row.player.team)===team)){
            const row=element('div',undefined,'as-compare-row'+(p.isSelf?' as-self':'')),name=element('span',`${p.champion} · ${p.summoner}${p.isSelf?' · You':''}`,'as-compare-name'),track=element('div',undefined,'as-compare-track'),bar=element('div',undefined,'as-compare-bar'),text=element('span',result.text,'as-compare-value'+(result.value===null?' as-compare-missing':''));
            row.title=`${definition[0]}: ${result.text}. ${result.source}`;row.setAttribute('aria-label',`${p.champion}, ${p.summoner}: ${definition[0]} ${result.text}. ${result.source}`);
            row.dataset.statSource=`${p.champion} · ${definition[0]}: ${result.text} — ${result.source}`;row.tabIndex=0;
            bar.style.width=Number.isFinite(result.value)&&maximum>0?`${Math.max(0,result.value)/maximum*100}%`:'0%';track.append(bar);row.append(name,track,text);section.append(row);
          }compare.append(section);
        }
      }
      const wanted=state.search.trim().toLowerCase();let visibleRows=0;
      if(!comparing)for(const section of rows){let shown=0;
        for(const record of section.rows){const visible=(state.group==='All stats'||state.group===section.group)&&(!wanted||record.definition[0].toLowerCase().includes(wanted));record.tr.hidden=!visible;if(!visible)continue;shown++;
          const values=people.map(p=>at.get(p,record.definition)),maximum=Math.max(...values.filter(v=>typeof v.value==='number').map(v=>v.value));
          values.forEach((value,i)=>{const td=record.cells[i];if(td.textContent!==value.text)td.textContent=value.text;td.title=`${record.definition[0]}: ${value.text}. ${value.source}`;td.dataset.statSource=`${people[i].champion} · ${record.definition[0]}: ${value.text} — ${value.source}`;td.tabIndex=0;td.classList.toggle('as-missing',value.value===null);td.classList.toggle('as-best',typeof value.value==='number'&&value.value>0&&value.value===maximum);});
        }section.groupRow.hidden=shown===0;visibleRows+=shown;
      }
      emptyRow.hidden=visibleRows!==0;
      if(inspected?.isConnected)sourceReadout.textContent=inspected.dataset.statSource;
      else if(inspected){inspected=null;sourceReadout.textContent='Point to or select a value to see how it was obtained.';}
      notice.textContent=state.loading?'Loading additional recorded counters; replay reconstruction is already available…':state.error||`${state.from>0?`Counters within ${clock(state.from)}–${clock(state.time)} · Attributes at ${clock(state.time)}`:`Event statistics through ${clock(state.time)}`}${at.frameTime!==null?` · Counters last observed at ${clock(at.frameTime)}`:''}${end&&state.from===0?' · End-only totals available at Final.':''}`;
    }
    let frame=null;function queue(){if(frame!==null)return;frame=requestAnimationFrame(()=>{frame=null;if(root.isConnected)update();});}
    const windowControl=state.windowControl=MatchTimeWindow.mount(range,{duration:data.duration,from:state.from||0,until:state.time,label:'Statistics time window',onChange(from,until){state.from=from;state.time=until;queue();}});final.onclick=()=>{state.from=0;state.time=data.duration;windowControl.setRange(0,data.duration);queue();};filter.onchange=()=>{state.group=filter.value;update();};search.oninput=()=>{state.search=search.value;update();};view.onchange=()=>{state.view=view.value;update();};metric.onchange=()=>{state.metric=metric.value;update();};
    state.refresh=()=>{if(root.isConnected)update();};
    update();
    if(!state.extra&&!state.loading){state.loading=true;update();const id=data.matchId||data.file.replace(/\.rofl$/,'').replace('-','_');fetch(`/api/matches/${encodeURIComponent(id)}/stats`,{method:'POST'}).then(async response=>{const result=await response.json();if(!response.ok)throw Error(result.error||'Recorded counters unavailable.');if(result.schema!=='league-advanced-stats/v1')throw Error('Unsupported statistics cache.');state.extra=result;data.advancedStats=result;state.error='';}).catch(error=>{state.error=error.message;}).finally(()=>{state.loading=false;state.refresh?.();});}
  }
  const api={createModel,groups,mount};if(typeof module!=='undefined'&&module.exports)module.exports=api;else window.StatsExplorer=api;
})();
