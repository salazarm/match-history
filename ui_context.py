"""One presentation formatter for the web and native shared component trees."""
import calendar,json
from functools import lru_cache
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent

@lru_cache(maxsize=1)
def _palette(revision):
    return json.loads((HERE/'ui/shared-ui.json').read_text(encoding='utf-8'))['tokens']['colors']

def _colors():
    return _palette((HERE/'ui/shared-ui.json').stat().st_mtime_ns)

def clock(seconds):return f'{int(seconds)//60}:{int(seconds)%60:02d}'
def patch(build):
    parts=build.split('.')
    return f'Patch {int(parts[0])+10}.{parts[1]}' if len(parts)>1 and parts[0].isdigit() else 'Patch unknown'

def display_date(summary):
    value=summary.get('playedAt')
    if not value:return 'Saved replay'
    try:
        at=datetime.fromisoformat(value.replace('Z','+00:00')).astimezone()
        return f'Played {calendar.month_abbr[at.month]} {at.day}, {at.year}'
    except (ValueError,TypeError):return 'Saved replay'

def summary_context(summary, ks):
    colors=_colors();scores={p['participantId']:p for p in ks.get('players',[])};teams=[]
    for team in sorted({p['team'] for p in summary['participants']}):
        color=colors['blue' if team==100 else 'red'];players=[]
        for p in (p for p in summary['participants'] if p['team']==team):
            score=scores.get(p['id'])
            ks_label=f"KS {'≥' if score['assessedKills']<p['kills'] else ''}{score['ks']}" if score else 'KS —'
            players.append({'id':p['id'],'champion':p['champion'],'color':color,'label':f"{p['champion']} · {p['summonerName'].split('#',1)[0]}",'kdaLabel':f"{p['kills']}/{p['deaths']}/{p.get('assists','—')}",'ksLabel':ks_label,'damageLabel':f"{p['championDamage']:,}"})
        teams.append({'id':team,'label':'BLUE TEAM' if team==100 else 'RED TEAM','color':color,'players':players})
    return {'open':False,'note':'Final match statistics','teams':teams}

def document_context(document):
    summary=document['summary'];own=next((p for p in summary['participants'] if p['id']==summary.get('selfParticipantId')),None);colors=_colors()
    outcome=('VICTORY' if own['win'] else 'DEFEAT') if own else 'MATCH ANALYSIS'
    return {'header':{'showBack':True,'title':'MATCH ANALYSIS','subtitle':f"{outcome} · {clock(summary['durationSeconds'])} · {patch(document['source']['build'])}",'subtitleColor':colors['victory' if own and own['win'] else 'defeat' if own else 'muted'],'statusLabel':'LOCAL REPLAY' if document['source'].get('replaySha256') else 'MATCH TIMELINE','matchIdText':document['matchId'].replace('_','-')+'.rofl'},'summary':summary_context(summary,document.get('analysis',{}).get('ks',{}))}

def history_context(row):
    colors=_colors();summary=row['summary'];own=next((p for p in summary['participants'] if p['id']==summary.get('selfParticipantId')),None);won=own and own['win'];ks=row.get('ks',{});ks_players={p['participantId']:p for p in ks.get('players',[])};teams=[]
    for team in sorted({p['team'] for p in summary['participants']}):
        color=colors['blue' if team==100 else 'red'];participants=[]
        for person in (p for p in summary['participants'] if p['team']==team):
            is_self=person['id']==summary.get('selfParticipantId');score=ks_players.get(person['id']);ks_label=f"KS {'≥' if score['assessedKills']<person['kills'] else ''}{score['ks']}" if score else 'KS —'
            participants.append({'id':person['id'],'champion':person['champion'],'summonerName':person['summonerName'].split('#',1)[0],'kdaKsLabel':f"{person['kills']}/{person['deaths']}/{person.get('assists','—')} · {ks_label}",'damageLabel':f"{person['championDamage']:,}",'isSelf':is_self,'nameColor':colors['cream' if is_self else 'muted'],'fontWeight':700 if is_self else 400,'background':colors['selfBackground' if is_self else 'transparent'],'portraitBorderColor':colors['gold'] if is_self else color,'portraitBorderWidth':2 if is_self else 1})
        teams.append({'label':'BLUE TEAM' if team==100 else 'RED TEAM' if team==200 else f'TEAM {team}','color':color,'participants':participants})
    damage=own['championDamage'] if own else sum(p['championDamage'] for p in summary['participants'])
    return {'summary':summary_context(summary,ks),'history':{'matchId':row['matchId'],'resultLabel':('VICTORY' if won else 'DEFEAT') if own else 'MATCH REPLAY','resultColor':colors['victory' if won else 'defeat'] if own else colors['goldLight'],'resultBackground':colors['blueRow' if won else 'redRow'] if own else colors['transparent'],'resultBandColor':colors['blueBand' if won else 'redBand'] if own else colors['neutralBand'],'durationLabel':clock(summary['durationSeconds']),'dateLabel':display_date(summary),'patchLabel':patch(row['build']),'damageLabel':f'{damage:,}','damageCaption':'Champion damage' if own else 'Total champion damage','canAnalyze':not row.get('damageInstancesReady',False),'analyzeLabel':'DOWNLOAD & ANALYZE','analyzeDisabled':False,'graphReady':row['graphReady'],'statusLabel':'Graph ready' if row['graphReady'] else 'Summary only','teams':teams}}
