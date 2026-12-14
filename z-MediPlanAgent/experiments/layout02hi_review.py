"""Independent readback in scan coordinates. Legacy *_m values are conditional solver units."""
from copy import copy
from itertools import combinations
from collections import Counter
from statistics import mean
import sys
import networkx as nx
from shapely import Polygon,LineString,union_all
from shapely.geometry import shape
from experiments.layout02hf_audit import ACCEPTANCE,read,save,table,digest,fingerprint
from experiments.layout02hf_inputs import validate
from experiments.layout02hf_portals import materialize,metres,original
from experiments.layout02hf_review import room_checks,relation_review,proportions
from experiments.layout02hf_score import select
from experiments.layout02hg_review import read_csv
from experiments.layout02hg_score import verify_paths
from experiments.layout02hh_review import program
from experiments.layout02hi_traffic import walk


def inputs(p):
    """One entrance per destination per batch for the legacy target-keyed implementation."""
    work=copy(p)
    work.edges=[e for e in p.edges if e['type']!='entrance']
    yield work
    for a in p.data['site']['anchors']:
        work=copy(p)
        work.anchors={a['target']:a['wall']}
        work.edges=[e for e in p.edges if e['id']==a['id']]
        assert len(work.edges)==1 and work.edges[0]['target']==a['target']
        yield work


def openings(p,raw):
    parts=[materialize(group,raw) for group in inputs(p)]
    plan=dict(parts[0])
    for key in ['doors','relations','issues']:
        plan[key]=[item for part in parts for item in part[key]]
    return plan


def faces(p,plan,rooms,ref):
    rows,issues=[],[]
    for part in inputs(p):
        ids={r['id'] for r in part.edges}
        local={k:[r for r in plan[k] if r['relation'] in ids] for k in ['doors','relations']}
        checks,invalid,_=relation_review(part,local,rooms,ref)
        rows+=checks
        issues+=invalid
    assert Counter(r['id'] for r in rows)==Counter(r['id'] for r in p.edges)
    if not ref:
        actual=[w for r in plan['relations'] for w in r['witnesses'] if w['id']]
        assert actual==plan['doors'] and len(actual)==len({w['id'] for w in actual})
        for a,b in combinations(actual,2):
            if a['to_id'] and b['to_id']:
                continue
            if LineString(a['segment_m']).distance(LineString(b['segment_m']))<.04999:
                issues.append('clash '+a['id']+' '+b['id'])
    return rows,issues


