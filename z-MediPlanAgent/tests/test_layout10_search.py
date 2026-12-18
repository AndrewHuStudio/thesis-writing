"""Integration checks through Layout10's public metric geometry contract."""

from collections import Counter
from copy import deepcopy

import pytest
from shapely.geometry import shape

from experiments.layout10.test_agent import live
from tools.layout10.search import revise, solve


def test_design_and_change_keep_the_program_and_version_history():
    c = live("integration")[2]
    plans = solve(c["project"], c["schedule"], c["required"])
    assert len(plans) >= 2
    plan = plans[0]
    assert not plan["issues"]
    r = [s for s in plan["rooms"] if s["kind"] != "corridor"]
    assert Counter(s["name"] for s in r) == Counter({k["name"]: k["count"] for k in c["schedule"]})
    assert all(abs(s["net"] - s["target"]) <= 0.01 for s in r)
    assert plan["metrics"]["wall_m2"] == pytest.approx(shape(plan["solid"]).area, abs=0.001)
    key = next(s["id"] for s in r if s["kind"] == "consultation")
    old = deepcopy(plan)
    edit = revise(c["project"], plan, key, "widen", c["required"])
    assert plan == old and edit["rooms"] == plan["rooms"]
    changes = [(a, b) for a, b in zip(plan["doors"], edit["doors"]) if a != b]
    ((a, b),) = changes
    assert b["clear_width"] - a["clear_width"] == pytest.approx(0.1)
    assert not edit["issues"]
    assert edit["revision"] == 2 and edit["parent"] == plan["digest"]


def test_infeasible_site_must_not_shed_rooms():
    c = live("capacity")[2]
    c["project"]["layout_site"]["buildable_areas"][0]["polygon"]["exterior"] = [
        [5, 5],
        [6, 5],
        [6, 6],
        [5, 6],
    ]
    assert solve(c["project"], c["schedule"]) == []


def test_room_exchange_keeps_an_earlier_door_edit():
    from tools.layout10.local import exchange

    c = live("three")[2]
    p = solve(c["project"], c["schedule"], c["required"])[0]
    q = revise(c["project"], p, "R002-01", "reverse", c["required"])
    z = exchange(c["project"], q, "R002-02", "R007-01", c["required"])
    assert z["parent"] == q["digest"] and z["revision"] == 3
    assert not z["issues"]
    old = {r["id"]: r["box"] for r in q["rooms"]}
    new = {r["id"]: r["box"] for r in z["rooms"]}
    assert {k for k in old if old[k] != new[k]} == {"R002-02", "R007-01"}
    assert new["R002-02"] == old["R007-01"]
    assert next(d for d in z["doors"] if d["id"] == "D-R002-01")["reverse"]
    with pytest.raises(ValueError):
        exchange(c["project"], z, "R002-01", "R003-01")


def test_external_wall_increment_never_comes_out_of_the_net_area():
    c = live("thickness")[2]
    plan = solve(c["project"], c["schedule"], c["required"], inner=0.2, outer=0.32)[0]
    assert not plan["issues"]
    assert plan["metrics"]["net_m2"] == pytest.approx(378, abs=0.01)
    assert plan["outset"] == pytest.approx(0.22)
    assert {w["thickness"] for w in plan["walls"]} == {0.2, 0.32}


def test_widening_next_to_service_window_preserves_the_window_and_pier():
    from tools.layout10.doors import room_doors

    wall = {
        "id": "host",
        "length": 2.98556,
        "axis": [[0, 0], [2.98556, 0]],
        "normal": [0, 1],
        "spaces": ["reg", "c"],
        "inset": 0.08,
        "thickness": 0.16,
    }
    reg = {"id": "reg", "kind": "registration"}
    before = room_doors(reg, wall)
    after = room_doors(reg, wall, "widen")
    assert after[0]["width"] == 1.3 and after[1] == before[1]
    assert after[1]["offset"] - after[0]["offset"] - after[0]["width"] >= 0.3
