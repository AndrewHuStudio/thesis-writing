"""Regression for a loose traffic rectangle and singleton units in an occupied-cell study."""
import pytest

from layout_engine.cold_floor import refit
from layout_engine.openings import common


def trial(clear=2.7, *, accepted=False):
    land=dict(polygon=dict(exterior=[[0,0],[36,0],[36,36],[0,36]]))
    p=dict(layout_site=dict(units="m",boundary=land,buildable_areas=[land]),
           gross=[20,300],traffic_design=dict(nodes=["access"],single_span=[]))
    boxes={"access":[4,5,19,12.4],"office":[4,12.4,8,16.4],"exam":[8,12.4,12,16.4]}
    nodes={k:dict(group="unit/"+k,kind="room",transit=False) for k in ("office","exam")}
    nodes["access"]=dict(kind="traffic",transit=True,group="back")
    rel=[dict(id=k,a="access",b=k,type="door",roles=["staff"],level="must") for k in ("office","exam")]
    rel.append(dict(id="wall",type="wall",a="office",b="exam",width=2.4,level="must",roles=[]))
    g=dict(nodes=nodes,relations=rel,explicit_passages=True)
    sizes={k:dict(area=12,short=3,cap=21,programme_target=15) for k in ("office","exam")}
    sizes["access"]=dict(area=0,short=clear,cap=300,aspect=20)
    pos=dict(boxes=boxes,gates={},state={k:[round(x*10) for x in v] for k,v in boxes.items()})
    row=dict(plan=dict(boxes=boxes,doors=[],pitch=7.4,reference_pitch=7.4),gaps=[],
             errors=[] if accepted else ["post/geometry review"])
    def check(problem,graph,specs,result,pitch,seed):
        # Isolate refit decisions here. The end-to-end study uses review_with_grid.
        return dict(plan=result,errors=[],gaps=[])
    result,events=refit(p,g,sizes,pos,row,dict(clearance=3.2,pitch=7.4,local=.12),17,evaluate=check)
    return row,result,events


@pytest.mark.parametrize("clear",[2.7,4.1])
def test_post_failure_reopens_singletons_and_traffic_without_a_gap(clear):
    old,result,events=trial(clear)
    assert events and not result["errors"]
    position=events[-1]["position"]
    assert {"unit/office","unit/exam","access"}<=set(position["affected"])
    assert all(len(axis)>=2 for axis in position["reference_grid"])
    boxes=result["plan"]["boxes"]
    x,y,u,v=boxes["access"]
    assert min(u-x,v-y)-.2 >= clear-1e-6
    assert (u-x-.2)*(v-y-.2)<(15-.2)*7.2
    assert boxes["office"]!=old["plan"]["boxes"]["office"] or boxes["exam"]!=old["plan"]["boxes"]["exam"]
    for a,b,length in [("office","exam",2.4),("access","office",1.7),("access","exam",1.7)]:
        _,_,lo,hi=common(boxes[a],boxes[b])
        assert hi-lo>=length-1e-6


def test_valid_floor_is_never_replaced_by_an_unverified_refit():
    old,result,events=trial(accepted=True)
    assert result==old and not events


def test_projection_uses_real_wall_sides_and_an_intrusion_is_not_a_new_width_rule():
    from layout_engine.traffic_refit import post_exposure
    r={"aisle":[0,0,12,3.2]}
    widths={"aisle":3.0}
    def exposure(*options):
        return post_exposure(r,widths,{(1,1):(None,options,0)})
    assert exposure((1,-2))=={}
    assert exposure((1,0),(6,0))=={"aisle":3.08}
    assert exposure((1,0),(6,3.2))=={"aisle":3.16}
    assert widths=={"aisle":3.0}
    r["aisle"][3]=3.4
    assert exposure((1,0),(6,3.4))=={}


def test_limits_and_approval_cannot_be_traded_for_less_traffic():
    from layout_engine.traffic_refit import improve
    source=dict(holes=0,cavities=1,unassigned=2,excess=0,traffic=71,fit=4)
    assert not improve(source,source|dict(traffic=60,excess=1))
    assert not improve(source,source|dict(traffic=60,cavities=2))
    assert not improve(source,source|dict(traffic=60,fit=20))
    # One existing through-wall void, measured at both the wall and its axis.
    assert improve(source,source|dict(unassigned=1,holes=1))
    assert not improve(source|dict(cavities=0),source|dict(unassigned=1,holes=1))


def test_refit_grid_uses_inferred_extents_and_admits_multiple_bays():
    from ortools.sat.python import cp_model as cp
    from layout_engine.traffic_refit import grid
    fixed={"public":[0,0,231,145]}
    m=cp.CpModel()
    costs=[]
    axes=grid(m,fixed,fixed,fixed,0,7.4,costs)
    m.minimize(sum(costs))
    solver=cp.CpSolver()
    assert solver.solve(m)==cp.OPTIMAL
    for j,vals in enumerate(axes):
        ticks=sorted({solver.value(x) for x in vals})
        assert len(ticks)>2 and [ticks[0],ticks[-1]]==fixed["public"][j::2]
        assert all(42<=v-u<=80 for u,v in zip(ticks,ticks[1:]))
