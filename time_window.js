/* Shared match-time selection. Programmatic updates never emit changes. */
(() => {
  'use strict';
  const mounted=new WeakMap(),instances=new Set();
  const clock=t=>`${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,'0')}`;
  function mount(target,options){
    mounted.get(target)?.dispose();
    const duration=Math.max(.001,Number(options.duration)||.001),minimum=Math.min(1,duration);
    let from=0,until=duration,frame=0,disposed=false;
    const node=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    if(!document.getElementById('match-time-window-style')){
      const style=node('style','');style.id='match-time-window-style';style.textContent='.mtw{width:100%;min-width:0;color:#c8aa6e;font:12px Spiegel,Segoe UI,sans-serif}.mtw-labels{display:flex;justify-content:space-between;font-variant-numeric:tabular-nums;color:#a09b8c}.mtw-rail{position:relative;height:30px;margin:4px 10px 8px;background:linear-gradient(transparent 12px,#263d47 12px,#263d47 18px,transparent 18px);touch-action:none}.mtw .mtw-band{position:absolute;top:6px;height:18px;min-width:1px;padding:0;background:#c8aa6e38;border:1px solid #c8aa6e;cursor:grab;touch-action:none;border-radius:0}.mtw .mtw-band:active{cursor:grabbing}.mtw .mtw-handle{position:absolute;top:0;width:18px;height:30px;padding:0;transform:translateX(-50%);border:1px solid #c8aa6e;background:#132a35;color:#f0e6d2;cursor:ew-resize;touch-action:none;z-index:1;border-radius:0;font:18px/1 sans-serif}.mtw button:focus-visible{outline:2px solid #f0e6d2;outline-offset:2px}';document.head.append(style);
    }
    const root=node('div','mtw'),labels=node('div','mtw-labels'),startLabel=node('time',''),endLabel=node('time',''),rail=node('div','mtw-rail');labels.append(startLabel,endLabel);
    const band=node('button','mtw-band'),left=node('button','mtw-handle','‹'),right=node('button','mtw-handle','›');rail.append(band,left,right);root.append(labels,rail);target.replaceChildren(root);
    const controls=[[band,'move','Move'],[left,'start','Start of'],[right,'end','End of']];
    function paint(){
      startLabel.textContent=clock(from);endLabel.textContent=clock(until);band.style.left=from/duration*100+'%';band.style.width=(until-from)/duration*100+'%';left.style.left=from/duration*100+'%';right.style.left=until/duration*100+'%';
      for(const [control,value,min,max]of [[band,from,0,Math.max(0,duration-(until-from))],[left,from,0,until-minimum],[right,until,from+minimum,duration]]){control.setAttribute('aria-valuemin',min);control.setAttribute('aria-valuemax',max);control.setAttribute('aria-valuenow',value);control.setAttribute('aria-valuetext',control===band?`${clock(from)} to ${clock(until)}`:clock(value));}
    }
    function setRange(start,end){if(disposed)return;if(frame){cancelAnimationFrame(frame);frame=0;}from=Math.max(0,Math.min(duration-minimum,Number.isFinite(start)?start:0));until=Math.max(from+minimum,Math.min(duration,Number.isFinite(end)?end:duration));paint();}
    function emit(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;if(!disposed)options.onChange?.(from,until);});}
    function change(kind,start,end,delta){if(kind==='move'){const width=end-start;from=Math.max(0,Math.min(duration-width,start+delta));until=from+width;}else if(kind==='start')from=Math.max(0,Math.min(end-minimum,start+delta));else until=Math.min(duration,Math.max(start+minimum,end+delta));paint();emit();}
    for(const [control,kind,prefix]of controls){
      control.type='button';control.setAttribute('role','slider');control.setAttribute('aria-label',`${prefix} ${options.label||'match time window'}`);control.setAttribute('aria-orientation','horizontal');let drag=null;
      control.onpointerdown=e=>{if(e.button!==undefined&&e.button!==0)return;e.preventDefault();control.focus();drag={id:e.pointerId,x:e.clientX,from,until,width:rail.getBoundingClientRect().width};control.setPointerCapture(e.pointerId);};
      function move(e){if(drag&&e.pointerId===drag.id&&drag.width>0)change(kind,drag.from,drag.until,(e.clientX-drag.x)/drag.width*duration);}
      control.onpointermove=move;control.onpointerup=e=>{if(!drag||e.pointerId!==drag.id)return;move(e);drag=null;if(control.hasPointerCapture(e.pointerId))control.releasePointerCapture(e.pointerId);};control.onpointercancel=control.onlostpointercapture=()=>{drag=null;};
      control.onkeydown=e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key))return;e.preventDefault();const value=kind==='end'?until:from,delta=e.key==='Home'?-value:e.key==='End'?duration-value:['ArrowLeft','ArrowDown'].includes(e.key)?-(e.shiftKey?30:5):(e.shiftKey?30:5);change(kind,from,until,delta);};
    }
    setRange(options.from,options.until);
    const api={target,setRange,dispose(){if(disposed)return;disposed=true;if(frame)cancelAnimationFrame(frame);frame=0;for(const [control]of controls)control.onpointerdown=control.onpointermove=control.onpointerup=control.onpointercancel=control.onlostpointercapture=control.onkeydown=null;if(mounted.get(target)===api)mounted.delete(target);instances.delete(api);}};mounted.set(target,api);instances.add(api);return api;
  }
  window.MatchTimeWindow={mount,dispose(root){for(const instance of [...instances])if(root===instance.target||root.contains(instance.target))instance.dispose();}};
})();
