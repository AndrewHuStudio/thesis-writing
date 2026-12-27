"""Acceptance of the 12/23 clinical design pipeline."""

from experiments.campus.run import frozen
from tools.weave import design_tools


def test_new_controls_exclude_journey_optimization():
    analyst, _, layout, _ = design_tools(frozen("S"))
    assert "flow" not in analyst.parameters["properties"]["priority"]["enum"]
    controls = layout.parameters["properties"]["controls"]["items"]["properties"]
    assert "flow" not in controls["balance"]["enum"]


def test_no_trip_table_required_for_new_design_and_selection():
    from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
    from tools.clinical import conditions
    from tools.weave import arrange
    from tools.weave import draft
    from tools.group_design import select
    from test_weave import concept
    from layout_engine.validation import measure

    p = frozen("S")
    del p["trips"]
    b = dict(
        engine="independent",
        sources={PROJECT: 1},
        problem=p,
        clinical=conditions(p, [], "capacity") | {"version": 5},
    )
    data = {PROJECT: (1, p), BRIEF: (1, b), STUDY: (0, None), FLOOR: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    a = concept(p, [0, 0]) | dict(
        brief_revision=1,
        decision="test",
        restore=0,
        links=[],
        windows=[],
        align="both",
        centre_waiting=True,
        to={"staff": "U", "logistics": "W", "waste": "W"},
    )
    data[ORG] = (1, arrange(a, read))
    c = dict(depth=4.8, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1)
    study = draft(dict(controls=[c], organization_revision=1, decision="trial"), read)
    data[STUDY] = (1, study)
    row = study["report"][0]
    assert not row["errors"]
    assert {"routes", "mean", "staff_walk_m", "centre_distance_m", "reachable"}.isdisjoint(row)
    floor = select(dict(study_revision=1, candidate=1, expected_revision=0, decision="ok"), read)
    assert measure(p, floor["intent"], floor["plan"])["transfer"]["status"] == "not_applicable"
    door = next(d for d in floor["plan"]["doors"] if d["a"] == "B02")
    door["roles"] = ["patient"]
    assert any("unauthorized" in e for e in measure(p, floor["intent"], floor["plan"])["errors"])


def test_critical_transfer_checks_both_directions_and_rejects_lost_staff_access():
    from layout_engine.transfer import inspect_access

    p = frozen("L")
    rooms = ["N01", "N03", "P01", "R02"]
    p["rooms"] = {k: p["rooms"][k] for k in rooms}
    plan = dict(
        entries={"emergency": {}},
        kinds={"$hall": "hall"},
        columns=[],
        boxes={"$hall": [0, 0, 16, 3]},
        doors=[dict(a="$hall", b="@emergency", anchor="emergency", kind="entry", width=2, point=[0, 1])],
    )
    for i, k in enumerate(rooms):
        plan["kinds"][k] = "room"
        plan["boxes"][k] = [4 * i, 3, 4 * i + 4, 7]
        plan["doors"].append(
            dict(a=k, b="$hall", kind="staff", roles=["staff"], point=[4 * i + 2, 3], width=1.4)
        )
    errors = []
    report = inspect_access(p, plan, errors)["transfer"]
    assert not errors and report["status"] == "connected"
    assert [x["id"] for x in report["segments"]] == ["@-N01", "N01-N03", "N03-P01", "P01-N03", "N03-R02"]
    assert "turning" in report["unverified"]
    plan["doors"][3]["roles"] = ["patient"]
    assert inspect_access(p, plan, errors)["transfer"]["status"] == "blocked"
    assert any("P01" in e for e in errors)


def test_analyst_requirements_preserve_source_and_reject_unknown_rooms():
    from core.tools import ToolError
    from tools.clinical_program import requirements
    import pytest

    p = frozen("M")
    e = dict(
        a="B01",
        b="B02",
        mode="serves",
        level="must",
        source="brief",
        reason="shared waiting",
        users=["patient"],
    )
    assert requirements(p, [e])[0]["reason"] == "shared waiting"
    with pytest.raises(ToolError):
        requirements(p, [e | {"b": "B99"}])
    with pytest.raises(ToolError):
        requirements(p, [e | {"b": "G02"}])
    with pytest.raises(ToolError):
        requirements(p, [e | {"source": "inference"}])


def test_model_free_arm_and_invalid_model(monkeypatch):
    from tools.clinical_program import predict
    from core.tools import ToolError
    import pytest

    monkeypatch.setenv("MEDIPLAN_ACCESS_MODEL", "none")
    receipt = predict({})
    assert receipt["model"] == "none" and receipt["status"] == "disabled" and receipt["candidates"] == []
    assert receipt["input_sha256"] and receipt["budget"] == 0
    monkeypatch.setenv("MEDIPLAN_ACCESS_MODEL", "typo")
    with pytest.raises(ToolError):
        predict({})


def test_three_independent_departments_retain_doors_and_frontages():
    from experiments.campus.departments import samples

    plans = {(s, n): f for s, n, f in samples()}
    assert len(plans) == 6
    for (service, network), plan in plans.items():
        doors = {frozenset((d["a"], d["b"])) for d in plan["doors"] if d["kind"] == "direct"}
        required = {
            "B": [["B07", "B08"]],
            "G": [["G02", "G03"], ["G04", "G05"]],
            "J": [["J02", "J03"], ["J03", "J04"]],
        }
        assert all(frozenset(pair) in doors for pair in required[service])
        assert plan["access"][service + "01"] == plan["entry"]
        if service == "J":
            assert any(d["kind"] == "window" and d["b"] == plan["entry"] for d in plan["doors"])
        if network == "fork":
            assert len(plan["links"]) == 2
            assert all(plan["entry"] in edge for edge in plan["links"])


def test_public_network_loss_blocks_delivery_even_if_all_rooms_exist():
    from experiments.campus.departments import offline
    from layout_engine.validation import measure

    case = offline("S")
    plan = case["plan"]
    assert len(plan["access"]) == 28
    assert case["check"]["relations"]["units"] == 4
    from layout_engine.cluster_review import structure

    assert structure(plan)["through_corridors"] == 0
    assert structure(plan)["units"] == 4
    plan["doors"] = [d for d in plan["doors"] if not (d["a"] == "$hall" and d["kind"] == "open")]
    errors = measure(frozen("S"), case["intent"], plan)["errors"]
    assert "public network depends on a clinical unit" in errors


def test_analyst_cannot_authorize_patient_entry_at_service_window():
    from tools.clinical_program import basis
    from tools.group_brief import PROJECT
    from layout_engine.validation import fingerprint
    from core.tools import ToolError
    import pytest

    p = frozen("M")
    a = dict(
        project_revision=1,
        digest=fingerprint(p),
        decision="test",
        types=[],
        priority="capacity",
        requirements=[
            dict(
                a="J01",
                b="J02",
                mode="patient",
                users=["patient"],
                source="brief",
                level="must",
                reason="dispensing",
            )
        ],
    )
    with pytest.raises(ToolError, match="serves"):
        basis(a, lambda keys: {PROJECT: (1, p)})


def test_work_door_satisfies_requested_roles_without_order_sensitivity():
    from layout_engine.cluster_review import review

    p = dict(rooms={"a": {}, "b": {}})
    req = dict(a="a", b="b", mode="supply", users=["staff"], level="must")
    o = dict(units=[], review=[], care={"requirements": [req]})
    d = dict(a="a", b="b", kind="direct", roles=["logistics", "staff"])
    plan = dict(groups={"street": "public"}, kinds={}, doors=[d, dict(a="street", b="a", kind="public")])
    errors = []
    review(p, o, plan, errors)
    assert not errors
    d["roles"] = ["staff"]
    review(p, o, plan, errors)
    assert errors == ["unrealized supply a b"]


def test_traffic_front_supports_multiple_direct_doors():
    from tools.traffic_intent import decode_graph
    p=frozen("M")
    rooms={k:p["rooms"][k] for k in ("H01","H02","H03")}
    a=dict(groups=[dict(id="unit",rooms="H01 H02 H03",waiting="H01",distribution="H01")],
           hubs=[],entrances=[dict(node="H01",gate="main")],
           links=[dict(a="H01",targets="H02 H03",basis="test",mode=k,id=k) for k in ["patient","serves"]])
    g,_=decode_graph(a,dict(rooms=rooms),True)
    assert {e["b"] for e in g["relations"] if e["type"]=="door"}=={"H02","H03"}


def test_adopted_street_door_is_built_and_rechecked():
    from tools.clinical import interfaces
    from tools.clinical import conditions
    from tools.group_brief import BRIEF, PROJECT
    from tools.campus import gate_services
    from layout_engine.cluster import compose, alternatives
    from layout_engine.validation import measure

    p = frozen("S")
    b = dict(
        engine="independent",
        sources={PROJECT: 1},
        problem=p,
        clinical=conditions(p, [], "capacity") | dict(version=5, requirements=[]),
        prediction=dict(candidates=[dict(from_id="SPINE", to_id="B01")]),
    )
    units = [
        dict(services=g, front=["B01"] if "B" in g else [], distribution="flexible")
        for g in [["A", "E"], ["K", "J"], ["B", "G"], ["U", "W", "Y"]]
    ]
    a = dict(
        brief_revision=1,
        restore=0,
        units=units,
        links=[],
        windows=[],
        decision="test",
        to={k: v[0] for k, v in gate_services(p).items() if k != "main"},
        review=[dict(a="B01", b="SPINE", action="adopt", reason="test")],
    )
    # Retain the historical physical-door regression independently of released tools.
    from layout_engine.site import anchors
    intent=interfaces(p,b["clinical"],[],[])
    intent["care"]["street_doors"]=["B01"]
    o=dict(units=units,to=a["to"],groups=[],review=a["review"],**intent,**{k:k for k in anchors(p)})
    c = dict(streets=1, pitch=7.8, branch=2.6, street=3.2, gap=4)
    plan = compose(p, o, c, alternatives(p, o, c))
    audit = measure(p, o, plan)
    assert not audit["errors"]
    assert audit["relations"]["adopted"] == [["B01", "SPINE"]]
    plan["doors"] = [d for d in plan["doors"] if not (d["a"] == "B01" and d["b"].startswith("$street"))]
    audit = measure(p, o, plan)
    assert audit["errors"] and not audit["relations"]["adopted"]


def test_work_door_does_not_grant_disposal_permission():
    from core.tools import ToolError
    from tools.clinical_program import requirements
    from layout_engine.cluster_review import review
    import pytest

    p = frozen("M")
    e = dict(a="W05", b="W06", users=["waste"], level="must", mode="work", source="brief", reason="test")
    with pytest.raises(ToolError, match="disposal"):
        requirements(p, [e])
    assert requirements(p, [e | dict(mode="disposal")])
    o = dict(units=[], review=[], care={"requirements": [e]})
    d = dict(a="W05", b="W06", kind="direct", roles=["staff"])
    plan = dict(groups={"street": "public"}, kinds={}, doors=[d, dict(a="street", b="W05", kind="staff")])
    errors = []
    review(p, o, plan, errors)
    assert "unrealized work W05 W06" in errors
    e["level"] = "prefer"
    errors.clear()
    assert review(p, o, plan, errors)["relaxed"] == [e]


def test_turn_preserves_medical_links_and_real_foyer_frontage():
    from layout_engine.cluster import turn_form

    s = dict(
        width=200,
        height=150,
        entry="$junction:B",
        boxes={"$junction:B": (0, 20, 26, 140), "B01": (26, 0, 80, 60), "$clinic:B-0": (26, 60, 200, 86)},
        access={"B01": "$junction:B"},
        links=[["$junction:B", "$clinic:B-0"]],
    )
    t = turn_form(s)
    assert t["width"] == 150 and t["height"] == 200
    assert t["boxes"]["$junction:B"] == (0, 0, 150, 26)
    assert t["boxes"]["B01"] == (90, 26, 150, 80)
    assert t["links"] == s["links"] and t["access"] == s["access"]
    assert s["boxes"]["$junction:B"] == (0, 20, 26, 140)


def test_same_intent_can_change_orientation_without_losing_doors():
    from experiments.campus.departments import offline
    from layout_engine.cluster_review import structure

    baseline = offline("M")
    turned = offline("M", rotation=True)
    assert baseline["intent"] == turned["intent"]
    assert len(structure(baseline["plan"])["axes"]) == 1
    assert structure(turned["plan"])["axes"] == ["x", "y"]
    assert not turned["check"]["errors"]
    assert turned["plan"]["access"]["B01"] == "$junction:B"
    assert structure(turned["plan"])["through_corridors"] == 0
