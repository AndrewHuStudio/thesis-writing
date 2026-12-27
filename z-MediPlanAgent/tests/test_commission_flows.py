"""Detailed commission flows. No geometry or predicted permission is a source of authority."""
from copy import deepcopy
from itertools import combinations
import json

import pytest
from core.tools import ToolError
from tools.commission_contract import compile_project, program, organize, study
from tools.group_brief import PROJECT, BRIEF, ORG
from layout_engine.clinical_routes import clinical_witness


def example():
    land = dict(polygon=dict(exterior=[[0,0],[40,0],[40,40],[0,40]]))
    site = dict(units="m", boundary=land, buildable_areas=[land],
                entrance_anchors=[dict(id="south", role="patient", point=[18,0], primary=True)])
    rows = [dict(group="GP", key=k, count=1, name=k, kind=t, area=15, min_area=12, max_area=21, mindim=3)
            for k,t in [("wait","hall"),("room","consultation"),("office","office")]]
    flow = dict(origin="@south", destination="office:01", role="staff", controlled=False, basis="approved")
    policy = dict(basis="commission", shared_staff_gates=["south"], requirements=[flow],
                  limits=dict(primary=dict(clear=3.5, minimum=31), patient=dict(clear=2.7, minimum=0)))
    p = dict(layout_site=site, commission_contract=dict(version="commission/1", mode="detailed",
             source="synthetic", schedule=rows, circulation=policy))
    route = dict(office="office:01", clinics=["room:01"], waiting="wait:01", level="must",
                 mode="shared", basis="approved outpatient sharing")
    a = dict(brief_revision=1, decision="shared approach", groups={"GP":"hall"}, review=[],
             nodes=[dict(id=k, role="patient") for k in ("hall","branch")], public_links=[["hall","branch"]],
             entrances={"south":"hall"}, clinical_routes=[route], passages=[
                 passage("hall","wait:01","open"), passage("wait:01","branch","patient"),
                 passage("branch","room:01","patient"), passage("branch","office:01","work")])
    return p, a


def passage(u,v,mode):
    return dict(a=u,b=v,mode=mode,basis="chosen access")


def publish(p, a, extra=()):
    db={PROJECT:(1,p)}
    def read(keys):
        return {k:db.get(k,(0,None)) for k in keys}
    c=compile_project(p)
    b=program(dict(project_revision=1, contract_sha256=c["source_contract_sha256"], decision="checked",
                   flow_requirements=list(extra)), read)
    db[BRIEF]=(1,b)
    db[ORG]=(1,organize(a,read))
    return study(dict(organization_revision=1, decision="verify", pitch=7.4), read)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("MEDIPLAN_ACCESS_MODEL","none")
    monkeypatch.delenv("MEDIPLAN_LAYOUT_SOLVER",raising=False)


@pytest.fixture
def handoff(tmp_path, monkeypatch):
    from agents.commission_design import runtime
    from core.store import Store
    from mediplan import load_prompt

    monkeypatch.setattr("core.runtime.get_stream_writer", lambda: lambda event: None)

    def submit(p, a, *, stale=False):
        store = Store(tmp_path / "commission.sqlite3")
        store.seed({PROJECT: p})
        brief = program(dict(project_revision=1, decision="verified schedule",
                             contract_sha256=compile_project(p)["source_contract_sha256"]), store.read)
        store.seed({BRIEF: brief})
        r = runtime(None, store, load_prompt)
        tools = r.registry(r.agents["topology"], False)
        state = dict(agent="topology", task_id="current", turn_id="test", steps=0,
                     completion_type="topology", completion_scope=dict(operation="organize", brief_revision=1),
                     evidence=[])

        def execute(name, args):
            state["steps"] += 1
            call = dict(id=name, type="function", function=dict(name=name, arguments=json.dumps(args)))
            state["messages"] = [dict(role="assistant", tool_calls=[call])]
            result = r.execute(state, r.scoped_tools(state, tools))
            state["evidence"] = result["evidence"]
            return json.loads(result["messages"][0]["content"])

        assert execute("consult_access", dict(brief_revision=1))["ok"]
        if stale:
            state["evidence"][0]["receipt"]["data"]["brief_revision"] = 2
        receipt = execute("organize_ground_floor", a | dict(expected_revision=0))
        assert store.read([ORG])[ORG][0] == int(receipt["ok"])
        return receipt, store

    return submit


