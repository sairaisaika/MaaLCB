"""Scope-owned windows of answered, nonfinancial HUD diagnostics; read-only."""
from types import SimpleNamespace
from bisect import bisect_right
from datetime import datetime
import json
from pathlib import Path
import re

from ..common import workspace
from .native_evidence import bound_frame as _native
from .native_evidence import journal_scope
from ..battle.battle_vision import battle_hud
from ..screen.vision import Text

ORDINARY_HUD_REASONS=frozenset((
    'win_rate_is_the_proven_auto_assign_control','damage_is_the_proven_auto_assign_control',
    'start_button_submits_the_assigned_turn','the_battles_speed_toggle_is_enabled_once_per_battle'))
OBSERVATIONS=frozenset(('map_observed','battle_observed'))
SAME_VISIT=frozenset(('BATTLE_HUD','BATTLE_PLANNING','UNKNOWN','LOADING','BATTLE_WAIT','CONNECTING'))


def _read_journals(seen):
    """Read every recorder journal of a known scope and the page changes that separate fights."""
    for base in seen.runtimes:
        if not base.is_dir() or workspace._linked(base):continue
        for log in base.glob('*/events.jsonl'):
            if workspace._linked(log) or workspace._linked(log.parent):continue
            try:seen.rows=[json.loads(line) for line in log.read_text(encoding='utf8').splitlines()]
            except (OSError,ValueError):continue
            if any(not isinstance(row,dict) or not isinstance(row.get('event'),str)
                   or (row.get('scene') is not None and not isinstance(row['scene'],str)) for row in seen.rows):continue
            # A foreign/legacy recorder can still prove a different page visit;
            # missing scope never permits us to bridge that boundary.
            seen.boundaries.extend(seen.stamp(r) for r in seen.rows if r.get('event') in OBSERVATIONS
                and r.get('scene') and r['scene'] not in SAME_VISIT and seen.stamp(r) is not None)
            seen.scope=journal_scope(seen.rows)
            if seen.scope is None:continue
            seen.runs.append((log.parent,seen.rows,seen.scope))


def _startup_previews(seen):
    """Turn pages looked at before the first press: all but the last one repeat it."""
    from ..device.startup_evidence import preview_records
    captures=preview_records(seen.run,seen.rows,'BATTLE_HUD')
    if captures:
        readings=[seen.hud(record) for _,record in captures]
        from ..battle.battle_vision import auto_assign_buttons
        signature=lambda h:(h.get('wave'),h.get('turn'))
        if (all(h and h.get('turn') is not None for h in readings)
                and all(signature(h)==signature(readings[0]) for h in readings)
                and all(auto_assign_buttons([Text(t['text'],tuple(t['box']),t['score']) for t in record['ocr']],record['size'],positional=False)
                        for _,record in captures)):
            projection=seen.result.setdefault(seen.run,dict(superseded=set(),bootstrap=set(),causal_pairs=set()))
            previews={path.stem for path,_ in captures[:-1]}
            projection['bootstrap'].update(previews)
            projection.setdefault('startup_previews',set()).update(previews)
            projection.setdefault('required',set()).add(captures[-1][0].stem)


def _follow_row(seen):
    """Follow one row of a journal: what was seen, or what was pressed."""
    seen.event=seen.row.get('event')
    if seen.event in OBSERVATIONS:
        _follow_look(seen)
    if str(seen.event or '').endswith('_intent'):
        _follow_press(seen)
    elif seen.row.get('input_sent'):
        if seen.last:seen.input_frames.add(Path(str(seen.last.get('frame') or '')).stem)
        seen.safe=False;seen.pending=None;seen.submission=None


