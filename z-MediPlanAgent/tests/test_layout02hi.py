"""Small synthetic banks plus independent archive checks. Never spend a new floor slot."""
from copy import deepcopy
from collections import Counter
import re
from pathlib import Path

import pytest
from shapely import box,LineString,Point,union_all
from shapely.geometry import shape,mapping
from experiments.layout02hf_audit import ACCEPTANCE,read,digest
from experiments.layout02hf_score import select
from experiments.layout02hi_rails import Campus,banks
from experiments.layout02hi_run import run
from experiments.layout02hi_review import openings,faces
from experiments.layout02hi_readback import connect
from experiments.layout02hf_portals import metres
from experiments.layout02hh_review import program


def synthetic(n):
    edges=[]
    def edge(a,b):
        edges.append(dict(id=str(len(edges)),type='access',source=a,target=b,evidence=[]))
    hubs=['near','mid','far','north','south']
    for cap in hubs[-2:]:
        for rail in hubs[:3]:
            edge(cap,rail)
    keys=list(hubs)
    for outer in ['near','far']:
        for i in range(n):
            k=outer+str(i)
            keys.append(k)
            edge(outer,k)
            edge(k,'mid')
    return dict(site=dict(shell=mapping(box(0,0,100,100)),cores={},anchors=[],mm_px=100,
                 structure=[],courts=[]),brief=dict(instances=[dict(id=k,type='room',area_px2=100,
                 level='open_space' if k in hubs else 'room') for k in keys]),
                 topology=dict(relations=edges))


def test_inference_and_exact_fit_for_different_counts():
    for count in (3,6):
        p=Campus(synthetic(count),dict(order='direct',reverse=False))
        [r]=banks(p)
        assert r['mid']=='mid' and r['caps']==['north','south']
        y=p.layer(r,0,80,100,'far')
        assert union_all(list(p.cells.values())).symmetric_difference(box(0,y,80,100)).area<.002
        assert all((g.boundary&p.cells['mid'].boundary).length>0 for k,g in p.cells.items() if k[-1].isdigit())
    assert banks(Campus(synthetic(2),{}))==[]


def test_entrances_share_a_room_without_merging_points():
    data=synthetic(3)
    data['brief']['instances']=[dict(id='foyer',area_px2=10000,level='open_space',type='hall')]
    data['topology']['relations']=[]
    for i in [25,75]:
        data['site']['anchors'].append(dict(id=str(i),target='foyer',wall=[i,0]))
        data['topology']['relations'].append(dict(id=str(i),type='entrance',source=None,target='foyer'))
    p=Campus(data,{})
    plan=openings(p,{'foyer':p.shell})
    assert len(plan['doors'])==2 and not plan['issues']
    rooms={'foyer':metres(p.shell,.1)}
    assert faces(p,plan,rooms,False)[1]==[]
    damaged=deepcopy(plan)
    damaged['doors'][1]['segment_m']=damaged['doors'][0]['segment_m']
    assert '75' in faces(p,damaged,rooms,False)[1]


def test_accessible_vacancy_requires_a_real_face():
    public={'hall':box(0,0,5,5)}
    assert connect(box(5,0,8,4),public,1.2)==['hall']
    assert not connect(box(5,5,8,8),public,1.2)
    assert not connect(box(5,4.2,8,8),public,1.2)


def test_insufficient_hard_constraints_cannot_be_outvoted():
    bad=dict(hard=['missing edge'],passed=500,seats=1000,reference=False)
    assert select([bad])['selected'] is None


def test_no_source_keys_in_solver():
    for name in ('run','rails','arc','returns','street'):
        source=Path(f'experiments/layout02hi_{name}.py').read_text('utf8')
        assert not re.search(r'\b[SRPE]\d{2,}\b|学府医院|annotation\.json|reference\.json',source)


@pytest.fixture(scope='module')
def root():
    d=ACCEPTANCE/'layout02h-i-20261214'
    if not (d/'space.json').exists():
        pytest.skip('local study archive required')
    return d


def test_freeze_and_budget(root):
    freeze=read(root/'freeze.json')
    assert digest(root/'frozen.zip')==freeze['archive']
    assert freeze['commit']=='41852fc94143af0d3237df3fa7577e0149a04593'
    first=read(root/'frozen-first/C2/generation.json')
    assert 'prior strategy' in first['rejection'] and len(first['missing'])==216
    assert len(read(root/'evaluation.json'))==13
    for tag in ('B1','C1','C7'):
        with pytest.raises(ValueError):
            run(root,[tag])
    assert all(not r['mismatches'] for r in read(root/'regression.json'))


