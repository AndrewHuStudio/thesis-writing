from copy import deepcopy
import pytest
from experiments.campus.traffic_cases import imaging_example
from layout_engine.orthogonal import embed
from layout_engine.traffic_review import review


@pytest.fixture(scope="module")
def example():
    g = imaging_example()
    rooms = {k: dict(area=12, cap=23, short=2.5) for k in g["nodes"]}
    rooms["wait"] = dict(area=30, cap=55, short=3)
    rooms["back"] = dict(area=20, cap=44, short=2.4, aspect=8)
    site = dict(size=[23, 20], columns=[[8, 8]])
    result = embed(g, rooms, site)
    assert result["status"] == "verified", result
    return g, rooms, site, result["plan"]


def test_control_doors_are_real_and_exclusive(example):
    g, r, s, p = example
    assert not review(g, r, s, p)["errors"]
    for change in ["delete", "roles", "point"]:
        plan = deepcopy(p)
        d = next(d for d in plan["doors"] if d["a"] == "back" and d["b"] == "control1")
        if change == "delete":
            plan["doors"].remove(d)
        if change == "roles":
            d["roles"].append("patient")
        if change == "point":
            d["point"] = [0, 0]
        assert any(d["id"] in err for err in review(g, r, s, plan)["errors"])


def test_lost_distribution_and_boundary(example):
    g, r, s, p = example
    plan = deepcopy(p)
    plan["doors"] = [d for d in plan["doors"] if d["b"] != "scan1"]
    plan["boxes"]["scan2"][0] = -1
    errors = " ".join(review(g, r, s, plan)["errors"])
    assert "scan1" in errors and "serves" in errors and "scan2" in errors and "boundary" in errors
