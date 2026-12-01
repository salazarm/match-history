/* Match scoreboard and player details, using only recorded match observations. */
(() => {
  'use strict';
  const states = new WeakMap();
  let sharedCatalog=null,catalogRequest=null;
  function catalog() {
    if(sharedCatalog)return Promise.resolve(sharedCatalog);
    if(!catalogRequest)catalogRequest=fetch('/assets/match-catalog.json').then(async response=>{
      if(!response.ok)throw Error(`Match catalog could not be loaded (${response.status}).`);
      const value=await response.json();sharedCatalog=value;return value;
    }).catch(error=>{catalogRequest=null;globalThis.AppDiagnostics?.report(error,{phase:'loadout-catalog'});throw error;});
    return catalogRequest;
  }
  async function prepare(data) {
    let metadata;try{metadata=await catalog();}catch{metadata=null;}
    const sources=(data.players||[]).map(p=>`/assets/champions/${encodeURIComponent(p.champion)}.png`);
    for(const key of ['damage','taken','mitigated','healing','shield','cc','gold','cs'])sources.push(`/assets/metrics/${key}.svg`);
    const details=data.advancedStats?.details||data.matchDetails;
    for(const player of details?.players||[])for(const kind of ['items','spells','augments'])for(const id of player[kind]||[]){
      const icon=metadata?.[kind]?.[String(id)]?.icon;
      if(icon?.startsWith('/assets/'))sources.push(icon);else if(icon?.startsWith('assets/'))sources.push('/'+icon);
    }
    await SharedDOM.preloadImages(sources);
  }
  const metricOptions = [
    ['damage', 'Champion damage', 'totalDamageDealtToChampions'],
    ['taken', 'Damage taken', 'totalDamageTaken'],
    ['mitigated', 'Mitigated damage', 'damageSelfMitigated'],
    ['healing', 'Healing', 'totalHeal'],
    ['shield', 'Shielding teammates', 'totalDamageShieldedOnTeammates'],
    ['cc', 'CC duration', 'timeCCingOthers']
  ];
  const el = (tag, text, cls) => {
    const result = document.createElement(tag);
    if (text !== undefined) result.textContent = text;
    if (cls) result.className = cls;
    return result;
  };
  function metricIcon(metric) {
    const image=el('img',undefined,'mo-metric-icon');SharedDOM.loadImage(image,`/assets/metrics/${metric}.svg`);image.alt='';image.setAttribute('aria-hidden','true');return image;
  }
  const number = value => Number.isFinite(value) ? Math.floor(value).toLocaleString() : '—';
  const clock = value => Number.isFinite(value) ? `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}` : '—';
  function mount(root, data, actions = {}) {
    if (!document.getElementById('match-overview-style')) {
      const style = el('style'); style.id = 'match-overview-style';
      style.textContent = `
      .mo{color:#f0e6d2;font:13px Arial,sans-serif;width:100%;margin:auto}.mo *{box-sizing:border-box}.mo h2,.mo h3{font-family:Georgia,serif;margin:0}.mo h2{font-size:22px}.mo h3{font-size:16px}.mo-muted{color:#a09b8c;line-height:1.5}.mo-header{display:flex;justify-content:space-between;align-items:start;gap:12px;margin-bottom:12px}.mo-header p{margin:4px 0}.mo button,.mo select{font:inherit;color:#f0e6d2;background:#091a23;border:1px solid #785a28;border-radius:2px;padding:6px}.mo button{cursor:pointer}.mo button:hover,.mo button:focus-visible,.mo select:focus-visible{outline:2px solid #c8aa6e;outline-offset:1px}.mo button:disabled{opacity:.55;cursor:wait}.mo-controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:10px 0}.mo-controls label{display:flex;gap:6px;align-items:center;color:#c8aa6e}.mo-message{margin:8px 0;color:#a09b8c}.mo-error{color:#ffabb1}.mo-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(260px,320px);gap:14px;align-items:start}.mo-grid:not(.mo-open){grid-template-columns:minmax(0,1fr)}.mo-scoreboard{min-width:0;overflow:auto}.mo-team{margin-bottom:14px;border:1px solid #243943}.mo-teamhead{display:flex;justify-content:space-between;align-items:center;padding:7px 10px;background:#102633;color:#81d6d1;font-weight:700}.mo-team-red .mo-teamhead{color:#ef9ca7;background:#2c1b25}.mo-teamhead small{font-weight:400;color:#a09b8c}.mo-table{width:100%;border-collapse:collapse;min-width:1000px;table-layout:fixed}.mo-table th{text-align:left;color:#a09b8c;font-size:10px;text-transform:uppercase;padding:5px}.mo-table th:first-child{width:20%}.mo-table th:nth-child(2){width:10%}.mo-table th:nth-child(3){width:18%}.mo-table th:nth-child(4){width:9%}.mo-table td{border-top:1px solid #1a303a;padding:4px 5px;vertical-align:middle}.mo-table tr.mo-self{background:#c8aa6e12}.mo-player{display:flex;align-items:center;text-align:left;width:100%;gap:7px;border:0!important;background:transparent!important;padding:0!important;min-width:0}.mo-portrait{width:34px;height:34px;object-fit:cover;flex:none;border:1px solid #785a28;border-radius:50%}.mo-names{min-width:0;overflow:hidden}.mo-names strong,.mo-names small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mo-names small{color:#a09b8c;margin-top:2px}.mo-kda{white-space:nowrap;font-variant-numeric:tabular-nums}.mo-bar{height:5px;background:#27333a;margin-top:4px}.mo-bar span{display:block;height:100%;background:#3aa8a0}.mo-team-red .mo-bar span{background:#c56678}.mo-icons{display:flex;flex-wrap:wrap;gap:2px;min-height:25px}.mo-icon{width:25px;height:25px;display:inline-flex;align-items:center;justify-content:center;background:#1b2930;border:1px solid #51452e;color:#c8aa6e;font-size:9px;overflow:hidden;flex:none}.mo-icon img{width:100%;height:100%;object-fit:cover}.mo-panel{border:1px solid #785a28;background:#091923;padding:12px;min-width:0}.mo-panelhead{display:flex;align-items:start;justify-content:space-between;gap:8px}.mo-panel section{border-top:1px solid #263640;padding-top:10px;margin-top:10px}.mo-panel h4{margin:0 0 7px;color:#c8aa6e;font-size:12px;text-transform:uppercase}.mo-panel p{margin:5px 0}.mo-list{margin:0;padding:0;list-style:none;max-height:180px;overflow:auto}.mo-list li{padding:4px 0;border-bottom:1px solid #1b3039}.mo-list time{color:#c8aa6e;margin-right:7px}.mo-values{font-size:11px;color:#a09b8c;overflow-wrap:anywhere}.mo-panel .mo-icons{margin:5px 0}.mo-meta{font-size:11px}.mo-empty{color:#a09b8c;font-size:12px}@media(max-width:1300px){.mo-grid{grid-template-columns:minmax(0,1fr)!important}.mo-panel{grid-row:1}.mo-header{flex-wrap:wrap}}
      `;
      style.textContent = style.textContent.replace('Arial,sans-serif', "'Spiegel',sans-serif").replace('Georgia,serif', "'Beaufort for LOL',serif");
      style.textContent += '.mo-cycle{display:flex;align-items:center;gap:2px}.mo-cycle button{background:transparent;border:0;padding:3px;color:#c8aa6e;font-size:11px;text-transform:uppercase}.mo-cycle .mo-cycle-arrow{font-size:21px;line-height:1;padding:0 4px}.mo-cycle-label{display:flex;align-items:center;gap:5px;text-align:left;min-width:0}.mo-metric-icon{width:16px;height:16px;object-fit:contain;flex:none;vertical-align:middle}.mo-team-gold{display:inline-flex;align-items:center;gap:4px;margin-right:7px}.mo-cycle button:hover{color:#f0e6d2}';
      style.textContent += '.mo-loadout{display:flex;align-items:center;gap:7px;min-width:max-content}.mo-loadout>.mo-icons{flex-wrap:nowrap;flex:none}.mo-spells{display:flex;flex-direction:column;gap:2px;flex:none}.mo-spells .mo-icon{width:18px;height:18px}.mo-augments{display:flex;gap:3px;margin-left:3px;flex-wrap:nowrap;flex:none}.mo-augments .mo-icon{width:23px;height:23px;border-radius:50%}.mo-augment-silver{border-color:#aab6c1!important}.mo-augment-gold{border-color:#d7b868!important}.mo-augment-prismatic{border-color:#c9a0ec!important}';
      style.textContent += '.mo-player{position:relative;isolation:isolate;min-height:46px;overflow:hidden;border-radius:2px;padding:4px 8px!important;gap:10px}.mo-nameplate-art{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:30% 28%;z-index:0;pointer-events:none}.mo-player::after{content:"";position:absolute;inset:0;z-index:1;background:linear-gradient(90deg,#010a130a 0%,#010a133d 25%,#010a1380 65%,#010a13c2 100%);pointer-events:none}.mo-player .mo-portrait,.mo-player .mo-names{position:relative;z-index:2}.mo-player .mo-portrait{width:38px;height:38px;box-shadow:0 1px 8px #0009}.mo-names{text-shadow:0 1px 2px #000,0 0 5px #000,0 0 9px #000b}.mo-names strong{font-size:14px}.mo-names small{color:#c2bba9}.mo-self .mo-player{box-shadow:inset 2px 0 #c8aa6e}.mo-self .mo-names strong{color:#e5c47f}.mo-player:hover{filter:brightness(1.12)}';
      style.textContent += '.mo-self .mo-portrait{border:2px solid #c8aa6e}.mo-self .mo-names strong,.mo-self .mo-names small{color:#f0e6d2;font-weight:700}.mo-slot-empty{color:#64747b}.mo-slot-unknown{color:#a09b8c}';
      document.head.append(style);
    }
    let state = states.get(data);
    if (!state) {
      state = { metric: 'damage', economy: 'gold', selected: null, details: data.advancedStats?.details || data.matchDetails || null, catalog: sharedCatalog, loading: false, error: '', catalogStarted: false };
      states.set(data, state);
    } else if (data.advancedStats?.details) state.details = data.advancedStats.details;
    else if (!state.details) state.details = data.matchDetails || null;
    state.root = root;
    if(sharedCatalog)state.catalog=sharedCatalog;
    if (!state.catalog && !state.catalogStarted) {
      state.catalogStarted = true;
      catalog().then(value=>{state.catalog=value;state.draw?.();}).catch(()=>{state.catalogStarted=false;});
    }
    async function loadDetails() {
      state.loading = true; state.error = ''; draw();
      try {
        const id = data.matchId || data.file?.replace(/\.rofl$/, '').replace('-', '_');
        if (!id) throw Error('Match ID is unavailable.');
        const response = await fetch(`/api/matches/${encodeURIComponent(id)}/stats`, { method: 'POST' });
        const result = await response.json();
        if (!response.ok) throw Error(result.error || 'Match details could not be loaded.');
        if (result.schema !== 'league-advanced-stats/v1') throw Error('Unsupported match details response.');
        data.advancedStats = result;
        if (!result.details || result.details.schema !== 'league-match-details/v1') throw Error('This match has no recorded build details.');
        state.details = result.details;
      } catch (error) { globalThis.AppDiagnostics?.report(error,{phase:'overview-details'}); state.error = error.message || 'Match details could not be loaded.'; }
      finally { state.loading = false; state.draw?.(); }
    }
    function entry(kind, id) { return state.catalog?.[kind]?.[String(id)] || null; }
    function icon(kind, id, participantId) {
      const value = entry(kind, id), label = value?.name || `${kind.slice(0, -1)} ${id}`;
      const box = el('span', undefined, 'mo-icon'); box.title = value?.description ? `${label} — ${value.description}` : label;
      if(value?.metadataVersion)box.title+=` · Metadata patch ${value.metadataVersion}`;
      box.setAttribute('aria-label', label); box.setAttribute('role', 'img');
      if (value?.icon && (value.icon.startsWith('/assets/') || value.icon.startsWith('assets/'))) {
        const image = el('img');image.alt = '';box.append(image);
        SharedDOM.loadImage(image,value.icon.startsWith('/') ? value.icon : '/' + value.icon,()=>{box.replaceChildren(document.createTextNode(String(id)));box.title=label+' · Icon could not be loaded';});
      } else box.textContent = String(id);
      let statistics,ownerLabel;
      if(['augments','items'].includes(kind)&&participantId!==undefined){
        const player=data.players.find(p=>Number(p.id)===Number(participantId));
        const tracker=kind==='augments'?data.augmentTrackers?.players?.find(p=>Number(p.participantId)===Number(participantId))?.augments?.find(a=>Number(a.augmentId)===Number(id)):data.itemTrackers?.players?.find(p=>Number(p.participantId)===Number(participantId))?.items?.find(item=>Number(item.itemId)===Number(id));
        const observed=kind==='augments'?data.augmentDamage?.players?.find(p=>Number(p.participantId)===Number(participantId))?.augments?.find(a=>Number(a.augmentId)===Number(id)):null;
        ownerLabel=player?`${player.champion} · ${(player.summoner||'').split('#')[0]}`:undefined;
        statistics=[];
        const metrics=tracker?.metrics||[],recordedDamage=metrics.some(m=>m.unit==='damage'&&Number.isFinite(m.value));
        for(const metric of metrics.filter(m=>Number.isFinite(m.value))){
          const scope=metric.scope==='enemy-champions'?'Enemy champions':metric.scope==='all-targets'?'All targets':metric.scope==='champions'?'Champions':'Targets not specified by Riot';
          const source=Number.isFinite(metric.lastObservedAt)?`Recorded · Last observed ${clock(metric.lastObservedAt)}`:'Recorded';
          statistics.push({label:metric.label||'Recorded counter',value:metric.value.toLocaleString(undefined,{maximumFractionDigits:Number.isInteger(metric.decimals)?Math.max(0,Math.min(6,metric.decimals)):2})+(metric.unit==='percent'?'%':''),detail:`${source} · ${scope}`});
        }
        if(!recordedDamage&&Number.isFinite(observed?.damage))statistics.push({
          label:observed.metric==='associated'?'Associated effect damage':'Direct effect damage',value:number(observed.damage),
          detail:`Reconstructed · ${number(observed.instances)} identified ${observed.instances===1?'hit':'hits'} on enemy champions`+(observed.metric==='associated'?' · Full damage of associated effects; extra damage added is not isolated.':'')
        });

      }
      SharedDOM.bindTooltip(box,{...value,name:label,statistics,ownerLabel});
      return box;
    }
    function iconList(kind, ids, participantId) {
      const list = el('div', undefined, 'mo-icons');
      for (const id of ids || []) if (id !== null && id !== undefined && Number(id) !== 0) list.append(icon(kind, id, participantId));
      if (!list.childNodes.length) list.append(el('span', Array.isArray(ids) ? 'None recorded' : 'Unavailable', 'mo-empty'));
      return list;
    }
    function inventory(ids, participantId) {
      if (!Array.isArray(ids)) return el('p', 'Final inventory unavailable.', 'mo-empty');
      const list = el('div', undefined, 'mo-icons');
      for (let i = 0; i < 7; i++) {
        const id = ids[i];
        if (id === null || id === undefined) {
          const slot = el('span', '?', 'mo-icon mo-slot-unknown'); slot.title = `Slot ${i + 1}: unavailable`; slot.setAttribute('aria-label', slot.title); list.append(slot);
        } else if (Number(id) === 0) {
          const slot = el('span', '—', 'mo-icon mo-slot-empty'); slot.title = `Slot ${i + 1}: empty`; slot.setAttribute('aria-label', slot.title); list.append(slot);
        } else list.append(icon('items', id, participantId));
      }
      return list;
    }
    function draw() {
      const target = state.root; if (!target || !target.isConnected) return;
      const activeControl = target.contains(document.activeElement) ? document.activeElement?.dataset?.overviewControl : null;
      const details = state.details?.schema === 'league-match-details/v1' ? state.details : null;
      const byId = new Map((details?.players || []).map(p => [Number(p.id), p]));
      const extras = new Map((data.advancedStats?.final || []).map(p => [Number(p.id), p.values || {}]));
      const value = (p, key) => byId.get(Number(p.id))?.values?.[key] ?? extras.get(Number(p.id))?.[key];
      const metric = metricOptions.find(m => m[0] === state.metric) || metricOptions[0];
      const metricValue = p => state.metric === 'damage' ? (value(p, metric[2]) ?? p.expected) : value(p, metric[2]);
      const max = Math.max(1, ...data.players.map(p => Number.isFinite(metricValue(p)) ? metricValue(p) : 0));
      const app = el('div', undefined, 'mo');
      const header = el('div', undefined, 'mo-header'), title = el('div');
      const match=details?.match||{},queues={420:'Ranked Solo/Duo',440:'Ranked Flex',450:'ARAM',480:'Swiftplay',490:'Quickplay',1700:'Arena',1710:'Arena',2400:'ARAM: Mayhem'};
      const queue=match.queueId??data.queueId,played=match.playedAt||data.playedAt,at=played?new Date(played):null;
      const meta=[queues[queue]||(queue!==undefined&&queue!==null?`Queue ${queue}`:'Final match results'),Number(match.mapId??data.mapId)===12?'Howling Abyss':Number(match.mapId??data.mapId)===11?"Summoner’s Rift":null,at&&!Number.isNaN(at.getTime())?at.toLocaleString([], {dateStyle:'medium',timeStyle:'short'}):null].filter(Boolean).join(' · ');
      title.append(el('h2', 'Scoreboard'), el('p', meta, 'mo-muted'));
      header.append(title);
      if ((!details || !Object.hasOwn(details, 'events')) && /^[A-Z0-9]+_[0-9]+$/.test(data.matchId||'')) {
        const button = el('button', state.loading ? 'Loading…' : 'Load match details'); button.type = 'button'; button.disabled = state.loading; button.onclick = loadDetails; header.append(button);
      }
      if (typeof actions.requestAnalysis === 'function') { const analyze = el('button', 'Download & analyze'); analyze.type = 'button'; analyze.onclick = () => actions.requestAnalysis(); header.append(analyze); }
      app.append(header);
      if (!details || state.error) app.append(el('p', state.error || 'Builds and additional statistics are unavailable until details are loaded for this match.', state.error ? 'mo-message mo-error' : 'mo-message'));
      function cycleHeader(label, choices, selected, change, controlId) {
        const wrapper=el('div',undefined,'mo-cycle');
        for(const [step,text] of [[-1,'‹'],[0,label],[1,'›']]) {
          const button=el('button',text,step?'mo-cycle-arrow':'mo-cycle-label');button.type='button';
          const direction=step<0?'Previous':'Next';button.setAttribute('aria-label',`${direction} ${controlId}: ${label}`);
          button.dataset.overviewControl=controlId+'-'+step;
          if(!step)button.replaceChildren(metricIcon(selected),el('span',label));
          button.onclick=()=>{const index=choices.indexOf(selected);change(choices[(index+(step||1)+choices.length)%choices.length]);draw();};
          wrapper.append(button);
        }
        return wrapper;
      }
      const grid = el('div', undefined, 'mo-grid' + (state.selected !== null ? ' mo-open' : '')), scoreboard = el('div', undefined, 'mo-scoreboard');
      const teams = [...new Set(data.players.map(p => String(p.team)))];
      for (const teamId of teams) {
        const members = data.players.filter(p => String(p.team) === teamId), team = (details?.teams || []).find(t => String(t.id) === teamId);
        const section = el('section', undefined, 'mo-team' + (teamId === '200' ? ' mo-team-red' : ''));
        const head = el('div', undefined, 'mo-teamhead'); head.append(el('span', (teamId === '100' ? 'BLUE TEAM' : teamId === '200' ? 'RED TEAM' : `TEAM ${teamId}`) + (typeof team?.win === 'boolean' ? team.win ? ' · VICTORY' : ' · DEFEAT' : '')));
        const objectiveLabels = { champion: 'Kills', tower: 'Turrets', inhibitor: 'Inhibitors', dragon: 'Dragons', baron: 'Barons', riftHerald: 'Heralds', horde: 'Void grubs' };
        const objectives = Object.entries(team?.objectives || {}).filter(([k,v]) => objectiveLabels[k] && Number.isFinite(v?.kills) && (Number(details?.match?.mapId ?? data.mapId) !== 12 || ['champion', 'tower', 'inhibitor'].includes(k))).map(([k,v]) => `${objectiveLabels[k]}: ${v.kills}`);
        const goldValues=members.map(p=>value(p,'goldEarned'));
        const teamStats=el('small');
        if(goldValues.every(Number.isFinite)){const gold=el('span',undefined,'mo-team-gold');gold.append(metricIcon('gold'),el('span','Gold: '+number(goldValues.reduce((total,amount)=>total+amount,0))));teamStats.append(gold);}
        if(objectives.length)teamStats.append(el('span',objectives.join(' · ')));
        if(teamStats.children.length)head.append(teamStats);section.append(head);
        const table = el('table', undefined, 'mo-table'), thead = el('thead'), tr = el('tr');
        for (const [index,text] of ['Player', 'K / D / A', metric[1], state.economy === 'gold' ? 'Gold' : 'Minions', 'Spells, augments & items'].entries()) {
          const th=el('th');th.scope='col';
          if(index===2)th.append(cycleHeader(text,metricOptions.map(m=>m[0]),state.metric,v=>{state.metric=v;},'combat statistic'));
          else if(index===3)th.append(cycleHeader(text,['gold','cs'],state.economy,v=>{state.economy=v;},'economy statistic'));
          else th.textContent=text;
          tr.append(th);
        }
        thead.append(tr); table.append(thead); const body = el('tbody');
        for (const p of members) {
          const detail = byId.get(Number(p.id)), row = el('tr', undefined, p.isSelf ? 'mo-self' : ''), nameCell = el('td'), button = el('button', undefined, 'mo-player');
          button.type = 'button'; button.setAttribute('aria-label', `Inspect ${p.champion}, ${p.summoner}${p.isSelf ? ', you' : ''}`); button.setAttribute('aria-pressed', String(state.selected === p.id));
          button.dataset.playerId = String(p.id);
          const art = el('img', undefined, 'mo-nameplate-art'); art.alt = ''; art.setAttribute('aria-hidden', 'true');
          const skin = Number.isInteger(detail?.skinId) && detail.skinId >= 0 ? detail.skinId : null;
          art.title = 'Champion artwork';
          SharedDOM.loadImage(art, `/api/artwork/${encodeURIComponent(p.champion)}/${skin ?? 0}.jpg`, () => art.remove());
          button.append(art);
          const image = el('img', undefined, 'mo-portrait');SharedDOM.loadImage(image,`/assets/champions/${encodeURIComponent(p.champion)}.png`); image.alt = '';
          const names = el('span', undefined, 'mo-names'); names.append(el('strong', p.champion), el('small', (p.summoner || 'Unknown player').split('#')[0] + (p.isSelf ? ' · You' : ''))); button.append(image, names);
          button.onclick = () => { state.selected = p.id; draw(); state.root.querySelector('.mo-close')?.focus(); }; nameCell.append(button); row.append(nameCell);
          const kda = el('td', `${number(p.kills)} / ${number(p.deaths)} / ${number(p.assists)}`, 'mo-kda');
          const ks = (data.ks?.players || []).find(k => k.participantId === p.id); if (ks) kda.append(el('div', `KS ${ks.assessedKills < p.kills ? '≥' : ''}${number(ks.ks)}`, 'mo-empty')); row.append(kda);
          const metricCell = el('td', state.metric==='cc'?clock(metricValue(p)):number(metricValue(p))); const bar = el('div', undefined, 'mo-bar'), fill = el('span'); fill.style.width = `${Math.max(0, Math.min(100, (metricValue(p) || 0) / max * 100))}%`; bar.append(fill); metricCell.append(bar); row.append(metricCell);
          const gold = value(p, 'goldEarned'), minions = value(p, 'totalMinionsKilled'), neutral = value(p, 'neutralMinionsKilled');
          const economy = state.economy === 'gold' ? gold : Number.isFinite(minions) && Number.isFinite(neutral) ? minions + neutral : null;
          row.append(el('td', number(economy))); const equipment = el('td'); const loadout = el('div', undefined, 'mo-loadout'), spells = el('div', undefined, 'mo-spells');
          spells.setAttribute('aria-label', 'Summoner spells');
          for (const spell of detail?.spells || []) if (Number(spell)) spells.append(icon('spells', spell));
          const icons = iconList('items', detail?.items, p.id), augments = el('div', undefined, 'mo-augments');
          augments.setAttribute('aria-label', 'Recorded augments');
          for (const id of detail?.augments || []) if (Number(id)) {
            const entry = state.catalog?.augments?.[String(id)], mark = icon('augments', id, p.id);
            if (entry?.rarity) mark.classList.add('mo-augment-' + entry.rarity);
            augments.append(mark);
          }
          loadout.append(spells, augments, icons); equipment.append(loadout); row.append(equipment); body.append(row);
        }
        table.append(body); section.append(table); scoreboard.append(section);
      }
      grid.append(scoreboard);
      const player = data.players.find(p => p.id === state.selected);
      if (player) {
        const detail = byId.get(Number(player.id)), panel = el('aside', undefined, 'mo-panel'); panel.setAttribute('aria-label', `${player.champion} player details`);
        const panelHead = el('div', undefined, 'mo-panelhead'), heading = el('div'); heading.append(el('h3', player.champion), el('p', (player.summoner || 'Unknown player').split('#')[0], 'mo-muted'));
        if (detail?.role && !['NONE', 'INVALID', 'UNKNOWN'].includes(String(detail.role).toUpperCase())) heading.append(el('p', String(detail.role).replace(/_/g, ' '), 'mo-muted'));
        const close = el('button', 'Close', 'mo-close'); close.type = 'button'; close.onclick = () => { const id = state.selected; state.selected = null; draw(); const buttons = state.root.querySelectorAll('.mo-player'); [...buttons].find(b => b.dataset.playerId === String(id))?.focus(); }; panelHead.append(heading, close); panel.append(panelHead);
        function section(title) { const node = el('section'); node.append(el('h4', title)); panel.append(node); return node; }
        if (typeof actions.inspectPlayer === 'function') { const graph = el('button', 'View damage timeline'); graph.type = 'button'; graph.onclick = () => actions.inspectPlayer({id: player.id}); panel.append(graph); }
        const spells = section('Summoner spells'); spells.append(iconList('spells', detail?.spells));
        if(detail?.augments?.some(id=>Number(id))){
          const augments=section('Augments');
          for(const id of detail.augments)if(Number(id)){const line=el('div');line.style.display='flex';line.style.alignItems='center';line.style.gap='7px';line.style.marginTop='5px';line.append(icon('augments',id,player.id),el('span',entry('augments',id)?.name||`Augment ${id}`));augments.append(line);}
        }
        const build = section('Final inventory'); build.append(inventory(detail?.items, player.id));
        const runes = section('Runes');
        const selections = (detail?.runes?.styles || []).flatMap(style => style.selections || []).filter(selection => Number(selection.id) > 0);
        if (!selections.length) runes.append(el('p', detail?.runes ? 'Rune selections not provided for this match.' : 'Rune selections unavailable.', 'mo-empty'));
        for (const selection of selections) {
          const item = el('div'); item.append(icon('runes', selection.id), el('span', ` ${entry('runes', selection.id)?.name || `Rune ${selection.id}`}`));
          if (selection.values?.length) item.append(el('div', `Recorded counters: ${selection.values.map(number).join(' / ')}`, 'mo-values')); runes.append(item);
        }
        if (detail?.runes?.shards && Object.keys(detail.runes.shards).length) runes.append(el('p', 'Stat shards: ' + Object.entries(detail.runes.shards).map(([key, val]) => `${key}: ${val}`).join(' · '), 'mo-values'));
        const history = section('Recorded build events');
        const events = (details?.events || []).filter(e => Number(e.participantId) === Number(player.id) && e.type !== 'ITEM_DESTROYED').slice().sort((a,b) => a.time - b.time);
        if (!events.length) history.append(el('p', 'No build events available.', 'mo-empty'));
        else { const list = el('ol', undefined, 'mo-list'); for (const event of events) { const item = el('li'), label = String(event.type || 'event').replace(/^ITEM_/, '').replace(/_/g, ' ').toLowerCase(); item.append(el('time', clock(event.time))); const itemId = event.itemId; item.append(document.createTextNode(label + (itemId ? ` · ${entry('items', itemId)?.name || `Item ${itemId}`}` : '') + (event.beforeId || event.afterId ? ` · ${event.beforeId || '—'} → ${event.afterId || '—'}` : '') + (event.skillSlot ? ` · Slot ${event.skillSlot}` : ''))); list.append(item); } history.append(list); }
        history.append(el('p', 'Events are recorded observations; they do not reconstruct final inventory.', 'mo-values'));
        grid.append(panel);
      }
      app.append(grid);
      const patch = state.catalog?.patch || state.catalog?.version; if (patch) app.append(el('p', `Item, spell, rune and augment metadata: patch ${patch}. Match patch: ${details?.match?.patch || data.version || 'unknown'}.`, 'mo-muted mo-meta'));
      target.replaceChildren(app);
      if (activeControl) target.querySelector(`[data-overview-control="${activeControl}"]`)?.focus();
    }
    state.draw = draw; draw();
  }
  window.MatchOverview = { mount, prepare };
})();
