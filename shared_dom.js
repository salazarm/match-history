/* Generic DOM renderer for the generated shared presentation tree. */
(function (global) {
  'use strict';
  let activeTransition=null;
  global.MatchMotion={change(update){
    if(!document.startViewTransition||global.matchMedia?.('(prefers-reduced-motion: reduce)').matches){update();return;}
    activeTransition?.skipTransition();
    const transition=document.startViewTransition(update);activeTransition=transition;
    transition.finished.catch(()=>{}).finally(()=>{if(activeTransition===transition)activeTransition=null;});
  }};
  const progressViews=new Map();
  const durationLabel=seconds=>{seconds=Math.max(0,Math.floor(seconds));return seconds<60?seconds+'s':Math.floor(seconds/60)+'m '+String(seconds%60).padStart(2,'0')+'s';};
  global.MatchFeedback={toast(message){
    const toast=document.createElement('div');toast.setAttribute('role','status');toast.className='match-toast';toast.textContent=message;document.body.append(toast);setTimeout(()=>toast.remove(),6000);
  }};
  const progressBindings=new WeakMap();
  global.MatchProgress={banner(root,progress){
    const panel=root.querySelector('[data-ui-node="selected-scroll"]');if(!panel)return;
    let mount=document.getElementById('match-analysis-progress');
    if(!mount){mount=document.createElement('div');mount.id='match-analysis-progress';panel.prepend(mount);}
    global.MatchProgress.mount(mount,progress);
  },mount(target,progress){
    let binding=progressBindings.get(target);
    const busy=progress&&['queued','downloading','analyzing','waiting'].includes(progress.status);
    if(!busy){if(binding){binding.view.remove();progressViews.delete(binding.view);progressBindings.delete(target);}return;}
    if(!binding){
      const view=document.createElement('div');view.className='match-progress';view.setAttribute('role','status');
      const rail=document.createElement('div');rail.className='match-progress-rail';rail.setAttribute('aria-hidden','true');
      for(let i=0;i<3;i++)rail.append(document.createElement('span'));
      const label=document.createElement('div');label.className='match-progress-label';
      const timing=document.createElement('div');timing.className='match-progress-time';view.append(label,rail,timing);target.append(view);
      binding={view,rail,label,timing};progressBindings.set(target,binding);
      progressViews.set(view,()=>{
        const p=binding.progress,since=(Date.now()-binding.received)/1000;
        const elapsed=(p.elapsedSeconds||0)+since;
        const remaining=Number.isFinite(p.estimatedRemainingSeconds)?Math.max(0,p.estimatedRemainingSeconds-since):null;
        const text=durationLabel(elapsed)+' elapsed'+(['queued','waiting'].includes(p.status)?'':remaining===null?' · '+(p.estimateLabel||'Estimating…'):remaining<5?' · Finishing…':' · ~'+durationLabel(remaining)+' left');
        if(timing.textContent!==text)timing.textContent=text;
      });
    }
    binding.progress=progress;binding.received=Date.now();
    const stage=['queued','downloading','analyzing'].indexOf(progress.status);
    if(binding.view.dataset.stage!==progress.status){binding.view.dataset.stage=progress.status;for(const [i,step]of [...binding.rail.children].entries())step.className=i<stage?'done':i===stage?'active':'';}
    const text=Number.isFinite(progress.downloadProgress)&&progress.status==='downloading'?'Downloading replay · '+Math.round(progress.downloadProgress)+'%':progress.message||'Preparing analysis…';
    if(binding.label.textContent!==text)binding.label.textContent=text;
    binding.view.setAttribute('aria-label',text);progressViews.get(binding.view)();
  }};
  if(typeof global.setInterval==='function')global.setInterval(()=>{for(const [view,tick]of progressViews){if(!view.isConnected)progressViews.delete(view);else tick();}},1000);
  global.MatchLive={watch(url,receive){
    const controller=new AbortController();
    (async()=>{while(!controller.signal.aborted){try{
      const response=await fetch(url,{cache:'no-store',signal:controller.signal});if(!response.ok)throw Error('Update stream returned '+response.status);
      const reader=response.body.getReader(),decoder=new TextDecoder();let pending='';
      try{while(!controller.signal.aborted){const {value,done}=await reader.read();if(done)break;pending+=decoder.decode(value,{stream:true});let end;
        while((end=pending.indexOf('\n\n'))!==-1){const event=pending.slice(0,end);pending=pending.slice(end+2);for(const line of event.split('\n'))if(line.startsWith('data: '))receive(JSON.parse(line.slice(6)));}
      }}finally{await reader.cancel();}
    }catch(error){if(controller.signal.aborted)return;global.AppDiagnostics?.report(error,{phase:'live-updates'});}
      if(!controller.signal.aborted)await new Promise(resolve=>setTimeout(resolve,3000));
    }})();
    global.addEventListener('pagehide',()=>controller.abort(),{once:true});return()=>controller.abort();
  }};
  const records = new WeakMap();
  const observers = new WeakMap();
  let renderSequence = 0;
  let radioNamespace = '';
  let renderOptions = {};
  let backdropRuleInstalled=false;
  let lastPointer = null;
  function ensureControlsStyle(){
    if(document.getElementById('shared-ui-control-style'))return;
    const sheet=document.createElement('style');sheet.id='shared-ui-control-style';
    sheet.textContent='[data-ui-kind="slider"]{-webkit-appearance:none;appearance:none;background:transparent}[data-ui-kind="slider"]::-webkit-slider-runnable-track{height:var(--shared-track-height,3px);background:currentColor}[data-ui-kind="slider"]::-moz-range-track{height:var(--shared-track-height,3px);background:currentColor}[data-ui-kind="slider"]::-webkit-slider-thumb{-webkit-appearance:none;width:12px;height:12px;border-radius:50%;background:currentColor;margin-top:calc((var(--shared-track-height,3px) - 12px)/2)}';
    sheet.textContent += `button{transition:background-color .14s,border-color .14s,color .14s}button:not(:disabled):hover{filter:brightness(1.22)}button:disabled,select:disabled{opacity:.45;cursor:default!important}input,select{accent-color:#c8aa6e}label:has(input[type="radio"]:checked){color:#f0e6d2;font-weight:600}label:has(input:disabled){opacity:.45}span[role="img"]{overflow:hidden}[data-ui-node="history-player"]{transition:background-color .12s}[data-ui-node="history-player"]:hover{background-color:#c8aa6e14!important}[data-ui-node="history-row"]:focus-within{outline:1px solid #c8aa6e;outline-offset:-1px}[data-ui-node="graph-sidebar"]{position:sticky;top:0}[data-ui-node="spike-metrics"],[data-ui-node="spike-context"]{flex-wrap:wrap}[data-ui-node="stats-heading"]{position:sticky;top:0;background:#010a13;z-index:1}@media(max-width:1120px){[data-ui-node="application"]{padding-left:22px!important;padding-right:22px!important}[data-ui-node="history-content"]{gap:12px!important}[data-ui-node="history-meta"]{width:99px!important}[data-ui-node="history-roster"]{gap:12px!important}[data-ui-node="history-damage"]{width:86px!important}[data-ui-node="history-actions"]{width:116px!important}[data-ui-node="history-team"]{min-width:0!important}[data-ui-node="stats-heading"],[data-ui-node="stats-player"]{gap:12px!important}}@media(prefers-reduced-motion:reduce){*{transition:none!important}}`;
    sheet.textContent+=`
.match-toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);z-index:10000;padding:14px 20px;border:1px solid #c8aa6e;background:#071923;color:#f0e6d2;box-shadow:0 4px 24px #0008;pointer-events:none}
.match-progress{padding:9px 0;color:#c8aa6e;font-size:12px;min-width:100px}
.match-progress-label{color:#f0e6d2;margin-bottom:7px}
.match-progress-time{font-size:11px;color:#a09b8c;margin-top:6px;font-variant-numeric:tabular-nums}
.match-progress-rail{display:flex;gap:4px;height:3px}
.match-progress-rail span{flex:1;background:#253840;border-radius:2px}
.match-progress-rail .done{background:#785a28}
.match-progress-rail .active{background:#c8aa6e;animation:match-progress-pulse 1.5s ease-in-out infinite alternate}
@keyframes match-progress-pulse{to{opacity:.4}}
#match-analysis-progress .match-progress{display:grid;grid-template-columns:minmax(160px,1fr) 130px auto;gap:16px;align-items:center;padding:12px 18px;border:1px solid #785a2855;background:#071923;margin-bottom:14px}
#match-analysis-progress .match-progress-label,#match-analysis-progress .match-progress-time{margin:0}
@view-transition{navigation:auto}
[data-ui-node="header"]{view-transition-name:app-header}
[data-ui-node="selected-scroll"],[data-ui-node="history-list"]{view-transition-name:page-content}
::view-transition-old(root),::view-transition-new(root){animation-duration:160ms;animation-timing-function:ease-out}
::view-transition-group(app-header){animation-duration:180ms}
::view-transition-old(app-header),::view-transition-new(app-header){animation-duration:140ms}
::view-transition-old(page-content){animation:match-content-out 100ms ease-out both}
::view-transition-new(page-content){animation:match-content-in 190ms cubic-bezier(.2,.7,.2,1) both}
@keyframes match-content-out{to{opacity:0}}
@keyframes match-content-in{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
button{transition:filter 120ms ease,background-color 120ms ease,border-color 120ms ease,box-shadow 120ms ease,transform 90ms ease}
button:not(:disabled):active{transform:translateY(1px);filter:brightness(.95)}
[data-ui-node="history-row"]{transition:box-shadow 150ms ease,background-color 150ms ease}
[data-ui-node="history-row"]:hover{box-shadow:inset 0 0 0 1px #c8aa6e45}
[data-ui-node^="tab-"]{transition:color 130ms ease,background-color 130ms ease}
[data-ui-node^="tab-"]:hover{background-color:#c8aa6e0b!important}
#asset-tooltip{animation:match-tooltip-in 110ms ease-out both}
@keyframes match-tooltip-in{from{opacity:0;transform:translateY(3px)}to{opacity:1;transform:none}}
@media(prefers-reduced-motion:reduce){
 ::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none!important}
 #asset-tooltip,.match-progress-rail .active{animation:none!important}
}
`;
    document.head.appendChild(sheet);
  }
  const pixels = new Set(['gap', 'minHeight', 'maxHeight', 'minWidth', 'maxWidth', 'width', 'height', 'padding', 'fontSize', 'letterSpacing', 'borderWidth', 'borderTopWidth', 'borderBottomWidth', 'borderLeftWidth', 'borderRightWidth']);
  const direct = new Set(['fontFamily', 'fontWeight', 'color', 'background', 'borderColor', 'textAlign', 'opacity', 'lineHeight']);
  const alignment = {start: 'flex-start', end: 'flex-end', center: 'center', stretch: 'stretch', spaceBetween: 'space-between'};

  function style(element, values) {
    element.style.boxSizing = 'border-box';
    element.style.minWidth='0';element.style.minHeight='0';element.style.flexShrink='0';
    element.style.borderStyle = 'solid';
    element.style.borderWidth = '0px';
    const mappings = new Map(), unsupported = [];
    for (const [key, value] of Object.entries(values || {})) {
      let property = key, assigned = value;
      if (pixels.has(key) || /^padding(Top|Bottom|Left|Right)$/.test(key)) assigned = `${value}px`;
      else if (direct.has(key)) assigned = String(value);
      else if (key === 'align' || key === 'mainAlign') {
        property = key === 'align' ? 'alignItems' : 'justifyContent';
        assigned = alignment[value];
      } else if (key === 'flex') { property = 'flexGrow'; assigned = String(value);element.style.flexShrink='1';element.style.flexBasis='0px'; }
      else if (key === 'controlSize' || key === 'checkColor') {
        const controls=[...element.querySelectorAll('input')];
        if(!controls.length){unsupported.push(key);continue;}
        for(const input of controls)if(key==='controlSize'){input.style.width=`${value}px`;input.style.height=`${value}px`;}else input.style.accentColor=value;
        mappings.set(key,{controls,expected:value});continue;
      }
      else if(['trackHeight','offsetX','offsetY','viewportInset'].includes(key)){
        const cssName={'trackHeight':'--shared-track-height','offsetX':'--shared-offset-x','offsetY':'--shared-offset-y','viewportInset':'--shared-viewport-inset'}[key];
        element.style.setProperty(cssName,`${value}px`);mappings.set(key,{customProperty:cssName,expected:value});continue;
      }
      else if(key==='backdropColor'){
        if(!backdropRuleInstalled){const rules=document.createElement('style');rules.textContent='dialog[data-ui-kind="overlay"]::backdrop{background:var(--shared-backdrop-color)}';document.head.appendChild(rules);backdropRuleInstalled=true;}
        element.style.setProperty('--shared-backdrop-color',value);mappings.set(key,{customProperty:'--shared-backdrop-color',color:true,expected:value});continue;
      }
      else if (key === 'shape') {
        property = value === 'circle' ? 'borderRadius' : 'clipPath';
        assigned = value === 'circle' ? '50%' : value === 'diamond' ? 'polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%)' : undefined;
      } else if (key === 'overflow' && value === 'ellipsis') {
        property = 'textOverflow'; assigned = 'ellipsis';
        element.style.overflow = 'hidden'; element.style.whiteSpace = 'nowrap';
      } else { unsupported.push(key); continue; }
      if (assigned === undefined) { unsupported.push(key); continue; }
      element.style[property] = assigned;
      mappings.set(key, {property, expected: value});
    }
    records.set(element, {mappings, unsupported});
  }

  const imageRequests=new Map(),decodedImages=new Map(),imageQueue=[];
  const imageCosts=new Map(),IMAGE_BUDGET=64*1024*1024;let decodedBytes=0;
  let activeImages=0;
  function drainImages(){while(activeImages<6&&imageQueue.length){const job=imageQueue.shift();activeImages++;job().finally(()=>{activeImages--;drainImages();});}}
  function imageResource(source){
    if(imageRequests.has(source))return imageRequests.get(source);
    const promise=new Promise((resolve,reject)=>{
      imageQueue.push(async()=>{
        let failure;
        for(let attempt=0;attempt<3;attempt++){
          let url;
          try{
            const response=await fetch(source+(attempt?(source.includes('?')?'&':'?')+'retry='+attempt:''));
            if(!response.ok)throw Error('Bundled image returned '+response.status);
            const blob=await response.blob();url=URL.createObjectURL(blob);
            const probe=new Image();probe.src=url;await probe.decode();decodedImages.set(source,url);
            const cost=(probe.naturalWidth||64)*(probe.naturalHeight||64)*4+(blob.size||0);imageCosts.set(source,cost);decodedBytes+=cost;
            while(decodedImages.size>2048||decodedBytes>IMAGE_BUDGET){const oldest=decodedImages.keys().next().value;URL.revokeObjectURL(decodedImages.get(oldest));decodedImages.delete(oldest);decodedBytes-=imageCosts.get(oldest)||0;imageCosts.delete(oldest);imageRequests.delete(oldest);}
            resolve(url);return;
          }catch(error){if(url)URL.revokeObjectURL(url);failure=error;if(attempt<2)await new Promise(done=>setTimeout(done,250*(attempt+1)));}
        }
        imageRequests.delete(source);reject(failure);
      });drainImages();
    });
    imageRequests.set(source,promise);return promise;
  }
  const imageSources=new WeakMap();
  function preloadImages(sources){
    return Promise.allSettled([...new Set(sources)].slice(0,128).map(imageResource));
  }
  function loadImage(element,source,onFailure){
    imageSources.set(element,source);
    if(decodedImages.has(source)){const cached=decodedImages.get(source);decodedImages.delete(source);decodedImages.set(source,cached);element.src=cached;element.style.opacity='1';return Promise.resolve();}
    if(!element.src)element.style.opacity='0';
    return imageResource(source).then(async url=>{
      if(imageSources.get(element)!==source)return;
      element.src=url;await element.decode();
      if(imageSources.get(element)===source)element.style.opacity='1';
    }).catch(error=>{
      if(imageSources.get(element)!==source)return;
      global.AppDiagnostics?.report(error,{phase:'image-load',asset:source});onFailure?.();
    });
  }
  function decorate(element, node, children) {
    ensureControlsStyle();
    element.dataset.uiNode = node.id;
    element.dataset.uiInstance = node.instanceId;
    element.dataset.uiKind = node.kind;
    if (node.accessibilityLabel) element.setAttribute('aria-label', node.accessibilityLabel);
    if (node.style?.overflow==='ellipsis'&&node.text)element.title=node.text;
    if(node.kind==='image')element.title=node.accessibilityLabel||node.source;
    if(node.tooltip)element.title=node.tooltip;
    if(node.live){element.setAttribute('role','status');element.setAttribute('aria-live',node.live);element.setAttribute('aria-atomic','true');}
    style(element, node.style);
    for (const child of children) element.appendChild(child);
    return element;
  }

  function image(node) {
    if (node.source === 'diamond') {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 44 44'); svg.setAttribute('role', 'img');
      const path = document.createElementNS(svg.namespaceURI, 'path');
      path.setAttribute('d', 'M22 1 43 22 22 43 1 22Z M22 9 35 22 22 35 9 22Z');
      path.setAttribute('fill', 'none'); path.setAttribute('stroke', 'currentColor');
      path.setAttribute('stroke-width', '1.5'); svg.appendChild(path);
      return svg;
    }
    if (!/^[A-Za-z0-9_-]+$/.test(node.source)) throw new Error('Invalid champion asset key');
    const element = document.createElement('span');
    element.setAttribute('role', 'img');
    element.setAttribute('aria-label', node.accessibilityLabel || node.source);
    element.style.display = 'inline-block';
    element.style.position = 'relative';
    const icon = node.source === 'backArrow' || node.source === 'historyEmblem';
    if (!icon) element.style.background = 'center / cover url("/assets/portrait-placeholder.svg")';
    const portrait = document.createElement('img');
    portrait.alt = ''; portrait.setAttribute('aria-hidden', 'true');
    portrait.style.cssText = 'display:block;width:100%;height:100%;object-fit:cover;opacity:0';
    portrait.decoding = 'async';
    const source = node.source === 'backArrow' ? '/assets/back-arrow.svg' : node.source === 'historyEmblem' ? '/assets/app-icon.svg' : `/assets/champions/${node.source}.png`;
    loadImage(portrait,source);element.appendChild(portrait);
    return element;
  }

  const primitives = {
    stack(node, children) {
      const element=document.createElement('div');element.style.position='relative';element.style.display='grid';
      element.style.gridTemplateColumns='minmax(0, 1fr)';element.style.gridTemplateRows='minmax(0, 1fr)';
      for(const child of children)child.style.gridArea='1 / 1';
      return decorate(element,node,children);
    },
    scroll(node, children) {const element=document.createElement('div');element.style.overflow='auto';return decorate(element,node,children);},
    plot(node, children, dispatch, events) {
      const element=document.createElement('div'), resources=renderOptions.resources || {};
      const source=resources[node.dataResource];
      if(!source)throw new Error(`Missing shared plot resource ${node.dataResource}`);
      const packet=typeof source==='function'?source():source, geometry=node.geometry;
      if(!geometry)throw new Error('Shared plot requires geometry');
      const namespace='http://www.w3.org/2000/svg';
      const svg=document.createElementNS(namespace,'svg');svg.style.width='100%';svg.style.display='block';
      svg.setAttribute('role','img');svg.setAttribute('aria-label',node.accessibilityLabel || 'Match timeline');element.appendChild(svg);
      function draw(width){
        svg.replaceChildren();
        const height=width>=geometry.wideBreakpoint?geometry.heightWide:geometry.height;
        svg.setAttribute('viewBox',`0 0 ${width} ${height}`);svg.style.height=`${height}px`;
        const left=geometry.left,right=width-geometry.right,top=geometry.top,bottom=height-geometry.bottom-(packet.showEliminations?geometry.eliminationTrackHeight:0);
        const start=packet.rangeStart,end=packet.rangeEnd,axis=SharedUI.axisScale(packet.valueMode,packet.yMax,geometry.ticks,geometry.maxPadding),max=axis.maximum;
        const x=time=>left+(time-start)/Math.max(0.001,end-start)*(right-left),y=value=>bottom-value/max*(bottom-top);
        function add(tag,attributes,text){const item=document.createElementNS(namespace,tag);for(const [key,value]of Object.entries(attributes))item.setAttribute(key,String(value));if(text!==undefined)item.textContent=String(text);svg.appendChild(item);return item;}
        for(const value of axis.ticks){
          const at=y(value);
          add('line',{x1:left,x2:right,y1:at,y2:at,stroke:geometry.gridColor,'stroke-width':1});
          add('text',{x:left-geometry.axisTickLabelInset,y:at+geometry.valueTickBaselineOffset,fill:geometry.tickColor,'font-family':geometry.fontFamily,'font-size':geometry.fontSize,'text-anchor':'end'},global.SharedUI.formatAxisTick(value,packet.valueMode));
        }
        for(let i=0;i<=geometry.ticks;i++){
          const time=start+i/geometry.ticks*(end-start),px=x(time);
          add('text',{x:px,y:bottom+geometry.axisTickOffset,fill:geometry.tickColor,'font-family':geometry.fontFamily,'font-size':geometry.fontSize,'text-anchor':'middle'},`${Math.floor(time/60)}:${String(Math.floor(time%60)).padStart(2,'0')}`);
        }
        add('text',{x:(left+right)/2,y:height-(packet.showEliminations?geometry.eliminationTrackHeight:0)-geometry.axisCaptionOffset,fill:geometry.captionColor,'font-family':geometry.fontFamily,'font-size':geometry.fontSize,'text-anchor':'middle'},node.caption);
        add('line',{x1:left,x2:right,y1:bottom,y2:bottom,stroke:geometry.baselineColor});
        const clipId=`plot-clip-${++renderSequence}`;
        const defs=add('defs',{}),clip=document.createElementNS(namespace,'clipPath'),rect=document.createElementNS(namespace,'rect');clip.id=clipId;
        for(const [key,value]of Object.entries({x:left,y:top,width:right-left,height:bottom-top}))rect.setAttribute(key,String(value));clip.appendChild(rect);defs.appendChild(clip);
        for(const curve of packet.curves || []){
          if(packet.enabledIds && !packet.enabledIds.includes(curve.id))continue;
          const points=curve.points || [];
          const path=points.map((point,index)=>`${index?'L':'M'}${x(point.time).toFixed(2)},${y(point.value).toFixed(2)}`).join(' ');
          const line={d:path,fill:'none','clip-path':`url(#${clipId})`,'vector-effect':'non-scaling-stroke'};
          const coreWidth=geometry.teamCoreWidth??1,padding=geometry.playerOutlineWidth??2;
          add('path',{...line,stroke:curve.color,'stroke-width':curve.teamColor?coreWidth+padding*2:geometry.strokeWidth});
          if(curve.teamColor)add('path',{...line,stroke:curve.teamColor,'stroke-width':coreWidth});
        }
        if(packet.showEliminations){
          add('rect',{x:left,y:bottom+geometry.railBackgroundOffset,width:right-left,height:geometry.railHeight,fill:geometry.railColor});
          add('text',{x:left+geometry.railLabelInset,y:bottom+geometry.railLabelBaselineOffset,fill:geometry.gold,'font-family':geometry.fontFamily,'font-size':geometry.railLabelFontSize},geometry.railLabel);
          const buckets=new Map();for(const event of packet.eliminations || []){if(event.time<start||event.time>end)continue;const key=Math.floor(event.time/geometry.eventBucketSeconds);if(!buckets.has(key))buckets.set(key,[]);buckets.get(key).push(event);}
          for(const [key,items]of buckets){
            const bucketStart=Math.max(start,key*geometry.eventBucketSeconds),bucketEnd=Math.min(end,(key+1)*geometry.eventBucketSeconds);
            const time=(bucketStart+bucketEnd)/2,cx=x(time),cy=bottom+geometry.markerOffset;
            add('circle',{cx,cy,r:geometry.markerBaseDiameter/2*Math.sqrt(items.length),fill:geometry.gold});
            const hit=add('circle',{cx,cy,r:Math.max(geometry.markerHitDiameter/2,geometry.markerBaseDiameter/2*Math.sqrt(items.length)),fill:'transparent',tabindex:0,role:'button','aria-label':`${items.length} eliminations`});
            hit.addEventListener('pointerenter',()=>events.markerEnter?.(time));hit.addEventListener('pointerleave',()=>events.markerLeave?.(null));
            hit.addEventListener('click',event=>{event.stopPropagation();events.lockSnapshot?.(time);});
            hit.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();events.lockSnapshot?.(time);}});
            hit.addEventListener('focus',()=>events.markerEnter?.(time));hit.addEventListener('blur',()=>events.markerLeave?.(null));
          }
        }
        svg.onpointermove=event=>{lastPointer={x:event.clientX,y:event.clientY};const bounds=svg.getBoundingClientRect(),position=(event.clientX-bounds.left)*width/Math.max(1,bounds.width);const time=start+Math.max(0,Math.min(1,(position-left)/(right-left)))*(end-start);events.pointerMove?.(time);};
        svg.onclick=event=>{lastPointer={x:event.clientX,y:event.clientY};const bounds=svg.getBoundingClientRect(),position=(event.clientX-bounds.left)*width/Math.max(1,bounds.width);events.lockSnapshot?.(start+Math.max(0,Math.min(1,(position-left)/(right-left)))*(end-start));};
        svg.onpointerleave=()=>events.pointerLeave?.(null);
      }
      draw(1000);
      if(global.ResizeObserver){let previous=0;const observer=new ResizeObserver(entries=>{const width=Math.round(entries[0].contentRect.width);if(width>0&&width!==previous){previous=width;draw(width);}});observer.observe(element);observers.set(element,observer);}
      return decorate(element,node,children);
    },
    textInput(node, children, dispatch) {
      const element=document.createElement('input');element.type=node.inputType || 'text';
      element.value=node.value ?? '';element.placeholder=node.placeholder || '';element.disabled=node.disabled===true;
      element.addEventListener('input',()=>dispatch(element.value));return decorate(element,node,children);
    },
    checkbox(node, children, dispatch) {
      const element=document.createElement('label'),input=document.createElement('input');input.type='checkbox';
      input.checked=node.checked===true;input.disabled=node.disabled===true;
      if(node.accessibilityLabel)input.setAttribute('aria-label',node.accessibilityLabel);
      input.addEventListener('change',()=>dispatch(input.checked));element.appendChild(input);
      if(node.text!==undefined)element.appendChild(document.createTextNode(node.text));
      element.style.display='inline-flex';element.style.alignItems='center';return decorate(element,node,children);
    },
    slider(node, children, dispatch) {
      ensureControlsStyle();
      const element=document.createElement('input');element.type='range';
      for(const [attribute,key]of [['min','minimum'],['max','maximum'],['step','step'],['value','value']])if(node[key]!==undefined)element[attribute]=String(node[key]);
      element.disabled=node.disabled===true;element.addEventListener('input',()=>dispatch(Number(element.value)));
      return decorate(element,node,children);
    },
    overlay(node, children, dispatch, events) {
      const element=document.createElement(node.modal?'dialog':'div');element.hidden=node.open===false;
      element.style.zIndex='20';
      element.style.position=node.placement==='center'?'fixed':'absolute';
      if(node.placement==='center'){element.style.left='50%';element.style.top='50%';element.style.transform='translate(-50%, -50%)';}
      else {if(node.x!==undefined)element.style.left=`${node.x}px`;if(node.y!==undefined)element.style.top=`${node.y}px`;}
      element.style.pointerEvents=node.pointerTransparent?'none':'auto';
      if(node.modal){
        element.setAttribute('role','dialog');element.setAttribute('aria-modal','true');element.style.margin='0';
        element.addEventListener('cancel',event=>{if(events.cancel){event.preventDefault();events.cancel();}});
        if(node.open)queueMicrotask(()=>{if(element.isConnected&&!element.open)element.showModal();});
      }
      decorate(element,node,children);
      if(node.style?.viewportInset!==undefined){
        element.style.maxInlineSize='calc(100vw - 2 * var(--shared-viewport-inset))';
        element.style.maxBlockSize='calc(100vh - 2 * var(--shared-viewport-inset))';
        element.style.overflow='auto';
      }
      if(node.placement==='plotCursor'){
        element.style.position='fixed';
        const pointer=renderOptions.pointer || lastPointer;
        requestAnimationFrame(()=>{
          const inset=parseFloat(element.style.getPropertyValue('--shared-viewport-inset'))||0;
          const dx=parseFloat(element.style.getPropertyValue('--shared-offset-x'))||0,dy=parseFloat(element.style.getPropertyValue('--shared-offset-y'))||0;
          const bounds=element.getBoundingClientRect();
          element.style.left=`${Math.max(inset,Math.min((pointer?.x||inset)+dx,global.innerWidth-bounds.width-inset))}px`;
          element.style.top=`${Math.max(inset,Math.min((pointer?.y||inset)+dy,global.innerHeight-bounds.height-inset))}px`;
        });
      }
      return element;
    },
    row(node, children) {
      const element = document.createElement('div'); element.style.display = 'flex'; element.style.flexDirection = 'row';
      return decorate(element, node, children);
    },
    column(node, children) {
      const element = document.createElement('div'); element.style.display = 'flex'; element.style.flexDirection = 'column';

      return decorate(element, node, children);
    },
    text(node, children) {
      const element = document.createElement('span'); element.textContent = node.text;
      return decorate(element, node, children);
    },
    spacer(node, children) { return decorate(document.createElement('div'), node, children); },
    image(node, children) {
      let element;
      if (node.source === 'diamond') {
        element = document.createElement('div'); element.setAttribute('role', 'img');
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', '0 0 44 44'); svg.style.width = '100%'; svg.style.height = '100%';
        const mark = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        mark.setAttribute('d', 'M22 8 L33 22 L22 36 L11 22 Z M22 14 L28 22 L22 30 L16 22 Z');
        mark.setAttribute('fill', 'currentColor'); mark.setAttribute('fill-rule', 'evenodd'); svg.appendChild(mark); element.appendChild(svg);
      } else {
        if (typeof node.source !== 'string' || !/^[A-Za-z0-9_]+$/.test(node.source)) throw new Error('Invalid champion asset key');
        element = document.createElement('img'); element.src = node.source === 'backArrow' ? '/assets/back-arrow.svg' : `/assets/champions/${node.source}.png`;
        element.alt = node.accessibilityLabel || node.source; element.style.objectFit = 'cover';
      }
      return decorate(element, node, children);
    },
    row(node, children) {
      const element = document.createElement('div'); element.style.display = 'flex'; element.style.flexDirection = 'row';
      return decorate(element, node, children);
    },
    column(node, children) {
      const element = document.createElement('div'); element.style.display = 'flex'; element.style.flexDirection = 'column';
      return decorate(element, node, children);
    },
    text(node, children) {
      const element = document.createElement('span'); element.textContent = node.text;
      return decorate(element, node, children);
    },
    image(node, children) { return decorate(image(node), node, children); },
    spacer(node, children) { return decorate(document.createElement('div'), node, children); },
    button(node, children, dispatch) {
      const element = document.createElement('button'); element.type = 'button';
      element.style.font = 'inherit'; element.style.cursor = node.disabled ? 'default' : 'pointer';
      element.disabled = node.disabled === true;
      if (node.text !== undefined) element.textContent = node.text;
      element.addEventListener('click', () => dispatch());
      return decorate(element, node, children);
    },
    choice(node, children, dispatch) {
      let element;
      if (node.presentation === 'select') {
        element = document.createElement('select');
        element.disabled = node.disabled === true;
        for (const item of node.options) {
          const option = document.createElement('option'); option.value = String(item.value);
          option.textContent = item.label; option.disabled = item.disabled === true;
          option.selected = String(node.selected) === String(item.value); element.appendChild(option);
        }
        element.addEventListener('change', () => {
          const selected = node.options.find(item => String(item.value) === element.value);
          if (selected) dispatch(selected.value);
        });
      } else if (node.presentation === 'radio') {
        element = document.createElement('div'); element.setAttribute('role', 'radiogroup');
        element.style.display = 'flex'; element.style.alignItems = node.direction==='column'?'flex-start':'center';element.style.flexDirection=node.direction || 'row';
        for (const item of node.options) {
          const label = document.createElement('label'); label.style.display = 'inline-flex'; label.style.alignItems = 'center'; label.style.gap = '6px';
          const input = document.createElement('input'); input.type = 'radio'; input.name = `${radioNamespace}-${node.id}`;
          input.value = String(item.value); input.checked = String(node.selected) === String(item.value);
          input.disabled = node.disabled === true || item.disabled === true;
          input.addEventListener('change', () => { if (input.checked) dispatch(item.value); });
          label.append(input, document.createTextNode(item.label)); element.appendChild(label);
        }
      } else throw new Error(`Unsupported choice presentation ${node.presentation}`);
      return decorate(element, node, children);
    }
  };

  function canonicalColor(value) {
    const probe = document.createElement('span'); probe.style.color = value;
    return probe.style.color;
  }

  function readStyle(element, key, mapping) {
    if(mapping.customProperty){const value=element.style.getPropertyValue(mapping.customProperty);return mapping.color?(canonicalColor(value)===canonicalColor(mapping.expected)?mapping.expected:value):Number.parseFloat(value);}
    if(mapping.controls){
      const value=mapping.expected;
      const okay=mapping.controls.every(input=>key==='controlSize'?input.style.width===`${value}px`&&input.style.height===`${value}px`:canonicalColor(input.style.accentColor)===canonicalColor(value));
      return okay?value:null;
    }
    const actual = element.style[mapping.property], expected = mapping.expected;
    if (pixels.has(key) || /^padding(Top|Bottom|Left|Right)$/.test(key)) return actual.endsWith('px') ? Number.parseFloat(actual) : actual;
    if (['fontWeight','flex','opacity','lineHeight'].includes(key)) return Number(actual);
    if (key === 'color' || key === 'background' || key === 'borderColor') {
      return canonicalColor(actual) === canonicalColor(expected) ? expected : actual;
    }
    if (key === 'fontFamily') return actual.replaceAll('"', '') === expected ? expected : actual;
    if (key === 'align' || key === 'mainAlign') return Object.keys(alignment).find(name => alignment[name] === actual) || actual;
    if (key === 'shape') return actual === (expected === 'circle' ? '50%' : 'polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%)') ? expected : actual;
    if (key === 'overflow') return actual === 'ellipsis' && element.style.overflow === 'hidden' && element.style.whiteSpace === 'nowrap' ? 'ellipsis' : actual;
    return actual;
  }

  function trace(root) {
    const elements = [root, ...root.querySelectorAll('[data-ui-instance]')];
    return elements.filter(element => records.has(element)).map(element => {
      const {mappings, unsupported} = records.get(element), appliedStyle = {};
      for (const [key, mapping] of mappings) appliedStyle[key] = readStyle(element, key, mapping);
      return {instanceId: element.dataset.uiInstance, appliedStyle, unsupported: [...unsupported]};
    });
  }

  let assetTooltip = null, tooltipAnchor = null;
  function hideAssetTooltip() {
    assetTooltip?.remove();assetTooltip=null;
    tooltipAnchor?.removeAttribute('aria-describedby');tooltipAnchor=null;
  }
  function bindTooltip(anchor, entry) {
    anchor.tabIndex=0;
    anchor.removeAttribute('title');
    function show() {
      hideAssetTooltip();tooltipAnchor=anchor;
      const tip=document.createElement('div');assetTooltip=tip;tip.id='asset-tooltip';tip.setAttribute('role','tooltip');
      Object.assign(tip.style,{position:'fixed',zIndex:'1000',width:'310px',maxWidth:'calc(100vw - 24px)',padding:'12px',background:'#071923',border:'1px solid #c8aa6e',boxShadow:'0 8px 28px #000a',color:'#d7d1c0',font:'13px Spiegel,Segoe UI,sans-serif',lineHeight:'1.45',pointerEvents:'none'});
      const heading=document.createElement('div');Object.assign(heading.style,{display:'flex',alignItems:'center',gap:'10px',marginBottom:'8px'});
      if(entry.icon){const image=document.createElement('img');image.alt='';Object.assign(image.style,{width:'38px',height:'38px',objectFit:'cover',border:'1px solid #785a28'});loadImage(image,entry.icon);heading.append(image);}
      const title=document.createElement('strong');title.textContent=entry.name;title.style.color='#f0e6d2';title.style.fontSize='15px';heading.append(title);tip.append(heading);
      const description=document.createElement('div');description.textContent=entry.description || 'No description provided in the bundled metadata.';description.style.whiteSpace='pre-line';tip.append(description);
      if(entry.statistics?.length){
        const section=document.createElement('div');Object.assign(section.style,{borderTop:'1px solid #33454b',marginTop:'10px',paddingTop:'8px'});
        if(entry.ownerLabel){const owner=document.createElement('small');owner.textContent=entry.ownerLabel;owner.style.color='#c8aa6e';section.append(owner);}
        for(const statistic of entry.statistics){
          const row=document.createElement('div');Object.assign(row.style,{display:'flex',justifyContent:'space-between',gap:'12px',marginTop:'5px'});
          const label=document.createElement('span');label.textContent=statistic.label;const amount=document.createElement('strong');amount.textContent=statistic.value;amount.style.color='#f0e6d2';row.append(label,amount);section.append(row);
          if(statistic.detail){const detail=document.createElement('small');detail.textContent=statistic.detail;Object.assign(detail.style,{display:'block',color:'#9da9a8',marginTop:'3px'});section.append(detail);}
        }
        tip.append(section);
      }
      if(entry.metadataVersion){const patch=document.createElement('small');patch.textContent='Metadata patch '+entry.metadataVersion;patch.style.color='#a09b8c';tip.append(patch);}
      document.body.append(tip);anchor.setAttribute('aria-describedby',tip.id);
      const rect=anchor.getBoundingClientRect(),bounds=tip.getBoundingClientRect();
      tip.style.left=Math.max(12,Math.min(rect.left,global.innerWidth-bounds.width-12))+'px';
      tip.style.top=(rect.top-bounds.height-9>=12?rect.top-bounds.height-9:Math.min(rect.bottom+9,global.innerHeight-bounds.height-12))+'px';
    }
    anchor.addEventListener('mouseenter',show);anchor.addEventListener('mouseleave',hideAssetTooltip);
    anchor.addEventListener('focus',show);anchor.addEventListener('blur',hideAssetTooltip);
    anchor.addEventListener('click',show);
  }
  global.addEventListener?.('scroll',hideAssetTooltip,true);
  global.addEventListener?.('keydown',event=>{if(event.key==='Escape')hideAssetTooltip();});
  global.SharedDOM = Object.freeze({
    render(name, context, actions, options = {}) {
      if (!global.SharedUI) throw new Error('Load generated/web_ui.js before shared_dom.js');
      radioNamespace = `shared-ui-${++renderSequence}`;
      renderOptions = options;
      return global.SharedUI.renderComponent(name, context, {primitives, actions});
    },
    trace,loadImage,preloadImages,bindTooltip,
    dispose(root) {
      hideAssetTooltip();
      for(const element of [root,...root.querySelectorAll('[data-ui-instance]')]){observers.get(element)?.disconnect();observers.delete(element);}
    }
  });
})(globalThis);
