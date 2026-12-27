"""The published role decision must survive expansion and an actual cut review."""
import networkx as nx
import pytest

from core.tools import ToolError
from tools.commission_contract import compile_project, organize, study
from tools.commission_floor import compile_floor
from tools.group_brief import BRIEF, ORG


def clinic_project():
    land = dict(polygon=dict(exterior=[[0, 0], [40, 0], [40, 40], [0, 40]]))
    anchors = [dict(id="gate_"+k, point=pt, role=k, primary=k=="patient") for k, pt in
               [("patient", [20, 0]), ("staff", [20, 40]), ("logistics", [0, 20]), ("waste", [40, 20])]]
    schedule = [dict(group="GP" if key != "other" else "ENT", kind=kind, count=n, name=key, key=key)
                for key, kind, n in [("wait", "hall", 1), ("consult", "consultation", 2),
                                     ("office", "office", 1), ("rest", "staff_support", 1),
                                     ("other", "office", 1)]]
    for r in schedule:
        r.update(min_area=12, area=15, max_area=25, mindim=3)
    return dict(layout_site=dict(units="m", boundary=land, buildable_areas=[land], entrance_anchors=anchors),
                commission_contract=dict(version="commission/1", mode="detailed", source="room list",
                                         schedule=schedule))


def compile_case(mode="shared", level="must", *, details=False, **overrides):
    project = clinic_project()
    anchors = project["layout_site"]["entrance_anchors"]
    c = compile_project(project)
    p = project | dict(source_contract=c, rooms=c["rooms"])
    b = dict(problem=p, engine="independent", sources={},
             prediction=dict(candidates=[], model="none", input_sha256="synthetic"))
    choice = dict(office="office:01", waiting="wait:01", clinics=["consult:01", "consult:02"],
                  mode=mode, level=level, basis="GP service team") | overrides
    args = dict(decision="GP", brief_revision=1, groups={"GP":"patient", "ENT":"patient"},
                public_links=[], entrances={e["id"]:e["role"] for e in anchors},
                nodes=[dict(id=e["role"], role=e["role"]) for e in anchors], review=[], clinical_routes=[choice])
    intent = organize(args, lambda keys: {k:(1,b) for k in keys})["intent"]
    d = compile_floor(p, intent)
    return (p, d) if details else d["graph"]


def staff_graph(graph):
    return nx.Graph([(e["a"], e["b"]) for e in graph["relations"]
                     if e["level"] == "must" and e["type"] in {"door","open"} and "staff" in e["roles"]])


def waiting_study(routes, reverse=False):
    """Two separate waiting rooms in a single service, with stable schedule IDs."""
    p = clinic_project()
    schedule = p["commission_contract"]["schedule"]
    schedule.insert(1, schedule[0] | dict(key="annex", name="annex"))
    if reverse:
        schedule.reverse()
    c = compile_project(p)
    brief = dict(engine="independent", sources={}, problem=p | dict(rooms=c["rooms"], source_contract=c),
                 prediction=dict(candidates=[], model="none", input_sha256="synthetic"))
    data = {BRIEF: (1, brief)}

    def read(keys):
        return {k: data.get(k, (0, None)) for k in keys}

    gates = {k: e["role"] for k, e in c["entrances"].items()}
    args = dict(decision="GP", brief_revision=1, groups={"GP": "patient", "ENT": "patient"},
                public_links=[], entrances=gates, nodes=[dict(id=k, role=k) for k in gates.values()],
                review=[], clinical_routes=routes)
    data[ORG] = (1, organize(args, read))
    return study(dict(organization_revision=1, decision="Check assigned waiting"), read)


def assignment(wait, clinic, mode="shared", level="must"):
    return dict(office="office:01", waiting=wait, clinics=[clinic], mode=mode, level=level,
                basis="GP service team")


def patient_graph(g):
    return nx.Graph((e["a"], e["b"]) for e in g["relations"]
                    if e["level"] == "must" and e["type"] in {"open", "door", "interface"}
                    and "patient" in e["roles"])


