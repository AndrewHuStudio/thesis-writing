from shapely import box

from experiments.layout10.audit_site import check
from experiments.layout10.test_agent import commission, project


def sample():
    return dict(
        project=project(box(0, 0, 75, 62), box(5, 5, 70, 57), [(22, 0), (50, 62), (60, 62)]),
        **commission(1, "C"),
    )


def test_compact_commission_has_multiple_organizations_and_nested_waiting():
    from tools.layout11.search import solve

    c = sample()
    plans = solve(c["project"], c["schedule"], c["required"], intent={"method": "growth"})
    assert len(plans) >= 2
    assert len({p["metrics"]["structure"] for p in plans}) == len(plans)
    for p in plans:
        assert not p["issues"] and check(c, p)["ok"]
        assert p["metrics"]["direct_wait"] >= 4
        assert p["metrics"]["rooms"] == 34
        assert p["metrics"]["area_error"] <= 0.01


def test_structure_ignores_names_width_and_drawing_orientation():
    from copy import deepcopy

    from tools.layout11.search import solve
    from tools.layout11.structure import profile

    c = sample()
    p = solve(c["project"], c["schedule"], c["required"], intent={"method": "growth"})[0]
    rotated = deepcopy(p)
    for r in rotated["rooms"]:
        x, y, u, v = r["box"]
        r.update(box=[y + 10, -u, v + 10, -x], name="new")
    for d in rotated["doors"]:
        d["width"] += 0.1
    assert profile(rotated)["structure"] == p["metrics"]["structure"]


def test_exterior_room_can_grow_without_transferring_floor_area():
    from tools.layout11.local import expand
    from tools.layout11.search import solve

    c = sample()
    p = solve(c["project"], c["schedule"], c["required"], intent={"method": "growth"})[0]
    key = next(
        w["spaces"][0]
        for w in p["walls"]
        if w["kind"] == "exterior"
        and any(r["id"] == w["spaces"][0] and r["kind"] == "storage" for r in p["rooms"])
    )
    new, revision = expand(c, p, key, 2)
    assert check(new, revision)["ok"]
    assert revision["parent"] == p["digest"]
    assert abs(revision["metrics"]["net_m2"] - p["metrics"]["net_m2"] - 2) < 0.001
    original = {r["id"]: r["box"] for r in p["rooms"]}
    assert [r["id"] for r in revision["rooms"] if original[r["id"]] != r["box"]] == [key]