@pytest.mark.parametrize("complete", [True, False])
def test_required_contacts_before_commit(handoff, complete):
    p, a = example()
    source = p["commission_contract"]
    source["schedule"][-1]["count"] = 5
    ids = [f"office:{i:02}" for i in range(1, 6)]
    a["passages"].extend(passage("branch", k, "work") for k in ids[1:])
    pairs = combinations(ids, 2) if complete else zip(ids, ids[1:] + ids[:1])
    source["required"] = [list(pair) for pair in pairs]
    receipt, store = handoff(p, a)
    if complete:
        assert not receipt["ok"], receipt
        assert receipt["error"]["code"] == "nonplanar_contacts"
        assert set(receipt["error"]["affected_entities"]) & set(ids)
        assert store.read([ORG])[ORG] == (0, None)
    else:
        assert receipt["ok"], receipt
        assert len(store.read([ORG])[ORG][1]["intent"]["required"]) == 5
        compiled = study(dict(organization_revision=1, decision="check", pitch=7.4), store.read)["compiled"]
        walls = [e for e in compiled["graph"]["relations"] if e["type"] == "wall"]
        assert len(walls) == 5 and all(e["width"] == 1.2 for e in walls)


@pytest.mark.parametrize("case", ["ordinary", "both", "reverse", "duplicate", "two_windows", "window_only"])
def test_service_frontage_permissions(handoff, case):
    p, a = example()
    if case == "ordinary":
        a["passages"].append(passage("hall", "room:01", "window"))
    else:
        p["commission_contract"]["schedule"].append(
            dict(key="desk", group="GP", name="service", kind="pharmacy_counter", count=1,
                 area=15, min_area=12, max_area=21, mindim=3))
        window = passage("hall", "desk:01", "window")
        work = passage("desk:01", "hall", "work")
        a["passages"].extend(dict(both=[window, work], reverse=[work, window],
                                  duplicate=[work, passage("hall", "desk:01", "work"), window],
                                  two_windows=[window, work, window], window_only=[window])[case])
    receipt, store = handoff(p, a)
    if case in {"both", "reverse"}:
        assert receipt["ok"], receipt
        compiled = study(dict(organization_revision=1, decision="check", pitch=7.4), store.read)["compiled"]
        cuts = [e for e in compiled["graph"]["relations"] if "desk:01" in (e["a"], e["b"])]
        assert len({e["id"] for e in cuts}) == 2
        assert {(e["type"], tuple(e["roles"])) for e in cuts} == {("window", ("patient",)), ("door", ("staff",))}
    else:
        assert not receipt["ok"], receipt
        assert receipt["error"]["code"] == "circulation"
        assert ("room:01" if case == "ordinary" else "desk:01") in receipt["error"]["affected_entities"]


def test_stale_disabled_receipt_does_not_authorize_empty_review(handoff):
    receipt, _ = handoff(*example(), stale=True)
    assert not receipt["ok"], receipt
    assert "consult_access" in receipt["error"]["message"]


