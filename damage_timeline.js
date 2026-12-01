/* Damage instances are recorded hits, not cast or attack-start events. */
(() => {
  'use strict';
  const indexes=new WeakMap(), windows=new WeakMap(), mounted=new Set();
  const kindNames={attack:'Auto-attack damage',spell:'Spell-effect damage',unknown:'Unclassified damage'};
  const inks={attack:'#d9b866',spell:'#53d9cb',unknown:'#a3a9b5'};
  const clock=t=>`${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,'0')}`;
  function index(data){
    if(indexes.has(data))return indexes.get(data);
    const rows=new Map(data.players.map(p=>[p.id,[]]));
    for(const raw of data.events){const [time,source,target,amount,,classification]=raw;rows.get(source)?.push({time,source,target,amount,kind:['attack','spell'].includes(classification)?classification:'unknown'});}
    for(const events of rows.values())events.sort((a,b)=>a.time-b.time);
    indexes.set(data,rows);return rows;
  }
  function lower(events,time){let lo=0,hi=events.length;while(lo<hi){const mid=(lo+hi)>>1;if(events[mid].time<time)lo=mid+1;else hi=mid;}return lo;}
  function mount(target,data,options={}){
    const compact=!!options.compact, people=data.players.filter(p=>!options.participantIds||options.participantIds.includes(p.id));
    const players=new Map(data.players.map(p=>[p.id,p])), rows=index(data), enabled=new Set(['attack','spell','unknown']);
    for(const instance of [...mounted])if(instance.target===target)instance.dispose();
    const state=compact?{from:options.from,until:options.until}:windows.get(data)||{from:0,until:data.duration,enabled:new Set(['attack','spell','unknown']),participants:new Set(people.map(p=>p.id))};
    const duration=Math.max(.1,Number(data.duration)||.1);
    state.from=Math.max(0,Math.min(duration,Number.isFinite(state.from)?state.from:0));
    state.until=Math.max(state.from,Math.min(duration,Number.isFinite(state.until)?state.until:duration));
    if(state.until-state.from<.001){state.from=Math.max(0,state.until-.1);state.until=Math.min(duration,state.from+.1);}
    if(!compact){state.participants ||= new Set(people.map(p=>p.id));windows.set(data,state);enabled.clear();for(const kind of state.enabled)enabled.add(kind);}
    let frame=0,hoverFrame=0,tooltip=null,tooltipKey='',drag=null,observer,disposed=false,pendingPointer=null;
    let bucketRows=[];
    const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
    if(!document.getElementById('damage-timeline-style')){
      const style=node('style');style.id='damage-timeline-style';style.textContent='.dt{color:#c9c3b2;font:13px Spiegel,Segoe UI,sans-serif;min-width:0;width:100%}.dt h2{font:700 22px Georgia;color:#f0e6d2;margin:0 0 8px}.dt p{color:#a09b8c;margin:5px 0 12px}.dt-controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:10px 0}.dt button,.dt select{background:#081923;color:#e8ddc3;border:1px solid #785a28;padding:5px 8px;font:inherit}.dt label{display:flex;align-items:center;gap:5px}.dt input{accent-color:#c8aa6e}.dt-grid{display:flex;border:1px solid #263d47;min-width:0}.dt-labels{width:170px;flex:none;padding-top:28px;background:#06151e}.dt-label{display:flex;align-items:center;gap:8px;height:45px;padding:0 8px;border-bottom:1px solid #20333e;overflow:hidden}.dt-label img{height:25px;width:25px;border-radius:50%;flex:none}.dt-label span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.dt-champions{display:flex;flex-wrap:wrap;gap:8px 14px;margin-bottom:12px}.dt-champion{cursor:pointer}.dt-champion img{width:25px;height:25px;border-radius:50%}.dt-champion small{display:block;font-size:10px;color:#9a9b93}.dt-label small{display:block;color:#9a9b93;font-size:11px}.dt-plot{flex:1;min-width:0;position:relative}.dt canvas{display:block;width:100%;touch-action:none;cursor:crosshair}.dt-readout{min-height:20px;margin-top:7px;color:#a09b8c;font-size:12px}.dt-mini .dt-grid{border:0}.dt-mini .dt-labels{display:none}.dt-tip{position:fixed;z-index:1000;max-width:390px;padding:10px 12px;background:#071923;border:1px solid #c8aa6e;color:#eee2cb;font:12px/1.5 Spiegel,Segoe UI,sans-serif;pointer-events:none;white-space:pre-line;box-shadow:0 6px 24px #0009}.dt-mini .dt-readout{font-size:11px}@media(max-width:900px){.dt-labels{width:125px}}';document.head.append(style);
    }
    const app=node('section',undefined,'dt'+(compact?' dt-mini':''));
    if(!compact)app.append(node('h2','Damage instance timeline'),node('p','Recorded champion damage, one row per player. Drag the time window or its edges to inspect individual hits.'));
    if(!data.events.length)app.append(node('p','Individual damage instances have not been decoded for this replay. Cumulative snapshots cannot provide event timings.'));
    const controls=node('div',undefined,'dt-controls'), readout=node('div',undefined,'dt-readout');let timeLabel,zoom,windowTrack,windowControl;
    const paintRequest=()=>{if(!disposed&&!frame)frame=requestAnimationFrame(paint);};
    for(const kind of ['attack','spell','unknown']){
      const label=node('label'),check=node('input');check.type='checkbox';check.checked=enabled.has(kind);check.onchange=()=>{if(check.checked)enabled.add(kind);else enabled.delete(kind);if(!compact)state.enabled=new Set(enabled);hide();paintRequest();};label.style.color=inks[kind];label.append(check,node('span',kind==='attack'?'Attacks':kind==='spell'?'Spell effects':'Unclassified'));controls.append(label);
    }
    if(!compact){
      zoom=node('select');zoom.setAttribute('aria-label','Timeline window');
      for(const [value,label] of [[0,'Entire match'],[300,'5 minutes'],[60,'1 minute'],[15,'15 seconds'],[-1,'Custom window']]){const option=node('option',label);option.value=String(value);option.disabled=value>data.duration||value===-1;zoom.append(option);}
      const span=state.until-state.from;zoom.value=span===data.duration?'0':[15,60,300].includes(span)?String(span):'-1';
      zoom.onchange=()=>{const duration=Number(zoom.value)||data.duration,center=(state.from+state.until)/2;setWindow(center-duration/2,duration);};controls.append(zoom);
      timeLabel=node('time');controls.append(timeLabel);
    }
    app.append(controls);
    if(!compact){
      windowTrack=node('div');app.append(windowTrack);
      windowControl=MatchTimeWindow.mount(windowTrack,{duration,from:state.from,until:state.until,label:'Actions time window',onChange:(from,until)=>setWindow(from,until-from)});
    }
    const grid=node('div',undefined,'dt-grid'),labels=node('div',undefined,'dt-labels'),plot=node('div',undefined,'dt-plot'),canvas=node('canvas');canvas.tabIndex=0;canvas.setAttribute('aria-label','Damage instances by player. Left and right arrows pan the timeline.');
    const rowHeight=compact?31:45,top=28;
    let visiblePeople=people,height=top+people.length*rowHeight;
    function playerLabel(p,cls){
      const label=node(cls==='dt-champion'?'label':'div',undefined,cls),image=node('img');image.alt='';SharedDOM.loadImage(image,`/assets/champions/${encodeURIComponent(p.champion)}.png`);
      const name=node('span',p.champion);name.style.color=p.color||'#e8ddc3';name.append(node('small',(p.summoner||'').split('#')[0]));
      label.append(image,name);return {label,name};
    }
    const championChecks=new Map(),teamChecks=[];

    function syncLegend(){

      for(const [id,{check,name}]of championChecks){check.checked=state.participants.has(id);name.style.opacity=check.checked?'1':'.45';}

      for(const {check,members}of teamChecks){const selected=members.filter(p=>state.participants.has(p.id)).length;check.checked=selected===members.length;check.indeterminate=selected>0&&selected<members.length;}

    }

    function selectionChanged(){syncLegend();hide();syncRows();paintRequest();}

    if(!compact){

      const legend=node('div',undefined,'dt-champions');legend.setAttribute('role','group');legend.setAttribute('aria-label','Champions');

      for(const [team,title,color]of [[100,'Blue team','#00b8cc'],[200,'Red team','#ff4166']]){

        const members=people.filter(p=>Number(p.team)===team);if(!members.length)continue;

        const label=node('label'),check=node('input');check.type='checkbox';check.setAttribute('aria-label',`Toggle ${title}`);label.style.color=color;label.style.fontWeight='700';label.append(check,node('span',title));legend.append(label);teamChecks.push({check,members});

        check.onchange=()=>{for(const p of members)if(check.checked)state.participants.add(p.id);else state.participants.delete(p.id);selectionChanged();};

      }

      for(const p of people){

        const {label,name}=playerLabel(p,'dt-champion'),check=node('input');check.type='checkbox';check.setAttribute('aria-label',`Show ${p.champion} · ${(p.summoner||'').split('#')[0]} damage instances`);

        championChecks.set(p.id,{check,name});

        check.onchange=()=>{if(check.checked)state.participants.add(p.id);else state.participants.delete(p.id);selectionChanged();};

        label.replaceChildren(check,...label.children);legend.append(label);

      }

      syncLegend();app.append(legend);

    }

    function syncRows(){
      visiblePeople=compact?people:people.filter(p=>state.participants.has(p.id));
      labels.replaceChildren(...visiblePeople.map(p=>playerLabel(p,'dt-label').label));
      height=top+visiblePeople.length*rowHeight;canvas.style.height=height+'px';bucketRows=[];
    }
    syncRows();plot.append(canvas);grid.append(labels,plot);app.append(grid,readout);target.replaceChildren(app);
    function hide(){tooltip?.remove();tooltip=null;tooltipKey='';}
    function setWindow(from,duration){duration=Math.min(Math.max(.1,data.duration),Math.max(.1,duration));state.from=Math.max(0,Math.min(data.duration-duration,from));state.until=state.from+duration;windowControl?.setRange(state.from,state.until);hide();paintRequest();}
    function visible(events){const result=[];for(let i=lower(events,state.from);i<events.length&&events[i].time<=state.until;i++){const e=events[i];if(enabled.has(e.kind)&&(!options.opponentsOnly||players.get(e.source)?.team!==players.get(e.target)?.team))result.push(e);}return result;}
    function paint(){
      frame=0;if(disposed||!target.isConnected)return;
      const width=Math.max(10,plot.clientWidth),ratio=Math.min(2,devicePixelRatio||1);canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);const ctx=canvas.getContext('2d');ctx.scale(ratio,ratio);ctx.fillStyle='#010d16';ctx.fillRect(0,0,width,height);
      const span=Math.max(.001,state.until-state.from),x=t=>6+(t-state.from)/span*(width-12);ctx.font='11px Segoe UI';ctx.textBaseline='middle';
      for(let i=0;i<=5;i++){const at=state.from+span*i/5,px=x(at);ctx.strokeStyle='#23343e';ctx.beginPath();ctx.moveTo(px,top);ctx.lineTo(px,height);ctx.stroke();ctx.fillStyle='#a49b84';ctx.textAlign=i===5?'right':i===0?'left':'center';ctx.fillText(clock(at),px,13);}
      let total=0;bucketRows=[];
      for(const [row,p] of visiblePeople.entries()){
        const events=visible(rows.get(p.id)||[]),bins=new Map(),center=top+row*rowHeight+rowHeight/2;total+=events.length;bucketRows.push(new Map());
        ctx.strokeStyle='#20333e';ctx.beginPath();ctx.moveTo(0,top+(row+1)*rowHeight);ctx.lineTo(width,top+(row+1)*rowHeight);ctx.stroke();
        for(const e of events){const pixel=Math.round(x(e.time)),key=pixel+':'+e.kind;if(!bins.has(key))bins.set(key,{x:pixel,y:center,row,kind:e.kind,events:[]});bins.get(key).events.push(e);}
        for(const bucket of bins.values()){
          const {x:px,kind}=bucket;const cy=center+({attack:-1,spell:0,unknown:1}[kind])*(compact?6:9);bucket.y=cy;ctx.fillStyle=inks[kind];ctx.strokeStyle=inks[kind];
          if(span<=60){if(kind==='spell'){ctx.beginPath();ctx.arc(px,cy,3,0,Math.PI*2);ctx.fill();}else if(kind==='attack'){ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(px-3,cy+3);ctx.lineTo(px+3,cy-3);ctx.moveTo(px-2,cy-2);ctx.lineTo(px+2,cy+2);ctx.stroke();}else{ctx.fillRect(px-2,cy-2,4,4);}}
          else ctx.fillRect(px,cy-3,Math.min(3,bucket.events.length),6);
          const at=bucketRows[row].get(px)||[];at.push(bucket);bucketRows[row].set(px,at);
        }
      }
      readout.textContent=`${total.toLocaleString()} recorded damage instances · ${clock(state.from)}–${clock(state.until)}`+(compact?' · Hover a marker for targets and damage':' · Click to inspect; drag to pan');
      if(windowControl){
        timeLabel.textContent=clock(state.from)+'–'+clock(state.until);
        zoom.value=Math.abs(span-duration)<.01?'0':['15','60','300'].find(value=>Math.abs(span-Number(value))<.01)||'-1';
      }
    }
    function inspect(event){
      if(disposed)return;
      if(drag){if(!compact)setWindow(drag.from-(event.clientX-drag.x)/Math.max(1,plot.clientWidth)*(state.until-state.from),state.until-state.from);return;}
      const rect=canvas.getBoundingClientRect(),x=event.clientX-rect.left,y=event.clientY-rect.top,row=Math.floor((y-top)/rowHeight);
      const rowBuckets=bucketRows[row],nearby=[];
      if(rowBuckets)for(let pixel=Math.floor(x-6);pixel<=Math.ceil(x+6);pixel++)for(const bucket of rowBuckets.get(pixel)||[])if(Math.abs(bucket.y-y)<=7)nearby.push(bucket);
      if(!nearby.length){hide();return;}
      nearby.sort((a,b)=>Math.abs(a.x-x)-Math.abs(b.x-x)||Math.abs(a.y-y)-Math.abs(b.y-y));
      const nearest=nearby[0];
      const selected=nearby.filter(bucket=>Math.abs(bucket.x-nearest.x)<=2&&bucket.kind===nearest.kind);
      const key=row+':'+nearest.x+':'+nearest.kind;
      if(tooltip&&tooltipKey===key){positionTip(event);return;}
      hide();tooltipKey=key;
      const events=selected.flatMap(b=>b.events).sort((a,b)=>a.time-b.time),name=players.get(events[0].source),lines=[`${name.champion} · ${(name.summoner||'').split('#')[0]}`,`${events.length} damage ${events.length===1?'instance':'instances'}`];
      for(const e of events.slice(0,8)){const victim=players.get(e.target);lines.push(`${clock(e.time)}.${String(Math.floor((e.time%1)*1000)).padStart(3,'0')} · ${kindNames[e.kind]} → ${victim?.champion||'Unknown'}${victim?.summoner?' · '+victim.summoner.split('#')[0]:''} · ${Math.round(e.amount).toLocaleString()} damage`);}
      if(events.length>8)lines.push(`+${events.length-8} more at this position. Zoom in to separate them.`);
      tooltip=node('div',lines.join('\n'),'dt-tip');tooltip.setAttribute('role','tooltip');document.body.append(tooltip);positionTip(event);
    }
    function positionTip(event){if(!tooltip)return;const bounds=tooltip.getBoundingClientRect();tooltip.style.left=Math.max(10,Math.min(event.clientX+14,innerWidth-bounds.width-10))+'px';tooltip.style.top=Math.max(10,Math.min(event.clientY+14,innerHeight-bounds.height-10))+'px';
    }
    function queueInspect(event){pendingPointer={clientX:event.clientX,clientY:event.clientY};if(!hoverFrame&&!disposed)hoverFrame=requestAnimationFrame(()=>{hoverFrame=0;inspect(pendingPointer);});}
    canvas.onpointermove=queueInspect;canvas.onpointerleave=()=>{if(hoverFrame)cancelAnimationFrame(hoverFrame);hoverFrame=0;pendingPointer=null;hide();};
    canvas.onpointerdown=event=>{event.preventDefault();if(compact){inspect(event);return;}drag={x:event.clientX,from:state.from};canvas.setPointerCapture(event.pointerId);hide();};
    canvas.onpointerup=event=>{if(hoverFrame)cancelAnimationFrame(hoverFrame);hoverFrame=0;const moved=drag&&Math.abs(drag.x-event.clientX)>3;if(moved)inspect(event);drag=null;if(canvas.hasPointerCapture(event.pointerId))canvas.releasePointerCapture(event.pointerId);if(!moved)inspect(event);};canvas.onpointercancel=()=>{drag=null;hide();};canvas.onlostpointercapture=()=>{drag=null;};
    canvas.onkeydown=event=>{if(['ArrowLeft','ArrowRight'].includes(event.key)&&!compact){event.preventDefault();setWindow(state.from+(event.key==='ArrowLeft'?-1:1)*(state.until-state.from)/5,state.until-state.from);}if(event.key==='Escape')hide();};
    observer=new ResizeObserver(paintRequest);observer.observe(plot);paintRequest();
    const onScroll=()=>hide();window.addEventListener('scroll',onScroll,true);
    const instance={target,dispose(){disposed=true;observer.disconnect();if(frame)cancelAnimationFrame(frame);if(hoverFrame)cancelAnimationFrame(hoverFrame);hide();window.removeEventListener('scroll',onScroll,true);windowControl?.dispose();canvas.onpointermove=canvas.onpointerdown=canvas.onpointerup=canvas.onpointerleave=canvas.onpointercancel=canvas.onlostpointercapture=canvas.onkeydown=null;mounted.delete(instance);}};mounted.add(instance);
  }
  window.DamageTimeline={mount,dispose(root){for(const instance of [...mounted])if(root.contains(instance.target))instance.dispose();}};
})();
