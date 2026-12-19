"""Measure the physical rear elevation through the public unit generator."""

import itertools

import pytest

from experiments.layout12.commissions import questions
from tools.layout17.parts import units
from tools.layout17.topology import intent, program


@pytest.mark.parametrize("name", ["Medium", "Campus", "Regional"])
def test_flat_store_elevation_preserves_program_and_posts(name):
    c = program(questions()[name])
    seed, _ = units(c, intent(c))
    rooms = sorted([r for r in seed.rows if r.get("sector") == "store"], key=lambda r: r["box"][0])
    assert len({r["box"][1] for r in rooms}) == 1
    assert len({r["box"][3] for r in rooms}) == 1
    assert all(r["via"] == "drugrail" for r in rooms)
    edges = {r["box"][0] for r in rooms} | {rooms[-1]["box"][2]}
    assert all(a["box"][2] == b["box"][0] for a, b in itertools.pairwise(rooms))
    assert len([x for x, y in seed.pins if y == rooms[0]["box"][1] and x in edges]) >= 3
    areas = {}
    tasks = {s["use"]: s for s in c["schedule"] if s["sector"] == "store"}
    for r in rooms:
        a, b, x, y = r["box"]
        key = r["use"]
        t = tasks[key]
        areas[key] = (x - a - 0.16) * (y - b - 0.16)
        assert t["min_area"] <= areas[key] <= t["max_area"]
        assert min(x - a, y - b) - 0.16 >= t["mindim"]
    assert set(areas) == set(tasks)
    assert areas["medicine_store"] > 2 * areas["weak_current"]


def test_no_forced_depth_when_minimum_and_maximum_do_not_overlap():
    from tools.layout17.parts import align_frontage

    rows = [
        {"key": k, "via": "drugrail", "sector": "store", "box": b}
        for k, b in [("big", [9, -6, 15, 0]), ("small", [15, -3, 18, 0])]
    ]
    tasks = [
        {"key": "big", "mindim": 5, "min_area": 28, "max_area": 40, "desired": 34, "aspect": 1},
        {"key": "small", "mindim": 2.5, "min_area": 6, "max_area": 10, "desired": 8, "aspect": 1},
    ]
    pins = [(9, -3), (15, -3), (18, -3)]
    align_frontage(rows, pins, tasks, 9)
    assert [r["box"] for r in rows] == [[9, -6, 15, 0], [15, -3, 18, 0]]
    assert pins == [(9, -3), (15, -3), (18, -3)]
