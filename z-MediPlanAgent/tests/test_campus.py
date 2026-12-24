from copy import deepcopy
from math import ceil
from itertools import pairwise
import pytest
from shapely import LineString, Point, box, union_all

from experiments.campus.run import frozen, checked_dwell
from layout_engine.site import domain, redline, approach_face, anchors
from layout_engine.validation import measure
from layout_engine.wings import detail
from layout_engine.journeys import journeys
from tools.campus import expand, publish
from tools.group_brief import PROJECT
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
    assert expand(request(size), b)["rooms"] == p["rooms"]
    with pytest.raises(ToolError):
        publish({"project_revision": 1, "digest": "drift"}, lambda keys: {PROJECT: (1, p)})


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
