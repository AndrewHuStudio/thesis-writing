"""Independent geometry checks on the V2 reference pair and a rotated site."""

from collections import Counter
from copy import deepcopy
from math import dist

import pytest
import shapely as sh
from jsonschema import Draft202012Validator, ValidationError

from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from experiments.reviewer.replay import EXAMPLE, ROTATED, read, source
from tools.layout18.agents import bundle
from tools.layout_geometry.audit import fingerprint
from tools.reviewer import compare_scenes, scene, validate
from tools.reviewer.scene import PRIMARY, routes_for, validator


@pytest.fixture(scope="module")
def pair():
    return validate(read(EXAMPLE))


def test_bridge_schema_separates_selection_focus_and_receipts(pair):
    schema = {"$defs": validator().schema["$defs"], "$ref": "#/$defs/event"}
    check = Draft202012Validator(schema)
    view = pair["after"]
    issue = view["issues"][0]
    scope = dict(turnId="turn", taskId="task", revision=2, sceneId=view["sceneId"],
                 documentId="doc", redlineId="site", setbackId="setback")
    focus = dict(type="review-focus", attemptId="click", issueId=issue["id"],
                 roomIds=issue["roomIds"], routeIds=issue["routeIds"], bounds=issue["bounds"])
    for event in [
        focus,
        dict(type="review-snapshot", scene=view),
        dict(type="review-selection", objectIds=["object"], roomIds=["lobby"], routeIds=[]),
        dict(type="review-visibility", attemptId="show", flows=["staff"], layer="heat",
             overlayId=pair["before"]["sceneId"]),
        dict(type="review-receipt", attemptId="click", status="accepted"),
    ]:
        check.validate(scope | event)
    assert not check.is_valid(scope | focus | {"objectIds": ["unexpected"]})
    assert not check.is_valid(scope | focus | {"bounds": [1, 2]})
    assert not check.is_valid(scope | {"type": "review-receipt", "status": "accepted"})


def test_measurements_come_from_geometry_and_count_a_return_visit_once(pair):
    assert pair["comparison"]["delta"]["total"] == -45.6
    assert pair["comparison"]["rooms"]["added"] == ["walk:family"]
    assert pair["comparison"]["rooms"]["removed"] == ["walk:骨科"]
    assert "brief:R023:1" in pair["comparison"]["rooms"]["changed"]
    for view in (pair["before"], pair["after"]):
        doors = {d["id"]: d for d in view["openings"]}
        entries = {e["id"]: e for e in view["entries"]}
        counts = Counter()
        assert set(PRIMARY) <= view["flows"].keys()
        for trip in view["routes"]:
            for pts, field in [("points", "indoorM"), ("fullPoints", "totalM")]:
                assert abs(sh.LineString(trip[pts]).length - trip[field]) < .001
            for end in [0, -1]:
                if trip["stops"][end] in entries:
                    gate = entries[trip["stops"][end]]
                    assert trip["fullPoints"][end] == gate["points"][0]
                    assert trip["points"][end] == gate["points"][-1]
                    assert trip["doorIds"][end] == gate["doorId"]
            assert all(doors[k]["kind"] != "window" for k in trip["doorIds"])
            if trip["role"] in PRIMARY:
                counts.update(set(trip["roomIds"]))
        for room in view["rooms"]:
            assert room["heat"] == counts[room["id"]]
            assert room["points"][0] == room["points"][-1]
            assert sh.Polygon(room["points"]).area > 0
    assert counts["骨科:side"] == 70