def test_shared_arrival_and_controlled_door_with_no_automatic_corridor():
    p,a=example()
    r=publish(p,a)
    d=r["compiled"]
    assert set(d["graph"]["nodes"])=={"hall","branch","room:01","wait:01","office:01"}
    assert d["concept"]["pitch"]==7.4
    assert d["sizes"]["hall"]["area"]==31 and d["sizes"]["branch"]["short"]==2.7
    assert d["sizes"]["branch"]["cap"]>150
    assert d["problem"]["source_contract"]["destination_obligations"]["office:01"]["anchor_ids"]["staff"]==["south"]
    e=next(e for e in d["graph"]["relations"] if "clinical_route" in e)
    witness=clinical_witness(d["graph"],e)
    assert witness["arrival"]==["@south","hall","branch","office:01"]
    assert witness["staff"]==["office:01","branch","room:01"]
    assert not clinical_witness(d["graph"],e,{x["id"] for x in d["graph"]["relations"] if x["b"]!="office:01"})
    assert "role_id_geometry_compiler" in r["trials"][0]["errors"]


@pytest.mark.parametrize("change",["missing","isolation","public","waiting","gate","bypass","extra","supply"])
def test_unapproved_sharing_and_unsupported_transit_fail_closed(change):
    p,a=example()
    policy=p["commission_contract"]["circulation"]
    extra=[]
    if change=="missing":
        policy["shared_staff_gates"]=[]
    if change=="isolation":
        policy["requirements"][0]["controlled"]=True
    if change=="public":
        a["passages"][-1]["mode"]="patient"
    if change=="waiting":
        a["public_links"]=[]
    if change=="gate":
        a["entrances"].clear()
    if change=="bypass":
        del a["passages"]
    if change=="extra":
        extra=[policy["requirements"][0] | dict(controlled=True)]
    if change=="supply":
        p["commission_contract"]["schedule"].append(dict(key="med",group="GP",kind="storage",name="stock",count=1))
        a["passages"].append(passage("branch","med:01","supply"))
    with pytest.raises(ToolError):
        publish(p,a,extra)


def test_transport_direct_servicing_and_no_clean_dirty_crossing():
    p,a=example()
    a["nodes"].append(dict(id="control",role="staff"))
    a["passages"].append(passage("hall","control","work"))
    p["commission_contract"]["circulation"]["limits"]["staff"]=dict(clear=2.5,minimum=0)
    for k,t,role,point,mode in [("dirty","waste_handling","waste",[40,20],"disposal"),
                                ("stock","storage","logistics",[0,20],"supply")]:
        p["commission_contract"]["schedule"].append(dict(key=k,group="GP",kind=t,name=k,count=1))
        p["layout_site"]["entrance_anchors"].append(dict(id=k,role=role,point=point))
        a["entrances"][k]=k+":01"
        a["passages"].append(passage("control",k+":01","work"))
    d=publish(p,a)["compiled"]
    assert d and len(d["graph"]["nodes"])==8
    assert {e["a"] for e in d["graph"]["relations"] if e["type"]=="interface"}=={"hall","stock:01","dirty:01"}
    bad=deepcopy(a)
    bad["passages"].append(passage("stock:01","dirty:01","disposal"))
    with pytest.raises(ToolError):
        publish(p,bad)


def test_analyst_additions_are_verified_against_real_opening_ids():
    from layout_engine.role_access_audit import flow_errors
    p,a=example()
    extra=[dict(origin="office:01", destination="room:01", controlled=False,
                role="staff", basis="work after waiting")]
    d=publish(p,a,extra)["compiled"]
    c=d["problem"]["source_contract"]
    assert [r["source"] for r in c["flow_requirements"]]==["commission","analyst"]
    g=d["graph"]
    assert not flow_errors(c,g,{e["id"] for e in g["relations"]})
    errors=flow_errors(c,g,{e["id"] for e in g["relations"] if e["b"]!="room:01"})
    assert len(errors)==1 and "office:01 room:01" in errors[0]
    extra[0]["controlled"]=True
    with pytest.raises(ToolError,match="isolation"):
        publish(p,a,extra)


