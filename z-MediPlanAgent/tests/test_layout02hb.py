"""Regression on the frozen formal programmes. Run full route replay separately."""
from copy import deepcopy
import pytest
from shapely import box
from shapely.geometry import shape

pytest.importorskip('ortools')
from experiments.layout02hb_check import independent, seat_pass, audit_layout, evaluate
from experiments.layout02hb_run import (BASE, SOURCES, Program, trace, build, propose, make_wing, checked,
                                         assemble, small, folded, double_court, central_entries, read)
from experiments.layout02h_review import local, fit_rooms


def source(n):
    if not (SOURCES[n]/'inputs.json').exists():
        pytest.skip('Local frozen programme unavailable')
    return read(SOURCES[n]/'inputs.json')


def test_narrow_turn_cannot_be_counted_as_usable():
    p=box(0,0,2.3,6)
    doors=[dict(id='a',segment_m=[[0,3],[0,4.2]]),dict(id='b',segment_m=[[2.3,.5],[2.3,1.7]])]
    assert not seat_pass(p,doors,[])
    assert seat_pass(p,doors,[[1.1,3,2.3,3.6]])==[['a','b']]


def test_sources_remain_excluded_even_for_a_multi_court_mask():
    for k,n in zip(range(1,6),[0,4,1,2,1]):
        m=trace(f'H{k}',63,k==4)
        assert len(read(BASE/f'boundary/H{k}.json')['courts'])==n
        floor=shape(m['floor'])
        assert not (floor & shape(m['court'])).area
        assert all((floor & shape(g)).area==0 for g in m['cores'])


@pytest.mark.parametrize('n,generate,args,edges',[
    (23,small,(14600,1350),25),(63,folded,(24300,1300,6400),71),
    (154,double_court,(38000,1450,26700,36400),171)])
def test_complete_graph_and_exact_wall_segments(n,generate,args,edges):
    inp=source(n)
    snapshot=deepcopy(inp)
    p=Program(inp)
    m=trace('H4',n,n==63)
    plan=generate(p,m,*args)
    if n==154:
        plan=central_entries(p,m,plan,round(324*m['mm_per_px'])+4200)
    layout,_=assemble(p,m,plan)
    assert inp==snapshot and len(layout['spaces'])==n
    assert sum(bool(o['to_id']) for o in layout['openings'])==edges
    check=independent(layout,m,inp)
    assert not check['issues'] and check['outer']==check['in_cores']==check['in_court']==0
    assert all(abs(s.area/p.a[k]-1)<=.01 for k,s in plan[0].items() if k in p.a)
    layout['openings'].pop(0)
    assert 'relations' in independent(layout,m,inp)['issues']


def test_h5_use_improves_but_wider_room_breaks_the_portal():
    source(17)
    m=trace('H5',17)
    assert m==read(BASE/'C/mask.json')
    with checked(SOURCES[17]) as (store,inp):
        p=make_wing(inp,m)
        for w in [2740,2800]:
            rooms=build(p,2980,9150,1250,w,4200,5298,-1,'side')
            layout=propose(p,rooms,m)
            assert not independent(layout,m,inp)['issues']
            audit=audit_layout(store,layout)
            assert audit['status']=='passed'
            usage=evaluate(layout,audit)
            assert usage['rooms']['brief:clean_store:1']['witness']
            assert (usage['rooms']['brief:sample:1']['witness'] is None)==(w==2740)
            assert all(f'brief:treatment:{i}' in usage['failures'] for i in (1,2))
            _,fits=fit_rooms(local(layout,m),{r['id']:r['type'] for r in audit['spaces']},False)
            assert len(fits)==3 and all(fits.values())
            key='brief:diagnostic_wait:1'
            doors=[d for d in audit['openings'] if key in (d['from_id'],d['to_id'])]
            poly=next(s for s in layout['spaces'] if s['id']==key)
            from shapely import Polygon
            assert bool(seat_pass(Polygon(poly['polygon']['exterior']),doors,[]))==(w==2800)


def test_opposing_rows_leave_room_for_the_doors_and_each_approach():
    from itertools import combinations
    from shapely import Point, Polygon, union_all
    from experiments.layout02hb_check import extra_seats
    source(17)
    with checked(SOURCES[17]) as (store,inp):
        m=trace('H5',17)
        p=make_wing(inp,m)
        rooms=build(p,2980,9150,1250,2740,4200,5298,-1,'side')
        layout=propose(p,rooms,m)
        # Accepted single-door intervention on the same common wall.
        door=next(o for o in layout['openings'] if o['id']=='opening_004')
        door['segment']=[[17.729,22.751],[18.929,22.751]]
        audit=audit_layout(store,layout)
        assert audit['status']=='passed'
        assert evaluate(layout,audit)['seats']==18
        for key,expected in [('brief:diagnostic_wait:1',5),('brief:wait:1',20)]:
            poly=Polygon(next(s['polygon']['exterior'] for s in layout['spaces'] if s['id']==key))
            doors=[o for o in audit['openings'] if key in (o['from_id'],o['to_id'])]
            result=extra_seats(poly,doors,audit,key)
            assert len(result['seats'])==len(result['stands'])==expected
            rects=[box(*r) for r in result['seats']]
            assert all(abs(g.area-.72)<1e-7 and poly.buffer(1e-7).covers(g) for g in rects)
            assert all((a & b).area<1e-7 for a,b in combinations(rects,2))
            assert not seat_pass(poly,doors,result['seats'])
            surface=poly-union_all(rects)
            assert all(surface.covers(Point(q)) and surface.boundary.distance(Point(q))>=.6
                       for q in result['stands'])


def test_minimum_width_bounds_rotated_fits():
    from experiments.layout02hb_check import caliper
    for n,h in [(23,28),(63,51),(154,86)]:
        for key in ('H2','H3'):
            assert caliper(shape(trace(key,n)['shell']))>h
        assert caliper(shape(trace('H4',n,n==63)['shell']))<h
