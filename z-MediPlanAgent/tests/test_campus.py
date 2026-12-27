import json
from copy import deepcopy
from functools import partial
from math import ceil
from itertools import pairwise
import pytest
from shapely import LineString, Point, box, union_all

from experiments.campus.run import frozen, checked_dwell
from layout_engine.site import domain, redline, approach_face, anchors
from layout_engine.validation import fingerprint, geometry, measure
from layout_engine.wings import detail
from layout_engine.journeys import journeys
from tools.campus import analyst_tool, expand, publish
from tools.group_brief import BRIEF, PROJECT
from tools.group_design import ARTIFACTS
from core.artifacts import validate_value
from core.runtime import error_receipt, parse
from core.store import Store
from core.tools import ToolError
from experiments.campus.schedule import request


@pytest.mark.parametrize("size,front,n,t", [("L", 1, 290, 25), ("M", 0, 88, 15), ("S", 3, 28, 8)])
def test_lock(size, front, n, t):
    p = frozen(size)
    assert len(p["rooms"]) == n and len(p["trips"]) == t
    assert set(anchors(p)) == {r["gate"] for r in p["trips"]}
    for trip in p["trips"]:
        assert trip["stops"][0] == trip["stops"][-1] == "@"
        assert all(k in p["rooms"] for k in trip["stops"][1:-1])
    assert approach_face(p, "main") == front
    assert redline(p).covers(domain(p))
    assert not domain(p).equals(box(*domain(p).bounds))
    site = p["layout_site"]
    for g in site["entrance_anchors"]:
        assert Point(g["point"]).distance(redline(p).boundary) < 1e-7
        assert not redline(p).covers(Point(g["road_point"]))
    for segment, edge, margin in zip(
        pairwise(redline(p).exterior.coords),
        pairwise(domain(p).exterior.coords),
        site["setbacks"],
        strict=True,
    ):
        assert LineString(segment).distance(LineString(edge)) == pytest.approx(margin)
    b = p["brief"]
    assert b["lobby"] == ceil(
        ceil(b["peak_hour"] * (1 + b["escorts"]) * b["dwell_minutes"] / 60) * b["per_person"]
    )
    locked = dict(project_revision=1, digest=fingerprint(p), decision="核对历史冻结版本")
    assert publish(locked, lambda keys: {PROJECT: (1, p)}, inference=False)["problem"] == p
    source = request(size)
    # The archived schedule remains readable even if a fresh submission violates today's source.
    minima = {r["name"]: r["area"] for u in source["units"].values() for r in u["rows"]}
    conflicts = [c["name"] for c in b["adjust"] if c["area"] < minima.get(c["name"], 0)]
    assert conflicts == {"L": ["分诊", "住院大厅"]}.get(size, [])
    if conflicts:
        with pytest.raises(ToolError) as exc:
            expand(source, b)
        assert list(exc.value.affected_entities) == conflicts
    else:
        assert expand(source, b)["rooms"] == p["rooms"]
    with pytest.raises(ToolError):
        publish({"project_revision": 1, "digest": "drift"}, lambda keys: {PROJECT: (1, p)})


def submit(store, adjustments, revision=0):
    tool = analyst_tool(store.read([PROJECT])[PROJECT][1])
    params = dict(project_revision=1, expected_revision=revision, peak_hour=30, dwell_minutes=15,
                  escorts=0.7, per_person=1.8, adjust=adjustments, sharing="保留工位", decision="核对净面积")
    args = parse(tool.parameters, {"function": {"arguments": json.dumps(params)}})
    return store.publish(
        f"program-{revision}", key=tool.publishes, expected_revision=revision, request=args,
        produce=partial(tool.run, args, inference=False),
        validate=partial(validate_value, BRIEF, ARTIFACTS[BRIEF]),
    )