def _follow_look(seen):
    """One look at the game, set against the press that is still waiting for its answer."""
    seen.last=seen.row
    if seen.first is None:seen.first=seen.row
    if seen.stamp(seen.row) and seen.row.get('scene') in ('UNKNOWN','LOADING','BATTLE_PLANNING'):
        seen.reads.append((bisect_right(seen.boundaries,seen.stamp(seen.row)),seen.row))
        if seen.pending:seen.pending['intermediate'].append(seen.row)
    if seen.stamp(seen.row) and seen.row.get('scene') in ('UNKNOWN','LOADING'):
        phase=bisect_right(seen.boundaries,seen.stamp(seen.row))
        seen.uncertainty_first.setdefault((phase,seen.row['scene']),Path(str(seen.row.get('frame') or '')).stem)
        if seen.submission:seen.submission['intermediate'].append(seen.row)
    if seen.row.get('scene')=='BATTLE_HUD' and seen.stamp(seen.row):
        _follow_turn_page(seen)
    if seen.submission and seen.row.get('scene') in ('MAP','BATTLE_RESULT') and seen.stamp(seen.row):
        _follow_exit(seen)
    if seen.submission and seen.row.get('scene') and seen.row['scene'] not in SAME_VISIT:seen.submission=None
    if seen.pending and seen.row.get('scene')=='BATTLE_HUD' and seen.stamp(seen.row):
        _follow_answer(seen)
    elif seen.pending and seen.row.get('scene') and seen.row['scene'] not in SAME_VISIT:seen.pending=None


def _follow_turn_page(seen):
    """A readable turn page: a witness of the turn and the answer to a submitted one."""
    actual=seen.native(seen.run,seen.row)
    if actual:
        key=(seen.scope,bisect_right(seen.boundaries,seen.stamp(seen.row)))
        seen.witnesses.setdefault(key,[]).append((seen.stamp(seen.row),seen.run,actual[0]))
        if seen.safe:seen.prefix.append((key,seen.stamp(seen.row),actual[0]))
        if seen.submission and key==(seen.scope,seen.submission['phase']) and seen.stamp(seen.row)>seen.submission['stamp']:
            a=seen.native(seen.run,seen.submission['before']);start_hud=seen.hud(a[1]) if a else None;end_hud=seen.hud(actual[1])
            start_turn=(start_hud or {}).get('turn');end_turn=(end_hud or {}).get('turn')
            if (start_turn and end_turn and str(start_turn).isdigit() and str(end_turn).isdigit()
                    and int(end_turn)==int(start_turn)+1
                    and ((start_hud or {}).get('wave') is None or end_hud.get('wave') is None
                         or start_hud['wave']==end_hud['wave'])):
                item=dict(run=seen.run,before=a[0],after=actual[0],stamp=seen.submission['stamp'],key=key)
                seen.checkpoints.append(item)
                projection=seen.result.setdefault(seen.run,dict(superseded=set(),bootstrap=set(),causal_pairs=set()))
                projection['causal_pairs'].add((a[0],actual[0]))
                projection.setdefault('turn_answers',{})[a[0]]=actual[0]
                for middle in seen.submission['intermediate']:
                    raw=seen.bound(seen.run,middle)
                    if (raw and raw[1].get('scene')==middle.get('scene')
                            and raw[0]!=seen.uncertainty_first.get((seen.submission['phase'],middle['scene']))):
                        projection['superseded'].add(raw[0])
                seen.submission=None


def _follow_exit(seen):
    """The fight ended while a submitted turn was waiting for its answer."""
    actual=seen.bound(seen.run,seen.row);a=seen.native(seen.run,seen.submission['before'])
    captured=seen.stamp(actual[1]) if actual else None
    if (a and seen.known_exit(actual) and captured
            and seen.submission['stamp']<captured<=seen.stamp(seen.row)):
        key=(seen.scope,seen.submission['phase']);projection=seen.result.setdefault(seen.run,dict(superseded=set(),bootstrap=set(),causal_pairs=set()))
        projection['causal_pairs'].add((a[0],actual[0]))
        projection.setdefault('turn_answers',{})[a[0]]=actual[0]
        seen.exits.append(dict(run=seen.run,before=a[0],after=actual[0],stamp=seen.stamp(seen.row),key=key,scope=seen.scope))
        for phase,middle in seen.reads:
            name=Path(str(middle.get('frame') or '')).stem
            if phase!=seen.submission['phase'] or name in seen.input_frames:continue
            raw=seen.bound(seen.run,middle)
            if (raw and raw[1].get('scene')==middle.get('scene')
                    and name!=seen.uncertainty_first.get((phase,middle['scene']))):
                projection['superseded'].add(name)


