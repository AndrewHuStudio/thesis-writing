"""Recursive allocation must deliver a buildable design, including the door and furniture checks."""

from shapely import box, union_all

from experiments.layout10.audit_site import check
from experiments.layout10.test_agent import commission, project
from tools.layout10.location import place
from tools.layout10.partition import instances
from tools.layout10.search import detail
from tools.layout11.slicing import candidates


def test_recursive_design_produces_connected_branches_and_keeps_shared_walls():
    parcel = box(0, 0, 72, 64) - box(43, 0, 72, 19)
    site = project(parcel, parcel.buffer(-4, join_style="mitre"), [(24, 0), (13, 64), (53, 64)])
    case = commission(1, "C") | {"project": site}
    program = instances(case["schedule"])
    params = {"inner": 0.16, "outer": 0.24, "strategy": "balanced"}
    for raw, _ in candidates(site, program, case["required"], 17, 0.16, 0.24, {}):
        corridors = [r["box"] for r in raw if r["kind"] == "corridor"]
        if len({x1 - x0 > y1 - y0 for x0, y0, x1, y1 in corridors}) < 2:
            continue
        mass = union_all([box(*r["box"]) for r in raw])
        if mass.envelope.area - mass.area < 12:
            continue
        fitted = place({"rooms": raw}, (0, 0, 0, False, False), 0.08)
        plan = detail(site, fitted, params, case["required"])
        assert not plan["issues"]
        assert check(case, plan)["ok"]
        return
    raise AssertionError("No connected multi-directional branch plan with a substantial setback")


def test_two_mandatory_waiting_areas_stay_on_the_respective_patient_routes():
    from tools.layout11.search import solve

    site = project(box(0, 0, 87, 83), box(4, 4, 83, 79), [(45, 0), (17, 83), (57, 83)])
    case = commission(1, "C") | {"project": site}
    for i, row in enumerate(case["schedule"]):
        row["key"] = f"room-{i}"
    halls = [r for r in case["schedule"] if r["kind"] == "hall"]
    clinics = [r for r in case["schedule"] if r["kind"] == "consultation"]
    site["waiting_units"] = [
        {"hall": f"brief:{h['key']}:1", "serves": [c["key"]], "minimum_seats": 6}
        for h, c in zip(halls, clinics, strict=True)
    ]
    site["joint_program"] = {"mandatory_halls": [row["hall"] for row in site["waiting_units"]]}
    plans = solve(site, case["schedule"], case["required"], intent={"method": "slicing"})
    assert plans
    for plan in plans:
        assert plan["metrics"]["mandatory_count"] == 12
        assert plan["metrics"]["direct_wait"] == 12
        assert not plan["issues"] and check(case, plan)["ok"]
