"""Independent success, failure and accounting checks on transient scene snapshots."""
from copy import deepcopy
from math import dist

import pytest
from shapely import box

pytest.importorskip("ortools")
from core.store import Store
from experiments.layout_scale_cases import publish_case
from experiments.layout02f import generate
from experiments.layout02f_metrics import ledger
from experiments.layout02f_site import site_case
from experiments.layout02f_use import adjust, clinical, evaluate
from tools.layout_contract import prepare_layout_input
from tools.layout_geometry.audit import audit_layout


def scene(tmp_path,scale=1):
    store = Store(tmp_path/"case.sqlite3")
    request,_ = publish_case(store,scale)
    return store,prepare_layout_input(store,request)


@pytest.mark.parametrize("scale,mode,size,doors",[(1,"court",23,27),(2,"street",63,74),(3,"cross",154,174)])
def test_generated_doors_stay_on_their_own_faces(tmp_path,scale,mode,size,doors):
    store,inp = scene(tmp_path,scale)
    original = deepcopy(inp)
    plan,rec = generate(inp,mode,2026)
    assert plan and len(plan["spaces"])==size and not rec["unplaced"]
    assert len(plan["openings"])==doors
    info = {v["id"]:dict(type=v["semantics"]["type"],name=v["name"])
            for v in inp["spatial_topology"]["instances"]}
    new, changes = adjust(plan,info)
    assert changes and plan["spaces"]==new["spaces"]
    audit = audit_layout(store,new)
    assert audit["status"]=="passed"
    assert all(q["status"]=="realized" for q in audit["circulation"])
    assert not evaluate(new,audit)["failures"]
    assert all(o["approach"]["points_m"][-1]==o["midpoint_m"] for o in audit["openings"]
               if o["to_id"] is None)
    assert inp==original
    if scale==3:
        doors = [o for o in new["openings"] if any("超声" in info[k]["name"]
                 for k in (o["from_id"],o["to_id"]) if k)]
        assert len(doors)==2 and all(abs(dist(*o["segment"])-1.4)<1e-8 for o in doors)


def test_only_exactly_reserved_void_is_a_court(tmp_path):
    store,inp = scene(tmp_path)
    raw,rec = generate(inp,"court",2026)
    assert generate(inp,"court",2026)==(raw,rec)
    audit = audit_layout(store,raw)
    reserved = rec["reserved"]
    assert len(reserved)==1
    correct = ledger(raw,audit,reserved)
    assert correct["areas"]["court"]>80
    assert abs(correct["residual"])<1e-6
    assert sum(correct["service_by_combination"].values())==pytest.approx(correct["areas"]["corridor"])
    reserved[0][0] += .01
    wrong = ledger(raw,audit,reserved)
    assert wrong["areas"]["court"]==0 and wrong["unmatched_courts"]==1
    assert wrong["areas"]["void"]==pytest.approx(correct["areas"]["court"])


def test_unfit_depth_is_not_diagnosed_as_topology_failure(tmp_path):
    store,inp = scene(tmp_path)
    tight = site_case(inp,.65,"y")
    plan,rec = generate(tight,"street",2026)
    assert not plan and rec["status"]=="no_siting"
    assert tight["spatial_topology"]==inp["spatial_topology"]
    medium = site_case(inp,.85,"y")
    plan,rec = generate(medium,"street",2026)
    info = {r["id"]:r for r in audit_layout(store,plan)["spaces"]}
    new,_ = adjust(plan,info)
    audit = audit_layout(store,new)
    assert audit["status"]=="passed" and evaluate(new,audit)["failures"]


def test_furniture_test_rejects_wrong_door_and_small_depth():
    wrong = [dict(id="leaf",segment=[[.1,0],[1.3,0]])]
    assert not clinical(box(0,0,4,4.5),wrong,"consultation",False)
    assert clinical(box(0,0,4,4.5),wrong,"consultation",True)
    assert not clinical(box(0,0,4,4.19),wrong,"consultation",True)
    pair = [dict(id="branch",segment=[[.2,0],[1.6,0]]),dict(id="prep",segment=[[0,.2],[0,1.6]])]
    assert clinical(box(0,0,7,4),pair,"treatment",False)
    pair[1]["segment"] = [[7,.2],[7,1.6]]
    assert not clinical(box(0,0,7,4),pair,"treatment",False)
