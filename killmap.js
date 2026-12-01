/* Official timeline kill locations projected onto the bundled Howling Abyss minimap. */
(() => {
  'use strict';
  const cache=new WeakMap();
  const clock=t=>`${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,'0')}`;
  function moveWindow(start,end,delta,duration){const width=end-start,from=Math.max(0,Math.min(duration-width,start+delta));return{from,until:from+width};}
  // Map12 world bounds from its shipped map geometry; minimap Y points down.
  function project(p){
    if(!p||!Number.isFinite(p.x)||!Number.isFinite(p.y))return null;
    const x=(p.x+28.43)/12877.526,y=1-(p.y+19.028)/12877.525;
    return x>=0&&x<=1&&y>=0&&y<=1?{x:x*100,y:y*100}:null;
  }
  function node(tag,text,className){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e;}
  function loadImage(image,src){
    SharedDOM.loadImage(image,src);
  }
  function mount(root,data){
    if(!document.getElementById('killmap-style')){
      const sheet=node('style');sheet.id='killmap-style';sheet.textContent=`
      .km-title{font:700 22px 'Beaufort for LOL',Georgia;color:#f0e6d2;margin:0 0 6px}.km-muted{font-size:12px;color:#a09b8c;margin:0 0 14px;line-height:1.5}
      .km-controls{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin-bottom:16px}.km-controls label{display:flex;gap:8px;align-items:center;font-size:12px;color:#c8aa6e}.km-controls select,.km-retry{background:#06151e;color:#f0e6d2;border:1px solid #785a28;padding:7px}.km-controls input{accent-color:#c8aa6e;width:160px}
      .km-grid{display:grid;grid-template-columns:minmax(300px,min(620px,calc(100vh - 300px))) minmax(240px,1fr);gap:22px;align-items:start}.km-map{position:relative;width:100%;aspect-ratio:1;border:1px solid #785a28;background:#06151e}.km-map>img{display:block;width:100%;height:100%}
      .km-marker{position:absolute;transform:translate(-50%,-50%);border:0;background:transparent;width:24px;height:24px;padding:0;cursor:pointer}.km-marker::before{content:'';position:absolute;inset:6px;border:1px solid #f0e6d2;border-radius:50%;background:var(--km-color);box-shadow:0 1px 4px #000}.km-marker:hover,.km-marker:focus-visible,.km-marker[aria-pressed=true]{z-index:2;outline:2px solid #f0e6d2;outline-offset:0;border-radius:50%}.km-marker[hidden],.km-event[hidden],.km-detail[hidden],.km-muted[hidden]{display:none!important}
      .km-aside{display:flex;flex-direction:column;height:max(300px,min(620px,calc(100vh - 300px)));min-height:0}
      .km-events{flex:1;min-height:0;overflow:auto;border-top:1px solid #322b20}.km-event{display:flex;gap:10px;align-items:center;width:100%;text-align:left;border:0;border-bottom:1px solid #182a33;background:transparent;padding:9px 6px;color:#a09b8c;cursor:pointer;font-size:12px}.km-event:hover,.km-event[aria-pressed=true]{background:#c8aa6e14;color:#f0e6d2}.km-event img{width:26px;height:26px;border-radius:50%;flex-shrink:0}.km-event time{color:#c8aa6e;font-variant-numeric:tabular-nums}.km-detail{padding:12px;border-left:2px solid #c8aa6e;background:#071923;margin-bottom:12px;color:#f0e6d2;font-size:13px;line-height:1.6}.km-key{font-size:11px;color:#a09b8c;margin-top:10px}@media(max-width:1050px){.km-grid{grid-template-columns:minmax(280px,min(540px,calc(100vh - 300px))) minmax(240px,1fr)}}
      `;document.head.appendChild(sheet);
    }
    let state=cache.get(data);
    if(!state){state={events:data.eliminations,loaded:!!data.positionSource,busy:false,error:'',player:'all',from:0,until:data.duration,selected:null};cache.set(data,state);}
    state.windowControl?.dispose();
    const players=new Map(data.players.map(p=>[p.id,p]));
    const label=id=>{const p=players.get(id);return p?`${p.champion} · ${p.summoner}`:'Environment';};
    async function load(){
      state.busy=true;state.error='';draw();
      try{
        const id=data.matchId||data.file.replace(/\.rofl$/,'').replace('-','_');
        const response=await fetch(`/api/matches/${encodeURIComponent(id)}/positions`,{method:'POST'});
        const result=await response.json();if(!response.ok)throw Error(result.error||'Could not load locations.');
        state.events=result.events;state.loaded=true;
      }catch(error){globalThis.AppDiagnostics?.report(error,{phase:'killmap-locations'});state.error=error.message;}
      finally{state.busy=false;state.redraw?.();}
    }
    function draw(){
      state.windowControl?.dispose();
      root.replaceChildren();root.append(node('h2','Kill Map','km-title'));
      if(data.mapId!==12){root.append(node('p','The Howling Abyss kill map is available for ARAM matches.','km-muted'));return;}
      root.append(node('p','Howling Abyss · Each marker is an elimination at the victim’s recorded location. Hover or select a marker for details.','km-muted'));
      if(!state.loaded){
        root.append(node('p',state.busy?'Loading elimination locations…':state.error||'Load the recorded elimination locations for this match.','km-muted'));
        if(!state.busy){const retry=node('button','LOAD LOCATIONS','km-retry');retry.onclick=load;root.append(retry);}return;
      }
      const located=state.events.map((event,id)=>({event,id,point:project(event.position)})).filter(e=>e.point);
      const controls=node('div',undefined,'km-controls');
      const who=node('label','Player');const select=node('select');select.setAttribute('aria-label','Kill map player');
      for(const [value,text]of [['all','All players'],...data.players.map(p=>[String(p.id),label(p.id)])]){const option=node('option',text);option.value=value;select.append(option);}select.value=state.player;who.append(select);controls.append(who);
      const when=node('label','Window'),preset=node('select');preset.setAttribute('aria-label','Kill map window length');
      for(const [value,text]of [['all','Full match'],['30','30 seconds'],['60','1 minute'],['120','2 minutes'],['300','5 minutes']]){const option=node('option',text);option.value=value;preset.append(option);}preset.value='all';when.append(preset);
      const timeLabel=node('span'),count=node('output',undefined,'km-muted');count.setAttribute('aria-live','off');controls.append(when,timeLabel,count);root.append(controls);
      const timeline=node('div');root.append(timeline);
      const grid=node('div',undefined,'km-grid'),map=node('div',undefined,'km-map'),image=node('img');loadImage(image,'/assets/howling-abyss.png');image.alt='Howling Abyss minimap';map.append(image);const aside=node('div',undefined,'km-aside');
      const detail=node('div',undefined,'km-detail');detail.hidden=true;detail.setAttribute('aria-live','polite');aside.append(detail);
      const list=node('div',undefined,'km-events');list.setAttribute('aria-label','Eliminations on map');
      const records=[];
      function selectEvent(id){
        state.selected=id;
        for(const record of records){const selected=record.id===id;record.marker.setAttribute('aria-pressed',String(selected));record.row.setAttribute('aria-pressed',String(selected));}
        const selected=records.find(record=>record.id===id&&record.visible);
        detail.hidden=!selected;
        if(selected){const e=selected.event;detail.replaceChildren(node('strong',`${clock(e.time)} · ${label(e.killer)} → ${label(e.victim)}`),node('div',e.assists?.length?'Assists: '+e.assists.map(label).join(', '):'No recorded assists'));}
      }
      for(const {event:e,id,point}of located){
        const description=`${clock(e.time)} · ${label(e.killer)} eliminated ${label(e.victim)}`;
        const marker=node('button',undefined,'km-marker');marker.type='button';marker.style.left=point.x+'%';marker.style.top=point.y+'%';marker.style.setProperty('--km-color',players.get(e.killer)?.team==='100'?'#0ac8b9':'#f05a78');marker.title=description;marker.setAttribute('aria-label',description);marker.onclick=()=>selectEvent(id);map.append(marker);
        const row=node('button',undefined,'km-event');row.type='button';const portrait=node('img');portrait.alt='';const victim=players.get(e.victim);if(victim)loadImage(portrait,'/assets/champions/'+victim.champion+'.png');row.append(node('time',clock(e.time)),portrait,node('span',`${label(e.killer)} → ${label(e.victim)}`));row.onclick=()=>selectEvent(id);list.append(row);
        records.push({id,event:e,marker,row,visible:null});
      }
      const empty=node('p','No located eliminations in this selection.','km-muted');list.append(empty);
      function updateVisibility(){
        let shown=0;
        for(const record of records){
          const e=record.event,visible=e.time>=state.from&&e.time<=state.until&&(state.player==='all'||e.killer===Number(state.player)||e.victim===Number(state.player));
          if(visible)shown++;
          if(visible!==record.visible){record.visible=visible;record.marker.hidden=!visible;record.row.hidden=!visible;}
        }
        timeLabel.textContent=`${clock(state.from)} – ${clock(state.until)}`;
        state.windowControl?.setRange(state.from,state.until);
        const width=state.until-state.from;preset.value=Math.abs(width-data.duration)<.01?'all':['30','60','120','300'].find(n=>Math.abs(width-Number(n))<.01)||'';
        count.textContent=`${shown} shown · ${located.length}/${state.events.length} locations`;empty.hidden=shown!==0;
        if(state.selected!==null&&!records.some(record=>record.id===state.selected&&record.visible))selectEvent(null);
      }
      state.windowControl=MatchTimeWindow.mount(timeline,{duration:data.duration,from:state.from,until:state.until,label:'Kill map time window',onChange:(from,until)=>{state.from=from;state.until=until;updateVisibility();}});
      preset.onchange=()=>{if(preset.value==='all'){state.from=0;state.until=data.duration;}else{const width=Math.min(data.duration,Number(preset.value));state.from=Math.max(0,state.until-width);state.until=state.from+width;}updateVisibility();};
      select.onchange=()=>{state.player=select.value;selectEvent(null);updateVisibility();};
      aside.append(list);grid.append(map,aside);root.append(grid,node('p','Teal: blue-team killer · Rose: red-team killer. Events without recorded coordinates are omitted.','km-key'));
      updateVisibility();selectEvent(state.selected);
    }
    state.redraw=()=>{if(root.isConnected)draw();};
    draw();if(data.mapId===12&&!state.loaded&&!state.busy&&!state.error)load();
  }
  const api={mount,project,moveWindow};if(typeof module!=='undefined'&&module.exports)module.exports=api;else window.KillMap=api;
})();