def _follow_answer(seen):
    """The turn page after an ordinary press on it."""
    a=seen.native(seen.run,seen.pending['before']);b=seen.native(seen.run,seen.row)
    if (a and b and a[0]!=b[0] and seen.stamp(seen.row)>seen.pending['stamp']
            and bisect_right(seen.boundaries,seen.stamp(seen.row))==seen.pending['phase']):
        item=dict(run=seen.run,before=a[0],after=b[0],stamp=seen.pending['stamp'])
        key=(seen.scope,seen.pending['phase']);seen.groups.setdefault(key,[]).append(item)
        projection=seen.result.setdefault(seen.run,dict(superseded=set(),bootstrap=set(),causal_pairs=set()))
        middle=[]
        for read in seen.pending['intermediate']:
            hit=seen.bound(seen.run,read)
            if hit and hit[1].get('scene')==read.get('scene'):middle.append(hit[0])
        item['middle']=middle
        projection['causal_pairs'].add(tuple([a[0],b[0]]+middle))
        if seen.bootstrap:projection['bootstrap'].add(seen.bootstrap)
    seen.pending=None


def _follow_press(seen):
    """One press: does it leave a proof waiting on the next turn page?"""
    if seen.last:seen.input_frames.add(Path(str(seen.last.get('frame') or '')).stem)
    seen.pending=None;seen.submission=None;t=seen.stamp(seen.row);box=seen.row.get('target');point=seen.row.get('point');delay=seen.row.get('delay_ms')
    known=(seen.event=='window_intent' and seen.row.get('page')=='BATTLE_HUD'
        and isinstance(seen.row.get('reason'),str) and seen.row['reason'] in ORDINARY_HUD_REASONS
        and seen.last and t and seen.stamp(seen.last) and seen.stamp(seen.last)<=t
        and isinstance(box,list) and len(box)==4 and all(type(v) is int for v in box) and min(box[2:])>0
        and isinstance(point,list) and len(point)==2 and all(type(v) in (int,float) for v in point)
        and box[0]<=point[0]<box[0]+box[2] and box[1]<=point[1]<box[1]+box[3]
        and type(delay) in (int,float) and 350<=delay<=750)
    if known and seen.first_intent and seen.safe and seen.last.get('scene')=='BATTLE_HUD':
        before_name=Path(str(seen.last.get('frame') or '')).stem
        for key,at,name in seen.prefix:
            if name!=before_name:seen.prefix_candidates.append((key,at,seen.run,name))
    if known and seen.native(seen.run,seen.last):
        seen.pending=dict(before=seen.last,stamp=t,phase=bisect_right(seen.boundaries,t),intermediate=[])
        if seen.row['reason']=='start_button_submits_the_assigned_turn':
            seen.submission=dict(seen.pending,intermediate=[],point=list(point))
        if seen.first_intent and seen.safe and seen.first and seen.stamp(seen.first):
            a=seen.native(seen.run,seen.first);b=seen.native(seen.run,seen.last)
            if (a and b and a[0]!=b[0]
                    and bisect_right(seen.boundaries,seen.stamp(seen.first))==seen.pending['phase']):seen.bootstrap=a[0]
    seen.first_intent=False;seen.safe=False