def check(root,key):
    folder=root/key
    folder.mkdir(exist_ok=True)
    p=program(root)
    ref=key=='A'
    if ref:
        data=read(root/'audit/reference.json')
        raw={s['id']:Polygon(s['polygon_px']) for s in data['spaces'] if s['id'] in p.area}
        # Cancel the archive reader's legacy rotation of point evidence, retaining the native frame.
        for r in data['relations']:
            for item in [r] if r['type']=='entrance' else r.get('openings',[]):
                x,y=item['position_px']
                item['position_px']=[2444-y,x]
        plan=original(p,data,raw)
        job={}
    else:
        source=root/'frozen-first/C2' if key=='C1' else folder
        result=read(source/'generation.json')
        stamp=read(source/'started.json')
        assert stamp['input_sha256']==validate(p.data)
        assert all(digest(root/'versions'/(h+'.txt'))==h for h in stamp['sources'].values())
        job=dict(strategy=result['job'],rejection=result['rejection'],generation_s=result['elapsed_s'])
        if result['missing']:
            save(folder/'evaluation.json',dict(name=key,**job,reference=False,ledger_n=len(result['geometry'])+
                len(p.fixed),tested=0,unknown=sorted(p.area),input_sha256=validate(p.data),hard=['construction'],
                missing=result['missing']))
            return
        plan=openings(p,{k:shape(v) for k,v in result['geometry'].items()})
    cats={r['id']:r['category'] for r in read_csv(root/'audit/evidence.csv')}
    kinds={r['id']:r['kind'] for r in read_csv(root/'audit/points.csv')}
    for r in plan['relations']:
        r['evidence']=cats[r['relation']]
        for w in r['witnesses']:
            if w['id'] in kinds:
                w['opening_kind']=kinds[w['id']]
                if not ref and w['opening_kind']=='open_passage':
                    w['purpose']='open_passage'
            elif r['evidence'] in ('conceptual access','opening unresolved'):
                assert not w['id']
                w['purpose']='contact check only'
    plan['landscape_px']={c['id']:c for c in p.data['site']['courts']}
    plan['calibrated']=False
    save(folder/'floor.json',plan)
    unit=p.mm/1000
    rooms={k:metres(shape(g),unit) for k,g in plan['rooms_px'].items()}
    rows,hard=faces(p,plan,rooms,ref)
    graph=nx.Graph()
    graph.add_nodes_from(p.spaces)
    for r in rows:
        r['category']=cats[r['id']]
        if r['kind']=='access' and r['verified']:
            graph.add_edge(r['source'],r['target'])
    if not ref and {frozenset(c) for c in nx.connected_components(graph)}!={
            frozenset(c) for c in nx.connected_components(p.graph)}:
        hard.append('components')
    paths=walk(p,plan,rooms,ref)
    uses=room_checks(p,rooms,plan,paths)
    for k in rooms:
        if not ref and any(k in (r['source'],r['target']) and r['expected_ids']!=r['found'] for r in rows):
            uses[k]=dict(trial=None,passed=None,witness=None,unverified='incomplete doorway set')
    save(folder/'routes.json',paths)
    save(folder/'usage.json',uses)
    table(folder/'routes.csv',[{k:v for k,v in t.items() if k!='parts'} for t in paths['scenarios']])
    table(folder/'openings.csv',plan['doors'])
    table(folder/'relations.csv',rows)
    details=[]
    keep=metres(union_all(p.fixed),unit)
    shell=metres(p.shell,unit)
    reserve=metres(union_all(list(p.cores.values())),unit)
    geo=union_all(list(rooms.values()))
    for k,g in rooms.items():
        delta=g.area/p.spaces[k]['area_m2']-1
        if (not g.is_valid or g.geom_type!='Polygon' or abs(delta)>.01
            or k in p.cores and g.hausdorff_distance(metres(p.cores[k],unit))>1e-6):
            hard.append('geometry '+k)
        details.append(dict(id=k,name=p.spaces[k]['name'],type=p.spaces[k]['type'],scope=p.spaces[k]['scope'],
            target_px2=p.area[k],area_px2=g.area/unit**2,aspect=proportions(g),error_pct=delta*100,
            outside_px2=(g-shell).area/unit**2,landscape_px2=(g&keep).area/unit**2)|uses[k])
    fixed=[dict(id=k,name=v['name'],type='landscape',area_px2=shape(v).area,passed=None,
                unverified='fixed landscape') for k,v in plan['landscape_px'].items()]
    table(folder/'rooms.csv',details+fixed)
    overlap=max(0,sum(g.area for g in rooms.values())-geo.area)
    outside,conflict=(geo-shell).area,(geo&keep).area
    core=(union_all([g for k,g in rooms.items() if k not in p.cores])&reserve).area
    if max(outside,overlap,conflict)>1e-6 or core>.00002:
        hard.append('shell, structure or overlap')
    if set(rooms)!=set(p.area):
        hard.append('instances')
    groups={}
    for k in sorted(p.hubs):
        members={k}|{j for c in p.local(k) for j in c}
        groups[k]=dict(members=sorted(members),connected=union_all([rooms[j] for j in members]).geom_type=='Polygon')
    save(folder/'groups.json',groups)
    if not ref:
        # The G verifier requires nonempty seat blocks. Preserve all failed trials in routes.json.
        populated={k:v for k,v in paths['waiting'].items() if v.get('accepted')}
        trial=folder/'seat-readback'
        trial.mkdir(exist_ok=True)
        (folder/'audit').mkdir(exist_ok=True)
        table(folder/'audit/evidence-reviewed.csv',read_csv(root/'audit/evidence.csv'))
        save(trial/'floor.json',plan)
        save(trial/'routes.json',paths|dict(waiting=populated))
        extra=verify_paths(trial,p)
        if extra['chair_conflicts'] or any(v.get('blocked') for v in paths['waiting'].values()):
            hard.append('seat clearance')
        if any((v['route'] or v['kind']=='entry') and not v['verified'] for v in paths['scenarios']):
            hard.append('derived continuity')
        hard.extend('backbone '+k for k,v in paths['backbone'].items() if not v['continuous'])
    else:
        extra={}
    result=dict(name=key,**job,input_sha256=validate(p.data),reference=ref,calibrated=False,
        geometry_sha256=fingerprint(plan['rooms_px']),ledger_n=len(rooms)+len(fixed),
        hard=None if ref else sorted(set(hard)),outside_px2=outside/unit**2,overlap_px2=overlap/unit**2,
        core_px2=core/unit**2,landscape_px2=conflict/unit**2,max_error_pct=max(abs(r['error_pct']) for r in details),
        ratio=mean(t['aspect'] for t in details if p.spaces[t['id']]['level']=='room'),
        real_door_count=sum(w.get('opening_kind')=='door' for w in plan['doors']),
        open_passages=sum(w.get('opening_kind')=='open_passage' for w in plan['doors']),
        entries=sum(not w['to_id'] for w in plan['doors']),
        evidence_support=None if ref else Counter(t['category'] for t in rows if t['verified']),
        groups=sum(v['connected'] for v in groups.values()),tested=sum(t['passed'] is not None for t in uses.values()),
        passed=sum(t['passed'] is True for t in uses.values()),unknown=sorted(k for k,t in uses.items() if t['passed'] is None),
        failed=sorted(k for k,t in uses.items() if t['passed'] is False),
        seats=None if ref else sum(len(v.get('accepted',[])) for v in paths['waiting'].values()),**extra)
    for kind in ['entry','patient','public_service']:
        routes=[v for v in paths['scenarios'] if v['kind']==kind]
        lengths=[v['length_m'] for v in routes if v['verified']]
        result[kind+'_m']=mean(lengths) if lengths else None
        result[kind+'_px']=mean(lengths)/unit if lengths else None
        result[kind+'_counts']=[len(lengths),len(routes)]
    save(folder/'evaluation.json',result)
    print(key,result['passed'],result['tested'],result['seats'],result['hard'],flush=True)


def compare(root):
    scores={f.parent.name:read(f) for f in sorted(root.glob('*/evaluation.json')) if len(f.parent.name)<=2}
    save(root/'selection.json',{k:select([v for t,v in scores.items() if t.startswith(k)]) for k in 'BC'})
    save(root/'evaluation.json',scores)
    table(root/'comparison.csv',list(scores.values()))


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    table(root/'audit/evidence-reviewed.csv',read_csv(root/'audit/evidence.csv'))
    for key in sys.argv[2:]:
        check(root,key)
    compare(root)