def test_sanitized_and_renamed_graph(root):
    p=program(root)
    assert len(p.area)==231 and len(p.fixed)==6
    assert not any('polygon_px' in t for t in p.spaces.values())
    assert all('position_px' not in t and 'openings' not in t for t in p.edges)
    data=deepcopy(p.data)
    ids={k:'anon-'+str(i*13) for i,k in enumerate(sorted(p.area))}
    for s in data['brief']['instances']:
        s.update(id=ids[s['id']],name='blind')
    for e in data['topology']['relations']:
        for k in ['source','target']:
            if e[k]:
                e[k]=ids[e[k]]
    for a in data['site']['anchors']:
        a['target']=ids[a['target']]
    data['site']['cores']={ids[k]:v for k,v in data['site']['cores'].items()}
    q=Campus(data,dict(auto=True))
    q.choose()
    assert q.job['family']=='court banks'
    assert {r['mid'] for r in q.info['banks']}=={ids[k] for k in ('S133','S194','S222')}


@pytest.mark.parametrize('tag',['B5','B6','C5','C6'])
def test_actual_eligible_plan(root,tag):
    p=program(root)
    d=root/tag
    plan=read(d/'floor.json')
    scores=read(d/'evaluation.json')
    assert not scores['hard'] and not scores['calibrated']
    assert set(plan['rooms_px'])==set(p.spaces)
    assert len(plan['landscape_px'])==6
    assert all(shape(x).equals(shape(plan['landscape_px'][x['id']])) for x in p.data['site']['courts'])
    rooms={k:shape(v) for k,v in plan['rooms_px'].items()}
    assert all(r.is_valid and abs(r.area/p.area[k]-1)<=.01 for k,r in rooms.items())
    raw=read(d/'generation.json')['geometry']
    assert all(shape(raw[k]).equals(g) for k,g in p.cores.items())
    # The inherited portal stage inserts vertices along sloping faces. Test the frozen
    # post-noding rule in solver units in addition to exact equality before noding.
    assert all(rooms[k].hausdorff_distance(g)*.062<=1e-6 for k,g in p.cores.items())
    all_rooms=union_all(list(rooms.values()))
    assert (all_rooms-p.shell).area<.00026
    assert sum(t.area for t in rooms.values())-all_rooms.area<.00026
    actual={r['relation']:r for r in plan['relations']}
    assert len(actual)==len(p.edges)==317
    assert Counter(w['purpose'] for w in plan['doors'])==dict(door=276,open_passage=4,exterior=4)
    for e in p.edges:
        r=actual[e['id']]
        assert (r['kind'],r['source'],r['target'])==(e['type'],e['source'],e['target'])
        if not e.get('evidence') and e['type']!='entrance':
            assert not any(w['id'] for w in r['witnesses'])
        for w in r['witnesses']:
            line=LineString([(x/.062,y/.062) for x,y in w['segment_m']])
            for k in [r['source'],r['target']]:
                assert (rooms[k] if k else p.shell).boundary.buffer(.00002).covers(line)
    gates={a['id']:Point(a['wall']) for a in p.data['site']['anchors']}
    for w in plan['doors']:
        if w['id'] in gates:
            assert LineString(w['segment_m']).centroid.distance(metres(gates[w['id']],.062))<1e-6
    assert scores['tested']+len(scores['unknown'])==231
    assert scores['passed']+len(scores['failed'])==scores['tested']


def test_transport_is_evidence_limited(root):
    data=read(root/'C6/floor.json')
    relations={r['relation']:r for r in data['relations']}
    paths=read(root/'C6/routes.json')
    assert all(t['continuous'] for t in paths['backbone'].values())
    assert not any(t.get('blocked') for t in paths['waiting'].values())
    assert not paths['confirmed_staff'] and not paths['clean_soiled']
    unresolved=[]
    for s in paths['scenarios']:
        if not s['verified']:
            unresolved.append(s['goal'])
        for i,leg in enumerate(s['parts']):
            for key in leg['via']:
                r=relations[key]
                assert r['evidence'] not in ('conceptual access','opening unresolved')
                if r['kind']=='service':
                    assert key==s['window'] and leg['space_id']==s['stop'] and i==len(s['parts'])-1
    assert unresolved==['S148','S148']


def test_same_strategy_is_not_an_independent_floor(root):
    results=read(root/'evaluation.json')
    assert all(results[f'B{i}']['geometry_sha256']==results[f'C{i}']['geometry_sha256'] for i in range(2,7))
    sheets=read(root/'sheets.json')
    floors=[r['geometry'] for r in sheets if not r['section']]
    assert len(floors)==len(set(floors))==2
    assert all(not results[r['source']]['hard'] for r in sheets)