def _sample_unanswered_start(seen):
    """Keep only the telling looks of a turn that was started and never answered."""
    # A still-pending, independently anchored START may produce many
    # UNKNOWN animation reads. Sample diagnostics without deciding what the
    # page means: keep the original before-image, first of each uncertainty
    # scene, latest two and every externally referenced review image.
    if seen.submission and seen.last and seen.last.get('scene') in ('UNKNOWN','LOADING'):
        a=seen.native(seen.run,seen.submission['before']);start_hud=seen.hud(a[1]) if a else None
        if (a and start_hud and start_hud.get('turn') is not None
                and seen.stamp(a[1]) and seen.stamp(a[1])<=seen.submission['stamp']):
            import cv2,numpy as np,hashlib
            from ..battle.battle_vision import start_button,auto_assign_buttons
            picture=seen.run/(a[0]+'.png');pixels=picture.read_bytes()
            records=[Text(t['text'],tuple(t['box']),t['score']) for t in a[1]['ocr']]
            buttons=auto_assign_buttons(records,a[1]['size'],positional=False)
            box=(start_button(records,a[1]['size'],cv2.imdecode(np.frombuffer(pixels,np.uint8),cv2.IMREAD_COLOR))
                 if buttons and hashlib.sha256(pixels).hexdigest()==a[1]['image_sha256'] else None)
            point=seen.submission['point'];valid_start=bool(box and box[0]<=point[0]<box[0]+box[2] and box[1]<=point[1]<box[1]+box[3])
            seen.reads={};firsts={}
            for seen.row in seen.submission['intermediate']:
                name=Path(str(seen.row.get('frame') or '')).stem;t=seen.stamp(seen.row)
                if (seen.row.get('scene') in ('UNKNOWN','LOADING') and re.fullmatch(r'frame-\d+',name)
                        and t and t>seen.submission['stamp'] and bisect_right(seen.boundaries,t)==seen.submission['phase']):
                    seen.reads.setdefault(name,seen.row);firsts.setdefault(seen.row['scene'],name)
            keep=set(firsts.values())|set(list(seen.reads)[-2:])
            def valid_read(row,value):
                return bool(value and value[1].get('scene')==row['scene'] and seen.stamp(value[1])
                            and seen.submission['stamp']<seen.stamp(value[1])<=seen.stamp(row))
            intact=all(valid_read(seen.reads[name],seen.bound(seen.run,seen.reads[name])) for name in keep)
            if valid_start and intact and len(seen.reads)>len(keep):
                projection=seen.result.setdefault(seen.run,dict(superseded=set(),bootstrap=set(),causal_pairs=set()))
                projection.setdefault('required',set()).update(keep|{a[0]})
                for name,seen.row in seen.reads.items():
                    if name in keep:continue
                    b=seen.bound(seen.run,seen.row)
                    if valid_read(seen.row,b):
                        projection['superseded'].add(name)
                        projection.setdefault('inflight_reads',set()).add(name)


