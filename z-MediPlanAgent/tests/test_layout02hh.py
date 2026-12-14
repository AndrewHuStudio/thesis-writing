"""Blind archive contracts and synthetic interface tests, without extra full-floor solves."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import re
import pytest
from shapely import box,union_all,LineString
from shapely.geometry import shape,mapping

pytest.importorskip('ortools')
from experiments.layout02hf_audit import ACCEPTANCE,read,digest,calibrate
from experiments.layout02hf_inputs import validate
from experiments.layout02hf_organize import Program
from experiments.layout02hg_review import read_csv
from experiments.layout02hh_audit import CHAINS
from experiments.layout02hh_network import Network,infer,choice,orient,reframe
from experiments.layout02hh_feeders import bay
from experiments.layout02hh_review import program
from experiments.layout02hh_evidence import service_end
from experiments.layout02hh_run import run


@pytest.fixture(scope='module')
def root():
    path=ACCEPTANCE/'layout02h-h-20261214'
    if not (path/'readback.json').exists():
        pytest.skip('local blind archive required')
    return path


def test_dimension_consistency_and_stop():
    r=calibrate(CHAINS)
    assert r['mm_px']==pytest.approx(62.08118766)
    assert max(abs(t['relative_error']) for t in r['observations'])<.025
    with pytest.raises(ValueError):
        calibrate(CHAINS+[('drift',15000,(0,0),(285,0))])


def test_frozen_before_first_trial(root):
    freeze=read(root/'freeze.json')
    first=read(root/'zero-C1.json')
    assert freeze['commit']=='a24ec677a225344b23cddda92426b0d6f161fbe1'
    assert freeze['utc']<first['utc'] and first['frozen']==digest(root/'freeze.json')
    assert first['n']==13 and 'through entrance requires a unique interface, found 2' in first['trace']
    assert 'layout02hf_halls.py' in first['trace']
    assert read(root/'zero/organization.json')['analysis']['paired']==[]


def test_blind_input_and_revisions(root):
    a,b,c=[program(q).data for q in (root/'zero',root/'revision2',root)]
    for k in ['brief','semantics','topology']:
        assert a[k]==b[k]==c[k]
    for k in set(c['site'])-{'anchors','version'}:
        assert a['site'][k]==b['site'][k]==c['site'][k]
    for x,y,key in [(a,b,'E006'),(b,c,'E001')]:
        assert [v['id'] for v,w in zip(x['site']['anchors'],y['site']['anchors']) if v!=w]==[key]
    bad=deepcopy(c)
    bad['brief']['instances'][0]['polygon_px']=[]
    with pytest.raises(AssertionError):
        validate(bad)


def test_source_count_and_green_exclusion(root):
    meta=read(root/'audit/audit.json')
    p=program(root)
    assert len(p.area)==196 and len(p.fixed)==4 and len(p.cores)==13
    assert len(meta['isolated'])==11 and meta['components']==[189]+[1]*11
    assert len(read_csv(root/'audit/isolates.csv'))==11
    assert sum(p.area.values())==meta['indoor_area_px2']
    assert meta['ratio_sum']==pytest.approx(1)
    assert meta['openings']=={'door':180,'open_passage':1}


def test_history_overlay(root):
    old=read(root/'regression.json')
    assert [old[x]['files'] for x in 'fg']==[382,402]
    assert len(read_csv(root/'G-isolates.csv'))==14
    table={v['id']:v for v in read_csv(root/'history/C6/interfaces.csv')}
    assert table['R027']['evidence']=='open continuity'
    for key in ('R189','R190','R081','R082'):
        assert table[key]['found']=='[]' and table[key]['person_evidence']=='False'
    assert table['R124']['public_stop']=='S042'
    assert read(root/'history/B2/evidence.json')['routes_supported']['entry']==9


def test_service_direction_preserved_with_public_stop(root):
    p=program(root)
    for r in p.edges:
        if r['type']=='service':
            assert service_end(p,r)==r['target']
            assert service_end(p,r|dict(source=r['target'],target=r['source']))==r['target']
            assert not p.graph.has_edge(r['source'],r['target'])


def test_noncase_specific_construction():
    for name in ['network','feeders','loops','street','run']:
        src=Path('experiments',f'layout02hh_{name}.py').read_text('utf8')
        assert not re.search(r"['\"](?:S|P|R|E)\d{3}['\"]|天津|annotation.json|reference.json",src)


def test_discovery_depends_on_multientry_structure(root):
    p=program(root)
    q=infer(p)
    assert len(q['options'][0]['shared'])==5
    assert choice(q)=='parallel feeders'
    p.anchors.clear()
    assert choice(infer(p))=='prior family'


@pytest.mark.parametrize('m',[[0,1,-1,0,0,0],[-1,0,0,1,0,0],[0,-1,-1,0,0,0]])
def test_direction_recovered_without_room_footprints(root,m):
    p=program(root)
    fresh,inverse=orient(reframe(p.data,m))
    q=Program(fresh)
    assert inverse and q.shell.equals(p.shell)
    assert q.anchors==p.anchors and all(q.cores[k].equals(v) for k,v in p.cores.items())
    assert infer(q)==infer(p)


@pytest.mark.parametrize('n,w',[(4,240),(7,310),(9,390)])
def test_unequal_synthetic_frontages(n,w):
    keys=['leaf'+str(i) for i in range(n)]
    all_keys=['public','back','waiting',*keys]
    records=dict(brief=dict(instances=[
        dict(id=k,type='hall' if k not in keys else 'consultation',
             level='room' if k in keys else 'open_space',area_px2=(4700+i*90 if k in keys else 20000))
        for i,k in enumerate(all_keys)]),site=dict(mm_px=60,shell=mapping(box(0,0,w,600)),
           anchors=[],cores={},structure=[],courts=[]),topology=dict(relations=[
               dict(source=k,target='waiting',type='access',evidence=[]) for k in ['public','back',*keys]]))
    p=Network(records,dict(order='direct',reverse=False,auto=True))
    p.rear,p.street='back','public'
    end=bay(p,'waiting',0,w,0)
    assert set(p.cells)==set(keys)|{'waiting'}
    assert abs(union_all(list(p.cells.values())).area-w*end)<.1
    for k in keys:
        assert (p.cells[k].boundary&p.cells['waiting'].boundary).length>=20
        assert abs(p.cells[k].area-p.area[k])<.1


def test_attempt_cap_and_failed_slots(root):
    for tags in [['C1'],['B1'],['B7'],['C5','C5']]:
        with pytest.raises(ValueError):
            run(root,tags)
    rows=read(root/'evaluation.json')
    assert len(rows)==13 and rows['C1']['passed'] is None
    assert 'portal component' in rows['B1']['hard'] and 'portal component' in rows['C3']['hard']
    assert 'post-seat obstruction' in rows['C6']['hard']
    assert rows['B2']['hard']==rows['C2']['hard']==['derived continuity']


def test_paired_evaluation(root):
    rows=read(root/'evaluation.json')
    assert {rows[k]['input_sha256'] for k in ['A','B3','B4','B5','B6','C3','C4','C5','C6']}=={
        read(root/'input_hashes.json')['combined']}
    for j in range(3,7):
        a,b=[read(root/f'{letter}{j}'/'started.json') for letter in 'BC']
        assert a['sources']==b['sources']
    assert [read(root/'selection.json')[k]['selected'] for k in 'BC']==['B5','C5']


def test_evidence_not_promoted(root):
    p=program(root)
    status=read(root/'C5/evidence.json')
    assert status['geometry_hard']==[] and len(status['unconfirmed_relations'])==6
    assert status['located_openings']=={'door':180,'open_passage':1}
    assert len(status['entry_links'])==7 and len(status['fixed_open_space'])==4
    floor=read(root/'C5/floor.json')
    assert len(floor['relations'])==210
    assert Counter(w['purpose'] for w in floor['doors'])=={'door':180,'open_passage':1,'exterior':7}
    assert sum(e['evidence'] in ('open continuity','conceptual access','opening unresolved')
               for e in floor['relations'])==22
    for r in floor['relations']:
        if r['evidence'] in ('open continuity','conceptual access','opening unresolved','service'):
            assert all(w['id'] is None for w in r['witnesses'])
        for w in r['witnesses']:
            line=LineString(w['segment_m'])
            for k in [r['source'],r['target']]:
                poly=shape(floor['rooms_px'][k]) if k else p.shell
                from experiments.layout02hf_portals import metres
                assert metres(poly,p.mm/1000).boundary.buffer(.000001).covers(line)


def test_usage_and_mobility(root):
    for tag in ('B5','C5'):
        r=read(root/tag/'evaluation.json')
        assert r['hard']==[] and r['max_error_pct']<1
        assert r['entry_n']==7 and r['patient_n']==42 and r['public_service_n']==8
        assert not r['chair_conflicts'] and r['after_seat_pairs']==346
        assert len(r['failed'])+r['passed']==80 and len(r['unknown'])==116
        assert r['ledger_n']==200 and len(r['usage_nontarget'])==4
        trips=read(root/tag/'routes.json')
        assert trips['confirmed_staff'] is None and trips['clean_soiled'] is None
        assert all(t['stop']!=t['goal'] and t['verified'] for t in trips['scenarios'] if t['window'])


def test_area_balance(root):
    s=read(root/'C5/evaluation.json')
    a=s['allocation_m2']
    assert s['net_buildable_m2']==pytest.approx(a['waiting']+a['other_public']+a['non_transit']+s['residual_m2'])
    assert s['under_1_2_m2']+s['broad_3_m2']<=s['residual_m2']
    assert s['fragment_count']==25 and s['thin_parts']==11


def test_cross_case_limited_transfer(root):
    t=read(root/'transfer.json')
    assert sum(r['openings'] for r in t['f']['trials'] if r['supported'])==12
    assert t['g']['trials'][0]['skip']=='irregular envelope'


def test_only_distinct_passing_sheets(root):
    pages=read(root/'sheets.json')
    scores=read(root/'evaluation.json')
    expected={v['geometry_sha256'] for v in scores.values() if not v['reference'] and not v['hard']}
    full=[p for p in pages if p['section'] is None]
    assert len(full)==len(expected)==6
    assert {p['geometry'] for p in full}==expected
    assert all(p['geometry'] in expected and p['leaves']==180 and p['entrances']==7 for p in pages)
    assert all(not p['outside'] for p in read(root/'pdf-qa.json')['pages'])
