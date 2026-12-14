"""Readback of frozen trials and of H candidates, with explicit evidence and denominators."""
import sys
from collections import Counter
from pathlib import Path
import sqlite3
import json
from shapely import Polygon,union_all
from shapely.geometry import shape,mapping
from experiments.layout02hf_audit import ACCEPTANCE,read,save,table,digest,fingerprint,upright
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_organize import Program
from experiments.layout02hf_portals import materialize,metres,original
from experiments.layout02hf_review import inspect,room_checks
from experiments.layout02hf_score import select
from experiments.layout02hg_score import verify_paths
from experiments.layout02hg_review import vacancy,read_csv
from experiments.layout02hg_traffic import summarize
from experiments.layout02hh_evidence import overlay
from experiments.layout02hh_traffic import walk


def program(root):
    data={k:read(root/'blind'/f'{k}.json') for k in FILES}
    assert validate(data)==read(root/'input_hashes.json')['combined']
    db=sqlite3.connect((root/'trial.sqlite3').as_uri()+'?mode=ro',uri=True)
    assert {k:json.loads(v) for k,v in db.execute('select kind,value from documents')}==data
    db.close()
    p=Program(data)
    p.classify()
    return p


def check(root,key):
    base=root/'zero' if key=='C1' else root/'revision2' if key in ('B1','B2','C2') else root
    p=program(base)
    folder=(base if key=='C1' else root)/key
    folder.mkdir(exist_ok=True)
    ref=key=='A'
    legacy=folder/'legacy'
    legacy.mkdir(exist_ok=True)
    if ref:
        data=read(root/'audit/reference.json')
        raw={s['id']:Polygon([upright(pt) for pt in s['polygon_px']]) for s in data['spaces']
             if s['level']!='landscape'}
        plan=original(p,data,raw)
        job={}
    else:
        result=read(folder/'generation.json')
        stamp=read(folder/'started.json')
        assert stamp['input_sha256']==validate(p.data)
        if key!='C1':
            assert all(digest(root/'versions'/(h+'.txt'))==h for h in stamp['sources'].values())
        plan=materialize(p,{k:shape(t) for k,t in result['geometry'].items()})
        job=dict(strategy=result['job'],rejection=result['rejection'],generation_s=result['elapsed_s'])
    save(legacy/'floor.json',plan)
    if key=='C1' and result['rejection'] and set(plan['rooms_px'])==set(p.cores):
        # Frozen review needs at least one room for the mean aspect ratio.
        save(folder/'evaluation.json',dict(name=key,**job,n=len(p.cores),ledger_n=len(p.cores)+len(p.fixed),
             input_sha256=validate(p.data),reference=False,hard=['construction','instances'],
             tested=0,passed=None,missing=result['missing'],seats=None,doors=None,entries=None,
             untested_reason='no mobile room geometry, frozen mean aspect undefined'))
        return
    old=inspect(p,legacy,ref)
    prior=read(legacy/'routes.json')
    rooms={k:metres(shape(t),p.mm/1000) for k,t in plan['rooms_px'].items()}
    rows=read_csv(root/'audit/evidence.csv')
    cats={v['id']:v['category'] for v in rows}
    ids={o['id']:o['kind'] for o in read_csv(root/'audit/points.csv')}
    for r in plan['relations']:
        category=cats[r['relation']]
        r['evidence']=category
        for w in r['witnesses']:
            if w['id'] in ids:
                w['opening_kind']=ids[w['id']]
                if ids[w['id']]=='open_passage' and not ref:
                    w['purpose']='open_passage'
            elif category in ('conceptual access','opening unresolved'):
                assert not w['id']
                w['purpose']='contact check only'
    fixed={c['id']:c for c in p.data['site']['courts']}
    plan['landscape_px']=fixed
    save(folder/'floor.json',plan)
    paths=walk(p,plan,rooms,prior,ref)
    uses=room_checks(p,rooms,plan,paths)
    save(folder/'routes.json',paths)
    save(folder/'usage.json',uses)
    table(folder/'routes.csv',[{k:v for k,v in t.items() if k!='parts'} for t in paths['scenarios']])
    table(folder/'openings.csv',plan['doors'])
    table(folder/'relations.csv',[a|dict(category=cats[a['id']]) for a in read_csv(legacy/'relations.csv')])
    area=lambda g:g.area*(p.mm/1000)**2
    landscape=[dict(id=k,name=v['name'],level='landscape',type='landscape',area_m2=area(shape(v)),
                    passed=None,unverified='retained court') for k,v in fixed.items()]
    table(folder/'rooms.csv',[r|uses[r['id']] for r in read_csv(legacy/'rooms.csv')]+landscape)
    parts,vacant=vacancy(p,rooms)
    table(folder/'vacancy.csv',parts)
    waiting=set(paths['waiting'])
    spaces={'courts':sum(area(g) for g in p.fixed),'cores':sum(area(g) for g in p.cores.values()),
            'waiting':sum(rooms[k].area for k in waiting),'other_public':sum(
                rooms[k].area for k in (p.hubs-waiting)&rooms.keys()),
            'non_transit':sum(g.area for k,g in rooms.items() if k not in p.relays)}
    metrics=dict(old,**job,**vacant,**summarize(paths['scenarios']))
    metrics.update(name=key,ledger_n=len(rooms)+len(fixed),frozen_hard=old['hard'],
          usage_nontarget=sorted(fixed),net_buildable_m2=area(p.free),allocation_m2=spaces,
          real_door_count=sum(w.get('opening_kind')=='door' for w in plan['doors']),
          open_passages=sum(w.get('opening_kind')=='open_passage' for w in plan['doors']),
          tested=sum(v['passed'] is not None for v in uses.values()),
          passed=sum(v['passed'] is True for v in uses.values()),
          unknown=sorted(k for k,v in uses.items() if v['passed'] is None),
          failed=sorted(k for k,v in uses.items() if v['passed'] is False),
          seats=None if ref else sum(len(t.get('accepted',[])) for t in paths['waiting'].values()))
    if not ref:
        hard=list(old['hard'])
        if job['rejection']:
            hard.append('construction')
        if not hard:
            # G's independent seat readback expects at least one chair per checked region.
            trial=folder
            populated={k:t for k,t in paths['waiting'].items() if t.get('accepted')}
            if len(populated)<len(paths['waiting']):
                trial=folder/'seat-readback'
                trial.mkdir(exist_ok=True)
                save(trial/'floor.json',plan)
                save(trial/'routes.json',paths|dict(waiting=populated))
                (folder/'audit').mkdir(exist_ok=True)
                table(folder/'audit/evidence-reviewed.csv',rows)
            check=verify_paths(trial,p)
            metrics.update(check)
            if check['chair_conflicts']:
                hard.append('seating clearance')
        if any(s.get('blocked') for s in paths['waiting'].values()):
            hard.append('blocked after seating')
        if any((s['route'] or s['kind']=='entry') and not s['verified'] for s in paths['scenarios']):
            hard.append('derived continuity')
        metrics['hard']=hard
    save(folder/'evaluation.json',metrics)
    view=overlay(p,cats,folder,folder)
    assert ref or all(t['public_end'] for t in view['routes_unverified'] if t['observed_path'])
    print(key,metrics['ledger_n'],metrics['real_door_count'],metrics['passed'],metrics['tested'],
          metrics['seats'],view['routes_supported'],(metrics['hard'] or [])[:5],flush=True)


def compare(root):
    rows={}
    for tag in ['A']+[a+str(i) for a in 'BC' for i in range(1,7)]:
        folder=(root/'zero' if tag=='C1' else root)/tag
        if (folder/'evaluation.json').exists():
            rows[tag]=read(folder/'evaluation.json')
    choice={a:select([v for k,v in rows.items() if k.startswith(a)]) for a in 'BC'}
    save(root/'selection.json',choice)
    save(root/'evaluation.json',rows)
    table(root/'comparison.csv',list(rows.values()))
    print(choice)


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    for tag in sys.argv[2:]:
        check(root,tag)
    compare(root)
