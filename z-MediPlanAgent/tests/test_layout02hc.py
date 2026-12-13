"""Check the unchanged thresholds, adverse cases, and the evidence behind each improvement."""
from copy import deepcopy
from itertools import combinations
import pytest
from shapely import Polygon, LineString, box, union_all
from shapely.geometry import shape

pytest.importorskip('ortools')
from experiments.layout02hc_run import B, SELECT, Program, trace, checked, SOURCES, read
from experiments.layout02hc_skew import candidate, orientation, in_frame
from experiments.layout02hc_ends import terminal_bays
from experiments.layout02hc_use import project, treatments, wall_rows
from experiments.layout02hb_check import independent, audit_layout, evaluate, seat_pass, caliper
from experiments.layout02hb_court import make_wing, propose
from experiments.layout02h_review import local, fit_rooms
from experiments.layout02e_use import network_use


def archived(n):
    if not (SOURCES[n]/'inputs.json').exists() or not (B/'manifest.json').exists():
        pytest.skip('Needs frozen offline archive')
    return read(SOURCES[n]/'inputs.json')


def test_original_blockage_and_fixed_equipment_are_separate():
    inp = archived(17)
    old = B/'H5-width'
    assert read(old/'routes.json')['blocked']==[['f_sample','brief:diagnostic_wait:1']]
    assert not any(v['passed'] for v in treatments(read(B/'H5-bay-door/floor_layout.json'),
                                                   trace('H5',17)).values())
    assert 6.15*3.5 > 1.01*next(v['unit_net_m2']['value'] for v in inp['design_brief']['rooms']
                               if v['id']=='treatment')


def test_nursing_swap_destroys_a_required_door():
    p = make_wing(archived(17),trace('H5',17))
    assert terminal_bays(p,*SELECT[:4],True)=='contact_brief:treatment:1_topology:patient_link:1'
    assert terminal_bays(p,9050,4220,1400,1499)=='shape_patient_link'
    assert terminal_bays(p,9150,4220,1400,1499)=='upper rail'


def test_aligned_door_and_wall_seating_keep_the_original_two_failures():
    archived(17)
    with checked(SOURCES[17]) as (store,inp):
        snapshot = deepcopy(inp)
        m = trace('H5',17)
        p = make_wing(inp,m)
        rooms = terminal_bays(p,*SELECT)
        before = propose(p,rooms,m,-1)
        plan = project(before,m,True)
        assert inp==snapshot and plan['spaces']==before['spaces']
        assert not independent(plan,m,inp)['issues']
        audit = audit_layout(store,plan)
        assert audit['status']=='passed'
        usage = evaluate(plan,audit)
        _,fits = fit_rooms(local(plan,m),{r['id']:r['type'] for r in audit['spaces']},False)
        missing = {k for k in usage['failures'] if not fits.get(k)}
        assert missing=={'brief:treatment:1','brief:treatment:2'}
        assert usage['seats']==23
        assert not network_use(plan,audit)['blocked']
        beds = treatments(plan,m)
        assert set(beds)==missing
        for k,v in beds.items():
            assert v['passed']
            assert box(*v['items']['bed']).area==pytest.approx(.902*2.108)
            assert min(box(*v['zones'][j]).area for j in ('left','right'))==pytest.approx(1.2*2.108)
        key = p.keys['diagnostic_wait']
        hall = Polygon(next(r['polygon']['exterior'] for r in plan['spaces'] if r['id']==key))
        doors = [d for d in audit['openings'] if key in (d['from_id'],d['to_id'])]
        w = wall_rows(hall,doors,audit,key)
        assert len(w['seats'])==len(w['stands'])==6
        assert not seat_pass(hall,doors,w['seats'])
        assert all((box(*g)&box(*h)).area<1e-7 for g,h in combinations(w['seats'],2))
        for d in doors:
            assert all(LineString(d['segment_m']).distance(box(*r))>=.9-1e-7 for r in w['seats'])


def test_skew_facade_contains_whole_door_and_rejects_shifted_segment():
    archived(23)
    with checked(SOURCES[23]) as (store,inp):
        p = Program(inp)
        m = orientation(p,trace('H1',23))
        assert p.land.covers(in_frame(m,m['shell']))
        layout,_ = candidate(p,m,(14800,1350,1350,50,3900,(5000,4500,4400)))
        assert len(layout['spaces'])==23 and len(layout['openings'])==27
        assert not independent(layout,m,inp)['issues']
        review = audit_layout(store,layout)
        assert review['status']=='passed'
        assert not evaluate(layout,review)['failures']
        assert len(network_use(layout,review)['routes'])==21
        for d in layout['openings'][-2:]:
            (x,y),(u,v) = d['segment']
            assert x!=u and y!=v and d['to_id'] is None
            assert LineString(d['segment']).length>=1.2
        layout['openings'][-1]['segment'][0][0]+=.001
        assert 'opening_027' in independent(layout,m,inp)['issues']
        assert audit_layout(store,layout)['status']=='failed'


@pytest.mark.parametrize('key',['H2','H3'])
def test_width_and_net_are_different_conditions(key):
    for n,h in [(23,28),(63,51),(154,86)]:
        p = Program(archived(n))
        m = trace(key,n)
        assert caliper(shape(m['shell']))>h
        assert shape(m['floor']).area>sum(p.a.values())
        if key=='H3':
            cores = union_all([shape(c) for c in m['cores']])
            assert (cores-shape(m['shell'])).area>0
            if n==154:
                upper = shape(m['floor']).area*(h/caliper(shape(m['shell'])))**2
                assert upper<.99*sum(p.a.values())
