"""02H-F contract tests. Read the allotted trials without generating additional candidates."""
from copy import deepcopy
from itertools import combinations
import json
from math import dist
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from shapely import Point, Polygon, box, LineString, union_all
from shapely.geometry import shape

pytest.importorskip('ortools')
from experiments.layout02hf_audit import calibrate, upright, SAMPLES, ACCEPTANCE, read, digest
from experiments.layout02hf_inputs import strip, validate, FILES
from experiments.layout02hf_organize import cut, Program, Unsupported
from experiments.layout02hf_banks import apportion
from experiments.layout02hf_paths import Navigation, scenarios
from experiments.layout02hf_portals import node
from experiments.layout02hf_review import relation_review
from experiments.layout02hf_score import select


@pytest.fixture(scope='module')
def root():
    q = ACCEPTANCE/'layout02h-f-20261214'
    if not (q/'selection.json').exists():
        pytest.skip('requires local blind trial archive')
    return q


@pytest.fixture(scope='module')
def data(root):
    return {k:read(root/'blind'/f'{k}.json') for k in FILES}


def test_scale_both_directions_and_disagreement_stops_metric_generation():
    calibrated = calibrate(SAMPLES)
    assert 46<calibrated['mm_px']<48
    assert upright([2,3])==(3,2442)
    with pytest.raises(ValueError,match='disagree'):
        calibrate([*SAMPLES,('outlier',20000,(0,0),(0,100))])


def test_off_axis_cut_uses_area_and_preserves_holes():
    poly = Polygon([(0,0),(100,0),(100,80),(0,120)])-box(11,10,21,30)
    assert cut(poly,0,8500).area==pytest.approx(8500,abs=.01)
    assert cut(poly,1,3500,True).area==pytest.approx(3500,abs=.01)
    with pytest.raises(Unsupported):
        cut(poly,1,20000)


def test_cp_assigns_bundles_intact_and_rejects_capacity():
    p = SimpleNamespace(area={'a':12,'b':7,'c':6},log=[])
    assert apportion(p,[['a','b'],['c']],[(4,5),(2,4)])==[[['a','b']],[['c']]]
    with pytest.raises(Unsupported):
        apportion(p,[['a','b'],['c']],[(4,4),(3,4)])


def test_blind_file_guard_rejects_even_existing_non_manifest_file(tmp_path):
    ok,bad = tmp_path/'allowed',tmp_path/'withheld'
    ok.write_text('yes')
    bad.write_text('secret')
    script = """from experiments.layout02hf_run import lock, Path, sys
ok,bad = map(Path,sys.argv[1:])
lock([ok])
assert ok.read_text()=='yes'
bad.read_bytes()
"""
    outcome = subprocess.run([sys.executable,'-c',script,str(ok),str(bad)],capture_output=True)
    assert outcome.returncode!=0 and b'PermissionError: not in blind manifest' in outcome.stderr


def test_almost_collinear_t_joint_does_not_bridge_a_real_gap():
    original = {'a':Polygon([(0,0),(100,100),(0,100)]),
                'b':Polygon([(50,49.999999),(0,0),(50,0)]),'c':box(101,91,108,99)}
    result = node(original)
    assert (result['a'].boundary & result['b'].boundary).length>70
    assert result['c'].distance(result['a'])>0


def test_clearance_around_void_and_blocked_neck():
    start = [[0,1],[0,3]]
    end = [[12,1],[12,3]]
    floor = box(0,0,12,8)-box(4,1,8,6)
    path = Navigation(floor).path(start,end)
    assert path and floor.buffer(1e-8).covers(LineString(path))
    assert floor.boundary.distance(LineString(path[1:-1]))>=.60-1e-6
    assert Navigation(box(0,0,12,8)-box(4,1,8,7)).path(start,end) is None


def test_authoritative_metadata_and_disconnected_spaces(root,data):
    p = Program(data)
    assert len(p.spaces)==100 and p.graph.number_of_edges()==98
    assert len(p.anchors)==9 and len(p.cores)==10
    assert sum(s['scope']=='clinical_wing_undetermined' for s in p.spaces.values())==14
    assert sum(p.graph.degree(k)==0 for k in p.spaces)==9
    assert not p.graph.has_edge('S108','S107')
    assert p.graph.has_edge('S108','S110')
    assert sorted(v['id'] for v in read(root/'audit/reference.json')['spaces'])==sorted(p.area)