@pytest.mark.parametrize("mode", ["shared", "independent"])
def test_two_waiting_scopes_reach_the_declared_clinics_regardless_of_schedule(monkeypatch, mode):
    monkeypatch.delenv("MEDIPLAN_LAYOUT_SOLVER", raising=False)
    for first, second in [("wait:01", "annex:01"), ("annex:01", "wait:01")]:
        routes = [assignment(first, "consult:01", mode), assignment(second, "consult:02", mode)]
        for reverse in [False, True]:
            result = waiting_study(routes, reverse)
            assert result["compiled"], result["report"]
            g = result["compiled"]["graph"]
            patient = patient_graph(g)
            staff = staff_graph(g)
            bypass = staff.subgraph(set(staff) - {first, second})
            for wait, other, clinic in [(first, second, "consult:01"), (second, first, "consult:02")]:
                path = nx.shortest_path(patient, "@gate_patient", clinic)
                assert wait in path and other not in path
                assert nx.has_path(bypass, "office:01", clinic)
                assert staff.degree[clinic] == (2 if mode == "independent" else 1)
                work_doors = [e for e in g["relations"] if e["type"] == "door"
                              and e["roles"] == ["staff"] and clinic in (e["a"], e["b"])]
                assert len(work_doors) == (1 if mode == "independent" else 0)
            assert "office:01" not in patient


def test_partial_scope_does_not_claim_other_clinics_or_promote_advice(monkeypatch):
    monkeypatch.delenv("MEDIPLAN_LAYOUT_SOLVER", raising=False)
    selected = assignment("annex:01", "consult:01")
    advice = assignment("wait:01", "consult:02", "independent", "prefer")
    for reverse in [False, True]:
        baseline = waiting_study([selected], reverse)["compiled"]
        proposed = waiting_study([selected, advice], reverse)["compiled"]
        g = proposed["graph"]
        assert set(proposed["problem"]["rooms"]) <= g["nodes"].keys()
        assert [e for e in g["relations"] if e["level"] == "must"] == baseline["graph"]["relations"]
        assert [e["b"] for e in g["relations"] if e["level"] == "prefer"] == ["consult:02"]
        patient = patient_graph(g)
        assert "annex:01" in nx.shortest_path(patient, "@gate_patient", "consult:01")
        patient.remove_nodes_from(["wait:01", "annex:01"])
        assert nx.has_path(patient, "@gate_patient", "consult:02")
        assert not nx.has_path(patient, "@gate_patient", "consult:01")


def test_two_disjoint_routes_may_share_one_wait_but_not_one_clinic(monkeypatch):
    monkeypatch.delenv("MEDIPLAN_LAYOUT_SOLVER", raising=False)
    first = assignment("annex:01", "consult:01")
    second = assignment("annex:01", "consult:02")
    result = waiting_study([first, second])
    d = result["compiled"]
    assert d, result["report"]
    patient = patient_graph(d["graph"])
    for clinic in ("consult:01", "consult:02"):
        assert "annex:01" in nx.shortest_path(patient, "@gate_patient", clinic)
    assert d["graph"]["nodes"]["wait:01"]["kind"] == "waiting"
    with pytest.raises(ToolError, match="唯一服务范围"):
        waiting_study([first, assignment("wait:01", "consult:01")])


def test_shared_route_uses_one_controlled_connection_not_dual_doors():
    g = compile_case()
    net = staff_graph(g)
    net.remove_node("wait:01")
    assert nx.has_path(net, "office:01", "consult:01")
    assert nx.has_path(net, "office:01", "consult:02")
    assert net.degree["consult:01"] == net.degree["consult:02"] == 1
    assert [e["roles"] for e in g["relations"] if e["type"] == "door" and
            {e["a"], e["b"]} == {"local0_staff", "local0_public_0"}] == [["staff"]]


def test_independent_scope_is_explicit_and_advice_does_not_open_a_door():
    g = compile_case("independent", clinics=["consult:01"])
    net = staff_graph(g)
    net.remove_nodes_from(["wait:01", "local0_public_0"])
    assert nx.has_path(net, "office:01", "consult:01")
    assert "consult:02" not in net or not nx.has_path(net, "office:01", "consult:02")
    suggested = compile_case("independent", "prefer")
    net = staff_graph(suggested)
    net.remove_node("wait:01")
    assert not nx.has_path(net, "office:01", "consult:01")
    assert len([e for e in suggested["relations"] if e["level"] == "prefer"
                and e["type"] == "reachable" and e["roles"] == ["staff"]]) == 2


def test_cross_service_and_non_clinical_targets_are_rejected():
    with pytest.raises(ToolError):
        compile_case(office="other:01")
    with pytest.raises(ToolError):
        compile_case(clinics=["rest:01"])