def test_unknown_capacity_blocks_and_clear_width_includes_post_projection():
    from layout_engine.floor_check import passage_errors, clear_widths
    p,a=example()
    d=publish(p,a)["compiled"]
    plan=dict(boxes=dict(branch=[0,0,2.9,6]),columns=[[0,3]])
    assert clear_widths(plan,d["graph"])["branch"]==pytest.approx(2.62)
    assert passage_errors(plan,d["graph"],d["sizes"])
    del p["commission_contract"]["circulation"]["limits"]["primary"]
    r=publish(p,a)
    assert not r["compiled"] and r["report"][0]["blockers"][1]["affected_entities"]==["hall"]


def test_public_toilet_requires_actual_patient_opening_and_cannot_relabel_controlled_rooms():
    p,a=example()
    row=dict(group="GP", key="wc", name="wc", kind="toilet", count=1, patient_access=True)
    p["commission_contract"]["schedule"].append(row)
    a["passages"].append(passage("hall","wc:01","work"))
    with pytest.raises(ToolError,match="patient cannot reach wc"):
        publish(p,a)
    a["passages"][-1]["mode"]="patient"
    assert publish(p,a)["compiled"]
    row["kind"]="waste_handling"
    with pytest.raises(ToolError):
        publish(p,a)


def test_unauthorized_colocation_and_unimplemented_time_sharing_are_blocked():
    p,a=example()
    p["commission_contract"]["circulation"]["time_sharing"]=["staff","waste"]
    with pytest.raises(ToolError,match="Unsupported"):
        publish(p,a)
    p,a=example()
    a["passages"][-1]["mode"]="disposal"
    with pytest.raises(ToolError,match="Incompatible"):
        publish(p,a)


def test_layout_can_increase_but_not_erase_confirmed_minima():
    from tools.commission_flows import physical_graph
    p,a=example()
    result=publish(p,a)
    c=result["compiled"]["problem"]["source_contract"]
    layout=dict(traffic_sizes=[dict(node="branch",clear=3.35,minimum=19,basis="bed transfer"),
                               dict(node="hall",clear=1.0,minimum=0,basis="proposal")])
    lobby,hubs,*_=physical_graph(c,result["intent"],layout)
    assert lobby==31
    assert {h["id"]:h["short"] for h in hubs}=={"hall":3.5,"branch":3.35}


def test_single_span_is_a_layout_choice_and_never_an_implicit_default():
    from tools.commission_floor import compile_floor
    p,a=example()
    r=publish(p,a)
    d=r["compiled"]
    assert d["concept"]["clear_span"]==[] and d["problem"]["traffic_design"]["single_span"]==[]
    chosen=compile_floor(d["problem"],r["intent"],layout=dict(pitch=7.2,single_span=["hall"]))
    assert chosen["concept"]["clear_span"]==["hall"] and chosen["concept"]["pitch"]==7.2
    with pytest.raises(ToolError):
        compile_floor(d["problem"],r["intent"],layout=dict(single_span=["office:01"]))


def test_patient_can_pass_their_waiting_room_without_giving_staff_the_same_bypass():
    from layout_engine.role_access_audit import flow_errors
    p,a=example()
    d=publish(p,a)["compiled"]
    c=d["problem"]["source_contract"]
    g=d["graph"]
    verified={e["id"] for e in g["relations"] if {e["a"],e["b"]}!={"hall","branch"}}
    c["flow_requirements"]=[dict(role="patient",origin="@south",destination="room:01",controlled=False)]
    assert not flow_errors(c,g,verified)
    c["flow_requirements"][0]["role"]="staff"
    assert flow_errors(c,g,verified)


