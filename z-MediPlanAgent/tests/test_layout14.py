from copy import deepcopy

import pytest

from experiments.layout12.commissions import request
from tools.layout14.framework import certify, frames, prepare


def test_network_before_geometry_is_demand_dependent():
    small = prepare(request("M", 2, 6))
    big = prepare(request("R", 10, 8, access="multi"))
    assert len(big["centres"]) > len(small["centres"]) == 1
    assert len(list(frames(big, "joint"))) >= 3
    assert len(list(frames(big, "fixed"))) == 1
    assert sorted(g for z in big["centres"] for g in z["groups"]) == sorted(big["departments"])


def test_unauthorized_resize_is_refused():
    c = prepare(request("M", 2, 6))
    item = c["schedule"][0]
    item["adjustable"] = False
    before = deepcopy(c)
    with pytest.raises(ValueError):
        certify(c, [{"id": "brief:" + item["key"] + ":1", "box": [0, 0, 8, 8]}])
    assert c == before


def test_no_grid_control_uses_same_commission_and_no_posts():
    from tools.layout14.generate import generate

    client = request("B", 2, 6, access="staff")
    untouched = deepcopy(client)
    bare = generate(client, mode="free")
    fixed = generate(client, mode="fixed")
    assert bare["ok"] and fixed["ok"]
    assert client == untouched
    assert not bare["plan"]["grid"]["columns"]
    assert fixed["check"]["metrics"]["columns"] > 20
    assert len(bare["plan"]["rooms"]) == len(fixed["plan"]["rooms"])
    assert {r["id"] for r in bare["plan"]["rooms"]} == {r["id"] for r in fixed["plan"]["rooms"]}
    assert fixed["plan"]["coordination"]
    assert not fixed["check"]["metrics"]["column_routes"]
    assert not fixed["check"]["metrics"]["grid_long_spans"]
    for r in fixed["case"]["schedule"]:
        assert r["min_area"] <= r["area"] <= r["max_area"]


def test_reservation_changes_half_bays_before_walls_or_furniture():
    from tools.layout14.city import assemble

    case = prepare(request("B", 2, 8))
    for f in frames(case, "joint"):
        rooms, posts = assemble(case, f, "forum", True)
        clinics = [r for r in rooms if r["kind"] == "consultation"]
        _x, y, _u, v = clinics[0]["box"]
        assert v - y == pytest.approx(f["pitch"] / 2)
        assert (0, 0) in posts and (f["width"], 0) in posts
        assert all("clear" not in r for r in rooms)


def test_shared_datum_is_independent_of_lattice():
    from shapely import box, union_all

    from tools.layout14.city import assemble

    def edge(value):
        return union_all([box(*r["box"]) for r in value[0]]).length

    c = prepare(request("B", 2, 6))
    for mode in ("free", "fixed"):
        before, after = [assemble(c, next(frames(c, mode)), "forum", s) for s in (False, True)]
        assert bool(before[1]) == bool(after[1]) == (mode == "fixed")
        assert len(before[0]) == len(after[0])
        assert edge(after) < edge(before)


def test_centres_preserve_original_rooms_and_provide_real_faces():
    from tools.layout14.city import assemble

    original = request("C", 10, 8, access="multi")
    c = prepare(original)
    old = prepare(original, central=True)
    assert len(c["centres"]) == 3
    assert c["brief"]["rooms"] == old["brief"]["rooms"] + 6
    rows, _ = assemble(c, next(frames(c, "fixed")), "forum", True)
    for j in (1, 2):
        served = {r["kind"] for r in rows if r.get("via") == f"hub{j}"}
        assert {"registration", "pharmacy_counter", "vertical_core"} <= served
    assert len({r["typology"] for r in rows if r["kind"] == "hall"}) == 2
    assert len({round(r["box"][3] - r["box"][1], 2) for r in rows if r["kind"] == "storage"}) == 2


def test_bad_input_or_no_buildable_position_cannot_succeed():
    from tools.layout14.generate import generate

    raw = request("F", 10, 8, access="multi")
    assert not generate(raw, form="street", mode="fixed")["ok"]
    assert not generate(prepare(raw), mode="fixed")["ok"]
    assert not generate(raw, form="invalid", mode="fixed")["ok"]
    assert not generate(raw, mode="invalid")["ok"]


def test_staff_network_keeps_the_original_stop_and_accounts_for_unreachable_bypasses():
    from tools.layout14.generate import generate
    from tools.layout14.staff import divert, protected

    result = generate(request("Staff", 2, 6, access="staff"), mode="fixed")
    assert result["ok"]
    report = result["report"]
    plan = result["plan"]
    original = deepcopy(report)
    closed = divert(plan, report, "staff", 0)
    routes = protected(plan, report)
    assert report == original
    data = routes["staff"]
    assert data["before"] == report["metrics"]["staff_wait"]
    assert 0 < data["after"] <= closed["after"] <= data["before"]
    assert data["after"] + len(data["routes"]) == data["before"]
    assert routes["waste"]["before"] == routes["waste"]["after"] == 0
    stays = {t["target"]: t for t in original["routes"]["staff"]}
    banned = {r["id"] for r in plan["rooms"] if r["kind"] == "hall"}
    for t in data["routes"]:
        old = stays[t["target"]]
        assert not banned.intersection(t["rooms"])
        assert t["stops"] == old["stops"]
        assert t["length_m"] <= old["length_m"] + 12.0001
    assert data["column_review"]["ok"]
    with pytest.raises(ValueError):
        divert(plan, report, "patient")


def test_column_detour_recomputes_instead_of_erasing_warning():
    from tools.layout14.generate import generate
    from tools.layout14.paths import clearance_paths

    result = generate(request("R", 2, 6, access="staff"), mode="fixed")
    before = result["check"]["metrics"]["column_near_routes"]
    after = clearance_paths(result["plan"], result["report"])
    assert after["ok"]
    assert after["check"]["column_near_routes"] < before
    assert after["metrics"]["full_count"] == 12
    assert before == result["check"]["metrics"]["column_near_routes"]