def test_geometry_review_requires_actual_controlled_cut():
    from layout_engine.traffic_review import review

    # A square group and a single exterior staff portal. Four internal sides meet.
    boxes = dict(w=[0,0,4,4], h=[4,0,8,4], c=[4,4,8,8], o=[8,0,12,4])
    nodes = {k: dict(name=k, kind={"w":"waiting","h":"traffic"}.get(k,"room"),
                     transit=k in ("w","h"), group="team") for k in boxes}
    sizes = {k:dict(short=3, area=12, cap=18) for k in boxes}
    site = dict(size=[12,8], building=True, columns=[], holes={})
    rows = [("w","h",0,[4,2]), ("h","c",1,[6,4]), ("o","h",0,[8,2]), ("o","@staff",0,[12,2]),
            ("w","@main",0,[0,2])]
    edges, doors = [], []
    for i,(a,b,axis,point) in enumerate(rows):
        kind = "interface" if i >= 3 else "door"
        desc = dict(id=str(i), a=a, b=b, roles=["patient","staff"] if i < 2 or i == 4 else ["staff"])
        edges.append(dict(**desc, type=kind, level="must", source="topology", basis="service"))
        doors.append(dict(**desc, kind=kind, axis=axis, point=point, width=1.1))
    edges.append(dict(id="route", type="reachable", a="o", b="c", roles=["staff"], level="must",
                      source="topology", basis="clinic", clinical_route=dict(waiting="w", mode="shared")))
    g = dict(nodes=nodes, relations=edges, version="traffic/1")
    plan = dict(boxes=boxes, doors=doors)
    assert "route" in review(g,sizes,site,plan)["verified"]
    duplicated = review(g, sizes, site, dict(boxes=boxes, doors=doors+[doors[2]]))
    assert "route" not in duplicated["verified"]
    for invalid in (dict(point=[8,0]), dict(roles=["staff","waste"]), dict(kind="window")):
        bad = doors[:2] + [doors[2] | invalid, *doors[3:]]
        result = review(g,sizes,site,dict(boxes=boxes, doors=bad))
        assert "route" not in result["verified"]
        assert any("route reachable" in error for error in result["errors"])


def test_joint_receiver_uses_declared_office_over_unrelated_support():
    from layout_engine.receiver_projection import service_pair

    g = compile_case()
    # Simulate a task with only generic working-room classification.
    rooms = {k: dict(service="GP", kind="clinical") for k in g["nodes"] if ":" in k}
    rooms = {"rest:01":rooms["rest:01"]} | rooms
    assert service_pair(dict(rooms=rooms),g) == ["wait:01","office:01"]


def test_suggestions_do_not_block_work_but_approved_waste_cannot_join_shared_hub():
    from layout_engine.clinical_routes import clinical_witness

    g = compile_case()
    rule = next(e for e in g["relations"] if "clinical_route" in e)
    forbidden = dict(a="local0_staff", b="waste", type="door", level="prefer",
                     roles=["staff","waste"], id="waste-test", basis="test", source="test")
    g["relations"].append(forbidden)
    assert clinical_witness(g, rule)
    forbidden.update(a="local0_public_0", level="must")
    assert not clinical_witness(g, rule)
    ids = {e["id"] for e in g["relations"] if e["id"] != "waste-test"}
    assert clinical_witness(g, rule, ids)
    assert not clinical_witness(g, rule, ids | {"waste-test"})
    assert not clinical_witness(g, rule, ids - {"gate/gate_patient"})


def test_generic_register_uses_the_approved_branch_in_the_joint_hint():
    from layout_engine.receiver_projection import joint_hint

    p, compiled = compile_case(details=True)
    graph = compiled["graph"]
    # Give the CP independently movable rectangles. The other department
    # also has two interfaces but does not serve the specified GP clinics.
    for k, node in graph["nodes"].items():
        if node["group"] != "public":
            node["group"] = "back"
    graph["relations"].append(dict(a="other:01", b="patient", type="door", roles=["staff"],
                                   id="other/control", level="must"))
    p = p | dict(rooms={k:r | dict(kind="clinical") for k,r in p["rooms"].items()})
    chosen = joint_hint(p, graph, compiled["sizes"], {}, 7.8, seed=17, budget=.1)
    assert chosen["service_pair"] == ["wait:01","office:01"]
    assert {"wait:01","office:01","consult:01","local0_public_0","local0_staff"} <= set(chosen["nodes"])
    assert "other:01" not in chosen["nodes"]