def diagnostic_index(runtimes):
    """Recorder restarts do not create a new battle or another permanent tail.

    A new hash-bound native HUD answers a read obligation; an independently
    verified native battle exit closes its diagnostic visit. Neither publishes
    an action effect, assignment, win, resource grant or learning approval.
    Unknown inputs and every independent reference remain stronger protection.
    """
    seen = SimpleNamespace(runtimes=runtimes)
    seen.runs=[];seen.boundaries=[];cache={}
    def stamp(row):
        try:
            t=datetime.fromisoformat(row['utc'])
            return t if t.tzinfo else None
        except (KeyError,ValueError,TypeError):return None
    seen.stamp = stamp
    def bound(run,row):
        name=Path(str(row.get('frame') or '')).stem
        if not re.fullmatch(r'frame-\d+',name):return None
        path=run/(name+'.json')
        if path not in cache:
            try:
                _,data=_native(path)
                cache[path]=(name,data) if Path(str(data.get('frame') or '')).stem==name else None
            except (OSError,ValueError,KeyError,TypeError):cache[path]=None
        hit=cache[path]
        if hit and row.get('image_sha256',hit[1]['image_sha256'])!=hit[1]['image_sha256']:return None
        return hit
    seen.bound = bound
    def hud(data):
        try:return battle_hud([Text(t['text'],tuple(t['box']),t['score']) for t in data['ocr']],data['size'])
        except (ValueError,KeyError,TypeError):return None
    seen.hud = hud
    def native(run,row):
        hit=seen.bound(run,row)
        return hit if hit and hit[1].get('scene')=='BATTLE_HUD' and seen.hud(hit[1]) else None
    seen.native = native
    def known_exit(actual):
        from ..mirror_map.map_vision import map_header
        from ..screen.vision import find
        try:
            if not actual:return None
            if actual[1].get('scene')=='BATTLE_RESULT':
                return len(find([Text(t['text'],tuple(t['box']),t['score']) for t in actual[1]['ocr']],
                                r'^VICTORY$',(.33,.36,.68,.64),actual[1]['size'],.9))==1
            if actual[1].get('scene')!='MAP':return None
            header=map_header([Text(t['text'],tuple(t['box']),t['score']) for t in actual[1]['ocr']],actual[1]['size'])
            return header if header and header.floor in range(1,6) and header.pack else None
        except (KeyError,TypeError,ValueError):return None
    seen.known_exit = known_exit
    _read_journals(seen)
    seen.boundaries.sort();seen.groups={};seen.result={};seen.witnesses={};seen.prefix_candidates=[];seen.checkpoints=[];seen.exits=[]
    for seen.run,seen.rows,seen.scope in seen.runs:
        _startup_previews(seen)
        seen.last=None;seen.first=None;seen.pending=None;seen.first_intent=True;seen.safe=True;seen.bootstrap=None;seen.prefix=[]
        seen.submission=None;seen.uncertainty_first={};seen.reads=[];seen.input_frames=set()
        for seen.row in seen.rows:
            _follow_row(seen)
        _sample_unanswered_start(seen)
    for items in seen.groups.values():
        items.sort(key=lambda item:item['stamp'])
        for item in items[:-2]:seen.result[item['run']]['superseded'].update([item['before'],item['after']]+item.get('middle',[]))
    for checkpoint in seen.checkpoints:
        for item in seen.groups.get(checkpoint['key'],[]):
            if item['stamp']<checkpoint['stamp']:
                seen.result[item['run']]['superseded'].update([item['before'],item['after']]+item.get('middle',[]))
        for previous in seen.checkpoints:
            if previous['key']==checkpoint['key'] and previous['stamp']<checkpoint['stamp']:
                seen.result[previous['run']]['superseded'].update((previous['before'],previous['after']))
    latest={}
    for checkpoint in seen.checkpoints:
        if checkpoint['key'] not in latest or checkpoint['stamp']>latest[checkpoint['key']]['stamp']:
            latest[checkpoint['key']]=checkpoint
    for key,checkpoint in latest.items():
        projection=seen.result[checkpoint['run']]
        newer=[item for item in seen.groups.get(key,[]) if item['stamp']>checkpoint['stamp']]
        if len(newer)>=2:
            projection['superseded'].update((checkpoint['before'],checkpoint['after']))
        else:
            projection['superseded'].difference_update((checkpoint['before'],checkpoint['after']))
    for end in seen.exits:
        for item in seen.groups.get(end['key'],[]):
            seen.result[item['run']]['superseded'].update([item['before'],item['after']]+item.get('middle',[]))
    by_scope={}
    for end in seen.exits:by_scope.setdefault(end['scope'],[]).append(end)
    for history in by_scope.values():
        history.sort(key=lambda end:end['stamp'])
        for end in history[:-2]:seen.result[end['run']]['superseded'].update((end['before'],end['after']))
        for end in history[-2:]:
            seen.result[end['run']].setdefault('required',set()).update((end['before'],end['after']))
    for key,at,seen.run,name in seen.prefix_candidates:
        # A redundant *pre-input* identity read is not an input's before-image.
        # Later native witnesses can supersede it even after the actual before
        # pair was lawfully retired. Missing pixels never answer a read or
        # create an outcome: every replacement witness is verified here now.
        later={(r,n) for t,r,n in seen.witnesses.get(key,[]) if t>at and (r,n)!=(seen.run,name)}
        if len(later)>=2:
            seen.result.setdefault(seen.run,dict(superseded=set(),bootstrap=set(),causal_pairs=set()))['bootstrap'].add(name)
    return seen.result