def test_initial_commission_coordinates_include_programme_walls_and_moving_grid(monkeypatch):
    from layout_engine.openings import common
    monkeypatch.setenv("MEDIPLAN_LAYOUT_SOLVER","occupied-cells/1")
    p,a=example()
    result=publish(p,a)
    trial=result["geometry_trial"]
    graph=result["compiled"]["graph"]
    event=trial["search"]["events"][0]
    position=event["initial"]
    assert position["budget"]==trial["control"]["macro"]
    assert event["position"]["reference_grid"]
    assert set(position["boxes"])==set(graph["nodes"])
    assert not position["chosen"]
    assert set(position["gates"])=={e["id"] for e in graph["relations"] if e["type"]=="interface"}
    for e in graph["relations"]:
        if e["type"] in ("door","open"):
            _,_,lo,hi=common(*(position["boxes"][e[k]] for k in ("a","b")))
            assert hi-lo>=e.get("width",1.8 if e["type"]=="open" else 1.1)-1e-6
    for j in (0,1):
        ticks=position["reference_grid"][j]
        assert ticks[0]==min(b[j] for b in position["boxes"].values())
        assert ticks[-1]==max(b[j+2] for b in position["boxes"].values())
        assert all(4.2-1e-6<=v-u<=8+1e-6 for u,v in zip(ticks,ticks[1:]))
    assert trial["search"]["skeleton_seed"] is None
    assert "role_id_geometry_compiler" in result["trials"][0]["errors"]


def test_initial_contact_conflict_preserves_the_diagnostic_and_blocks_a_plan():
    from layout_engine.layer_search import solve
    p,a=example()
    d=publish(p,a)["compiled"]
    edge=next(e for e in d["graph"]["relations"] if e["type"]=="door")
    edge["width"]=50  # wider than the entire site
    ctl=dict(solver_mode="occupied-cells/1",commission_id_contract=True,skeleton_seed=True,
             skeleton_share=1,macro=.25,diagnose_contacts=True,seed=17,rounds=1,**{"global":.25})
    trial=solve(d["problem"],d,ctl)
    event=trial["search"]["events"][0]
    assert event["initial"]["status"]=="INFEASIBLE"
    assert edge["id"] in {e["id"] for e in event["position"]["assumption_diagnostic"]["core"]}
    assert trial["errors"] and "plan" not in trial and "boxes" not in event["position"]


def test_joint_start_does_not_split_other_contracts_or_legacy_units():
    from layout_engine.commission_start import eligible
    p,a=example()
    d=publish(p,a)["compiled"]
    problem,g=d["problem"],d["graph"]
    ctl=dict(solver_mode="occupied-cells/1",commission_id_contract=True,skeleton_seed=True,skeleton_share=1)
    assert eligible(problem,g,ctl)
    assert not eligible(problem,g,ctl | dict(solver_mode="partitioned-cells/1"))
    assert not eligible(problem,g | dict(explicit_passages=False),ctl)
    g["nodes"]["room:01"]["group"]=g["nodes"]["office:01"]["group"]
    assert not eligible(problem,g,ctl)


def test_reducing_redundant_pair_clauses_keeps_global_collision_checks(monkeypatch):
    from ortools.sat.python import cp_model as cp
    from layout_engine.coordination_graph import coordinate

    solver=cp.CpSolver
    def limited():
        instance=solver()
        instance.parameters.max_pairs_pairwise_reasoning_in_no_overlap_2d=0
        return instance

    monkeypatch.setattr(cp,"CpSolver",limited)
    p,_=example()
    p.update(gross=[10,300])
    graph=dict(nodes={k:dict(group="back") for k in ("x","y","other")},relations=[
        dict(id="wall",type="wall",a="x",b="y",width=2.4,level="must",roles=[])])
    sizes={k:dict(area=8,short=2.5,cap=30) for k in graph["nodes"]}
    def check(box):
        return coordinate(p,graph,sizes,{},exact=True,initial_pitch=7.4,
                          retain=dict(x=[10,10,60,60],y=[60,10,110,60],other=box))
    ok=check([10,60,60,110])
    assert ok["propagation"]["shared_receivers_only"] and set(ok["boxes"])==set(graph["nodes"])
    conflict=check([10,59,60,109])
    assert conflict["status"]=="INFEASIBLE" and "boxes" not in conflict