def test_click_bounds_and_clipped_evidence(pair):
    view = pair["after"]
    rooms = {r["id"]: sh.Polygon(r["points"]) for r in view["rooms"]}
    lines = {t["id"]: sh.LineString(t["points"]) for t in view["routes"]}
    cases = Counter()
    for issue in view["issues"]:
        cases[issue["code"]] += 1
        assert set(issue["roomIds"]) <= rooms.keys()
        assert set(issue["routeIds"]) <= lines.keys()
        points = [p for g in issue["geometry"] for p in g["points"]]
        assert list(sh.MultiPoint(points).bounds) == issue["bounds"]
        if issue["code"] == "staff_wait":
            assert issue["owner"] == "layout"
            segment = sh.LineString(points)
            assert rooms[issue["roomIds"][0]].buffer(.00001).covers(segment)
            assert lines[issue["routeIds"][0]].buffer(.00001).covers(segment)
        if issue["code"] == "clean_soiled_contact":
            assert issue["owner"] == "topology"
            assert len(points) == 2
            for p in points:
                assert sum(lines[k].distance(sh.Point(p)) < 1e-5 for k in issue["routeIds"]) >= 2
    assert cases["staff_wait"] == 4
    assert cases["clean_soiled_contact"] == 1


def test_different_sites_stale_metrics_and_invalid_coordinates_are_rejected(pair):
    bad = deepcopy(pair["after"])
    bad["frame"]["boundary"]["exterior"][0][0] += 1
    with pytest.raises(ValueError, match="different briefs or site"):
        compare_scenes(pair["before"], bad)
    bad = deepcopy(pair["after"])
    bad["rooms"][0]["heat"] += 1
    with pytest.raises(ValueError, match="changed after"):
        validate(bad)
    bad["rooms"][0]["points"][0][1] = float("nan")
    with pytest.raises(ValueError, match="JSON"):
        validate(bad)
    bad["rooms"][0]["points"][0] = [1]
    with pytest.raises(ValidationError):
        validate(bad)
    changed = deepcopy(pair)
    changed["comparison"]["delta"]["total"] = -999
    with pytest.raises(ValueError, match="Stale comparison"):
        validate(changed)


def test_missing_audit_and_service_window_cannot_substitute_for_passage(pair):
    with pytest.raises(ValueError, match="verified circulation"):
        scene({}, {}, {}, {}, {}, candidate=1, sources={})
    data = pair["after"]
    window = next(d for d in data["openings"] if d["kind"] == "window")
    t = {"target": "a", "rooms": ["a"], "doors": [window["id"]]}
    with pytest.raises(ValueError, match="service window"):
        routes_for({"routes": {"patient": [t]}}, {}, {"a": {}}, {window["id"]: window})


def test_real_selection_recheck_and_rotated_coordinates(tmp_path):
    runtime = bundle(None, Store(tmp_path / "review.db"))
    tool = runtime.tools["assess_plan"]
    assert tool.publishes == "review"
    assert {a.name for a in runtime.agents.values() if tool.name in a.tools} == {"reviewer"}
    raw, run, _, _ = source(ROTATED)
    plan = raw["plan"]
    data = {
        "project": (1, raw["request"]), "program": (2, {"case": run["approved"]}),
        "organization": (1, {}), "review": (0, None),
        "study": (3, {"plans": [plan], "method": {"cases": [raw["case"]],
                       "resolved": [raw["organization"]]}}),
        "selection": (4, {"candidate": 1, "digest": fingerprint(plan), "sources": {"study": 3}}),
    }

    def lookup(keys):
        return {key: data[key] for key in keys}

    args = dict(decision="核对现场入口与外运方向", concerns=["急诊与污物共用场地入口"],
                return_to="topology", verdict="revise", expected_revision=0)
    report = tool.run(args, lookup)
    validate_value("review", runtime.artifacts["review"], report, lookup)
    view = validate(report["metrics"]["scene"])
    assert view["planId"] == report["selected"]
    assert view["sources"]["selection"] == 4
    assert view["metrics"] == raw["objectives"]
    polygon = run["request"]["project"]["layout_site"]["boundary"]["polygon"]
    assert view["frame"]["boundary"]["exterior"][:-1] == polygon["exterior"]
    issues = [f for f in view["issues"] if f["code"] == "emergency_waste_gate"]
    assert len(issues) == 2 and all(f["bounds"] == [22, 22, 22, 22] for f in issues)
    for door in view["openings"]:
        assert dist(*door["points"]) > 0
    data["selection"][1]["sources"]["study"] = 2
    with pytest.raises(ToolError, match="obsolete"):
        tool.run(args, lookup)