@pytest.mark.parametrize("area", [16, 17.5])
def test_source_minimum_survives_retry_reload_and_geometry(tmp_path, area):
    source = request("S")
    store = Store(tmp_path / "size.sqlite3")
    store.seed({PROJECT: source})
    room = dict(source["units"]["B"]["rows"][1], unit="B")
    invalid = dict(room, area=8)
    with pytest.raises(ToolError) as exc:
        submit(store, [invalid])
    error = error_receipt(exc.value)["error"]
    assert error["code"] == "area_minimum" and error["retry_unchanged"] is False
    assert error["affected_entities"] == ["全科诊室"]
    assert all(s in error["message"] for s in ("B", "全科诊室", "16 ㎡", "8 ㎡"))
    assert store.read([BRIEF])[BRIEF] == (0, None)
    assert store.read_revision(BRIEF, 1) is None

    assert submit(store, [dict(room, area=area)])["revision"] == 1
    reopened = Store(store.path)
    rev, brief = reopened.read([BRIEF])[BRIEF]
    p = brief["problem"]
    assert rev == 1 and expand(source, p["brief"]) == p
    for key in ("B02", "B03", "B04"):
        assert p["rooms"][key]["area"] == area
        assert p["rooms"][key]["cap"] == round(area * 1.55, 2)
    # Isolate the area check with a square satisfying the short-side constraint.
    plan = dict(boxes={"B02": [0, 0, 3.6, 3.6]}, doors=[], grid=[], columns=[], access={})
    result = geometry(p, dict(direct=[], groups=[]), plan)
    assert 8 < result["clear"]["B02"] < 12.4
    assert any(e.startswith("area/dimension B02 ") for e in result["errors"])
    with pytest.raises(ToolError, match="全科诊室"):
        submit(reopened, [dict(room, name="新增用房"), invalid], revision=1)
    assert reopened.read([BRIEF])[BRIEF] == (rev, brief)
    assert reopened.read_revision(BRIEF, 2) is None
    assert reopened.read([PROJECT])[PROJECT] == (1, source)


def test_adjustment_uses_current_source_row(tmp_path):
    source = request("S")
    row = source["units"]["A"]["rows"][0]
    row["area"] = 19.5
    store = Store(tmp_path / "size.sqlite3")
    store.seed({PROJECT: source})
    change = dict(row, unit="A", area=19.49)
    with pytest.raises(ToolError, match="分诊") as exc:
        submit(store, [change])
    assert "19.5 ㎡" in str(exc.value) and "19.49 ㎡" in str(exc.value)
    assert submit(store, [dict(change, area=19.5), dict(change, name="新增用房")])["revision"] == 1


def test_duration_cannot_change_capacity():
    p = frozen("M")
    q = deepcopy(p)
    q["rooms"].clear()
    q["trips"].clear()
    q["brief"]["dwell_minutes"] = 9
    locked = checked_dwell(p, q)
    assert locked["rooms"] == p["rooms"] and locked["trips"] == p["trips"]
    assert locked["brief"]["lobby"] > p["brief"]["lobby"]


def test_real_routes_and_setbacks():
    p = frozen("S")
    o = {k: k for k in anchors(p)}
    o.update(
        left=[["A", "G"], ["B", "U"]],
        right=[["E", "K"], ["J", "W", "Y"]],
        to=dict(staff="U", logistics="G", waste="W"),
        direct=[],
        groups=[],
    )
    plan = detail(p, o, dict(pitch=7.8, street=3, branch=2.5, depth=4.8))
    result = measure(p, o, plan)
    assert not result["errors"] and result["reachable"] == len(p["trips"])
    footprint = union_all([box(*r) for r in plan["boxes"].values()]).buffer(0.16, join_style="mitre")
    assert domain(p).covers(footprint) and result["footprint"] == pytest.approx(footprint.area, abs=0.001)
    routes, errors = journeys(p, o, plan)
    assert not errors
    doors = {d["anchor"]: d["point"] for d in plan["doors"] if d["kind"] == "entry"}
    for row in routes:
        assert row["points"][0] == row["points"][-1] == doors[row["gate"]]
        assert row["indoor"] == pytest.approx(LineString(row["points"]).length, abs=0.001)
        assert "outdoor" not in row
    plan["doors"] = [d for d in plan["doors"] if d["b"] != "@logistics"]
    assert "missing gate logistics" in measure(p, o, plan)["errors"]


def test_entrance_tasks_and_balancing():
    from tools.campus import gate_services
    from layout_engine.allocation import allocate

    p = frozen("L")
    targets = gate_services(p)
    assert targets["waste"] == ["X"]
    assert targets["emergency"] == ["N"]
    # Admission and visits go to the hall. The discharge return starts at the lift.
    assert targets["inpatient"] == ["Q", "R"]
    p = frozen("S")
    assigned = allocate(
        p, {k: 1 for k in p["services"]}, 2, 4.8, {"staff": "U", "waste": "W", "logistics": "W"}
    )
    keys = [k for row in assigned["left"] + assigned["right"] for k in row]
    assert sorted(keys) == sorted(p["services"])
    assert all(k in assigned["adjusted"] for row in assigned["left"] for k in row)


def test_grid_respects_corridor():
    from layout_engine.openings import axis

    marks = [0, 5.9, 8.9, 14.8, 20.7, 23.7, 29.6]
    passage = [(5.9, 8.9), (20.7, 23.7)]
    grid = axis(marks, 8, passage)
    assert grid[0] == 0 and grid[-1] == 29.6
    assert not any(a < q < b for q in grid for a, b in passage)
