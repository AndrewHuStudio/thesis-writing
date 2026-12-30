"""Opt-in decisions13. No archived designs, paid calls, or geometry fixtures."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from agents.layer_design import CONCEPT, REVIEW
from core.tools import ToolError, object_schema
from layout_engine.validation import fingerprint
from tools.campus_patterns import TYPES
from tools.decisions13 import acknowledgment, fields, network
from tools.demand13 import assess, verified
from tools.group_brief import ORG, STUDY
from tools.organization11 import authorize, routes, specification


def demand():
    rooms = {i: dict(kind="consultation", activity=i) for i in ("A", "B")}
    rooms["wait"] = dict(kind="hall", activity="waiting")
    plan = dict(
        basis="hypothetical",
        without_consult=1,
        demand=[dict(activity=k, first=2, returns=1, per_room_hour=4, utilization=0.75) for k in ("A", "B")],
    )
    return rooms, plan


def test_check_per_activity_even_if_total_is_sufficient():
    rooms, plan = demand()
    assert assess(5, rooms, plan)["contacts"] == 6
    plan["demand"][0]["returns"] += 1
    plan["demand"][1]["returns"] -= 1
    with pytest.raises(ToolError) as caught:
        assess(5, rooms, plan)
    assert caught.value.affected_entities == ["A"]
    assert not caught.value.retry_unchanged


@pytest.mark.parametrize(
    "defect", ["missing", "duplicate", "mismatch", "zero", "over", "negative", "infinite"]
)
def test_no_unbalanced_or_unknown_demand(defect):
    rooms, plan = demand()
    first = plan["demand"][0]
    if defect == "missing":
        plan["demand"].pop()
    if defect == "duplicate":
        plan["demand"].append(first)
    if defect == "mismatch":
        plan["without_consult"] = 0
    if defect == "zero":
        first["per_room_hour"] = 0
    if defect == "over":
        first["utilization"] = 1.5
    if defect == "negative":
        first["returns"] = -1
    if defect == "infinite":
        first["per_room_hour"] = float("inf")
    with pytest.raises(ToolError):
        assess(5, rooms, plan)


def test_verified_recounts_rooms_and_rejects_historical_brief():
    rooms, plan = demand()
    b = dict(problem=dict(brief=dict(peak_hour=5), rooms=rooms))
    with pytest.raises(ToolError):
        verified(b)
    b["problem"]["brief"]["consultation"] = assess(5, rooms, plan)
    assert verified(b) is b
    rooms["C"] = rooms["A"]
    with pytest.raises(ToolError):
        verified(b)


def skeleton():
    return dict(
        public=[
            dict(id=k, parent=p, name=k, shape="hall", services=[k.upper()])
            for k, p in [("x", "main"), ("y", "x"), ("z", "x")]
        ],
        back=[dict(id="private", parent="x", gates=["staff"], name="internal")],
        pitch=7.5,
        waiting="quiet",
        outline="axial",
        network="parent_links",
    )


def test_initial_schema_does_not_inherit_legacy_ack_or_duplicate_graph():
    legacy = object_schema(brief_revision={"type": "integer"}, concept={}, review={}, respond_to={})
    schema = fields(legacy, CONCEPT, REVIEW)
    assert "respond_to" not in schema["properties"]
    assert "feedback" not in schema["required"]
    payload = dict(
        brief_revision=1, concept=skeleton(), review=[dict(id="P1", reason="case", action="reject")]
    )
    validator = Draft202012Validator(schema)
    validator.validate(payload)
    payload["review"][0]["a"] = "other"
    assert not validator.is_valid(payload)
    assert len(TYPES) == 6


def test_explicit_public_graph_does_not_borrow_ownership_or_private_links():
    raw = skeleton()
    auto = network(raw, set("XYZ"))
    assert routes(auto) == ([["x", "y"], ["x", "z"]], [])
    assert auto["structure"]["scoring"]
    assert not {"batch", "limit"} & auto["structure"].keys()
    raw["geometry"] = dict(batch=2, limit=0)
    assert network(raw, set("XYZ"))["structure"]["batch"] == 2
    assert network(raw, set("XYZ"))["structure"]["limit"] == 0
    raw.update(network="explicit", links=[["x", "z"], ["y", "z"]])
    fresh = network(raw, set("XYZ"))
    assert routes(fresh) == (raw["links"], [])
    assert fresh["back"] == auto["back"]
    raw["links"].append(["private", "y"])
    with pytest.raises(ToolError) as caught:
        network(raw, set("XYZ"))
    assert set(caught.value.affected_entities) == {"private", "y"}


def test_loop_endpoints_and_court_reach_the_layout_spec_without_mutation():
    raw = skeleton()
    raw.update(
        loops=[dict(id="w", name="return", short=3, rank=1, between=["y", "z"])],
        geometry=dict(court=[dict(fronts=["x", "y", "w", "z"], minimum=4, maximum=11, use="garden")]),
    )
    old = deepcopy(raw)
    result = network(raw, set("XYZ"))
    assert raw == old
    assert routes(result)[1] == [["w", "y"], ["w", "z"]]
    assert specification(result)["court"]["fronts"] == ["x", "y", "w", "z"]
    raw["loops"][0]["between"] = ["y", "y"]
    with pytest.raises(ToolError):
        network(raw, set("XYZ"))


def test_disconnected_core_identifies_missing_service_segment():
    raw = skeleton() | dict(network="explicit", links=[["x", "y"]])
    with pytest.raises(ToolError) as caught:
        network(raw, set("XYZ"))
    assert "z" in caught.value.affected_entities


def test_feedback_bound_to_actual_layout_not_validation_error():
    data = {STUDY: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    a = dict(
        expected_revision=0, typology_review={"pattern": "hall"}, concept=network(skeleton(), set("XYZ"))
    )
    assert acknowledgment(a, read) == dict(study=0, organization=0, receipt="none")
    with pytest.raises(ToolError):
        acknowledgment(a | dict(feedback={"study": 1, "receipt": "error"}), read)
    intent = dict(binding="structure")
    response = [dict(unit="x", conflict="depth")]
    data[ORG] = (1, dict(engine="independent", sources={}, intent=intent))
    data[STUDY] = (1, dict(engine="independent", sources={ORG: 1}, intent=intent, response=response))
    a["expected_revision"] = 1
    with pytest.raises(ToolError):
        acknowledgment(a, read)
    for token in ("none", "wrong", fingerprint(response)):
        ack = acknowledgment(a | dict(feedback=dict(study=1, receipt=token)), read)
        if token == fingerprint(response):
            authorize(a | dict(respond_to=ack), read)
        else:
            with pytest.raises(ToolError):
                authorize(a | dict(respond_to=ack), read)
    data[ORG] = (2, data[ORG][1])
    with pytest.raises(ToolError):
        acknowledgment(a | dict(feedback=dict(study=1, receipt=fingerprint(response))), read)


def test_axis_diagnostic_agrees_with_current_solver_at_decimetre_boundary():
    from layout_engine.handoff11 import axis_conflicts
    from layout_engine.floor_concept import structural_limits
    from layout_engine.orthogonal import dimensions
    from ortools.sat.python import cp_model

    for length, feasible in ((37.5, True), (37.6, False), (48.6, False)):
        c = dict(clear_span=["a"], orientation={"a": 0}, min_length={"a": length}, pitch=8.1)
        size = dict(area=12.25, short=3.5, cap=2500, aspect=4.5)
        d = dict(concept=c, graph=dict(relations=[]), sizes={"a": size})
        m = cp_model.CpModel()
        w, h = [m.new_int_var(1, 1000, k) for k in "wh"]
        dimensions(m, "a", size, w, h)
        structural_limits(m, {"a": [0, 0, w, h]}, c)
        result = cp_model.CpSolver().solve(m)
        assert (result == cp_model.OPTIMAL) == feasible
        hits = list(axis_conflicts(d))
        assert bool(hits) == (not feasible)
        if hits:
            assert hits[0]["available_m"] == 37.5
        c["clear_span"] = []
        assert not list(axis_conflicts(d))