def test_room_translation_or_moving_a_door_dot_cannot_change_blind_input(root,data):
    raw = read(root/'audit/reference.json')
    room = next(s for s in raw['spaces'] if s['level']=='room')
    room['polygon_px'] = [[x+100,y-40] for x,y in room['polygon_px']]
    raw['relations'][0]['openings'][0]['position_px'] = [11111,22222]
    assert strip(raw,data['site'])==data
    assert validate(data)==read(root/'organization.json')['input_sha256']
    for field in ('position_px','polygon_px','bbox'):
        dirty = deepcopy(data)
        dirty['brief']['instances'][0][field] = [0,0]
        with pytest.raises(AssertionError):
            validate(dirty)


def test_decisions_do_not_use_names_or_original_id_sequences(data):
    p = Program(data)
    r = p.classify()
    assert len(r['spines'])==2 and len(r['fans'])==2
    assert r['centre']=='S097'
    other = deepcopy(data)
    for s in other['brief']['instances']:
        s['name'] = 'hidden'
    assert Program(other).classify()==r
    import re
    for module in ('organize','banks','halls','run','portals'):
        src = Path(f'experiments/layout02hf_{module}.py').read_text('utf8')
        assert not re.search(r"""['"](?:S\d{3}|E\d{2}|R\d{3})['"]""",src)


def test_exact_budget_and_rejected_trials_remain(root):
    rows = read(root/'evaluation.json')
    assert len(rows)==13
    assert rows['B1']['hard'] and rows['C1']['n']==81
    assert rows['B2']['hard']==rows['C2']['hard']==['portal component']
    assert len({r['input_sha256'] for r in rows.values()})==1
    for k in 'BC':
        subset = [v for tag,v in rows.items() if tag.startswith(k)]
        assert len(subset)==6 and select(subset)['eligible']==4
        assert select(subset)['selected']==k+'5'
        for row in subset:
            if not row['hard']:
                assert row['n']==100 and row['access']==98 and row['doors']==92 and row['entries']==9
                assert row['overlap_m2']<1e-6 and row['outer_m2']<1e-6 and row['structure_m2']<1e-6
                assert row['max_error_pct']<1 and row['unchanged']==0
    assert read(root/'C5/floor.json')==read(root/'B5/floor.json')


def test_physical_openings_distinct_from_conceptual_and_service(root,data):
    plan = read(root/'C5/floor.json')
    p = Program(data)
    rooms = {k:shape(g) for k,g in plan['rooms_px'].items()}
    for r in plan['relations']:
        if r['kind']=='service':
            assert all(v['purpose']=='service' and v['id'] is None for v in r['witnesses'])
    assert sum(w['purpose']=='continuous' and w['id'] is None for r in plan['relations']
               for w in r['witnesses'])==11
    for o in plan['doors']:
        line = LineString([(x*1000/p.mm,y*1000/p.mm) for x,y in o['segment_m']])
        for k in (o['from_id'],o['to_id']):
            assert (rooms[k] if k else p.shell).boundary.buffer(.00001).covers(line)
    assert len([o for o in plan['doors'] if not o['to_id']])==9


def test_reviewer_rejects_a_shifted_opening(root,data):
    from experiments.layout02hf_portals import metres
    plan = read(root/'B5/floor.json')
    p = Program(data)
    rooms = {k:metres(shape(g),p.mm/1000) for k,g in plan['rooms_px'].items()}
    plan['relations'][0]['witnesses'][0]['segment_m'] = [[0,0],[1.2,0]]
    assert plan['relations'][0]['relation'] in relation_review(p,plan,rooms,False)[1]


def test_do_not_invent_paths_or_usage_passes(root,data):
    p = Program(data)
    p.classify()
    assert {q['goal'] for q in scenarios(p) if not q['route']}=={'S009','S010','S011','S103'}
    paths = read(root/'C5/routes.json')
    assert sum(v['verified'] for v in paths['scenarios'])==35
    assert paths['confirmed_staff'] is None and paths['outside'] is None
    assert all(not v['blocked'] for v in paths['waiting'].values())
    assert sum(len(v['accepted']) for v in paths['waiting'].values())==87
    assert sum(v['pairs'] for v in paths['waiting'].values())==62
    usage = read(root/'C5/usage.json')
    assert sum(v['passed'] is True for v in usage.values())==8
    assert sum(v['passed'] is None for v in usage.values())==72
    assert sum(v['passed'] is False for v in usage.values())==20
    assert usage['S012']['passed'] is None
    assert usage['S012']['unverified']=='unsupported clinical door count'
    old = read(root/'initial-review/C5/usage.json')
    assert old['S012']['passed'] is False
    assert all(v==old[k] for k,v in usage.items() if k!='S012')
    tested = [s for s in p.spaces.values() if s['type']=='consultation' and usage[s['id']]['passed'] is not None]
    assert len(tested)==16
    assert sum(s['area_m2']<3.35*4.2 for s in tested)==15
    assert usage['S049']['passed'] is None and not usage['S064']['passed']
    assert read(root/'A/evaluation.json')['seats'] is None
