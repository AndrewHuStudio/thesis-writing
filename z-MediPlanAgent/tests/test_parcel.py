import pytest
from shapely import Polygon, box
from ortools.sat.python import cp_model
from layout_engine.site import domain, approach_face
from layout_engine.packing import Conflict


def project(coords, gate=(7, 4)):
    p = {"polygon": {"exterior": coords}}
    return {
        "layout_site": {
            "units": "m",
            "boundary": p,
            "buildable_areas": [p],
            "entrance_anchors": [{"id": "A", "point": gate}],
        }
    }


def test_side_follows_recess():
    p = project([[0, 0], [10, 0], [10, 10], [7, 10], [7, 3], [4, 3], [4, 10], [0, 10], [0, 0]])
    assert approach_face(p, "A") == 0
    assert domain(p).area == 79


def test_invalid_domain():
    with pytest.raises(Conflict):
        domain(project([[0, 0], [10, 10], [10, 0], [0, 10]]))


def test_solve_edges_not_just_corners():
    from layout_engine.parcel import Parcel

    poly = Polygon([(0, 0), (10, 0), (10, 10), (7, 10), (7, 3), (4, 3), (4, 10), (0, 10)])
    for rect, ok in [
        ((5, 5, 95, 25), True),
        ((5, 5, 95, 95), False),
        ((70, 5, 90, 45), False),
        ((72, 5, 90, 45), True),
    ]:
        model = cp_model.CpModel()
        Parcel(poly).contain(model, rect)
        assert (cp_model.CpSolver().solve(model) == cp_model.OPTIMAL) == ok


def test_diagonal_costs_real_space():
    from layout_engine.parcel import Parcel

    poly = Polygon([(0, 0), (10, 0), (0, 10)])
    model = cp_model.CpModel()
    x = model.new_int_var(1, 100, "width")
    Parcel(poly).contain(model, [2, 2, x, 50])
    model.maximize(x)
    solver = cp_model.CpSolver()
    assert solver.solve(model) == cp_model.OPTIMAL
    assert solver.value(x) == 46
    assert poly.covers(box(0.2, 0.2, solver.value(x) / 10, 5).buffer(0.16, join_style="mitre"))


def test_local_solve_cannot_cross_the_diagonal():
    from layout_engine.local import reshape

    p = project([[0, 0], [10, 0], [0, 10]])
    p["rooms"] = {}
    plan = dict(boxes={"room": [1, 1, 6, 5]}, access={}, doors=[], grid=[[1, 6], [1, 5]])
    with pytest.raises(Conflict):
        reshape(p, {"centres": []}, plan, {"room"}, [], 0.2, 1, [])
    revised = reshape(p, {"centres": []}, plan, {"room"}, [], 1.5, 1, [])
    assert domain(p).covers(box(*revised["room"]).buffer(0.18, join_style="mitre"))


def test_visibility_detours_inside_redline():
    from layout_engine.openings import visibility
    from shapely import LineString

    p = Polygon([(0, 0), (10, 0), (10, 10), (7, 10), (7, 3), (4, 3), (4, 10), (0, 10)])
    walk = visibility(box(1, 1, 2, 2), [0, 8], [9, 7], p)
    assert len(walk) > 2 and p.covers(LineString(walk))


def test_void_and_translated_origin():
    from layout_engine.parcel import Parcel

    poly = Polygon([(10, 20), (20, 20), (20, 30), (10, 30)], holes=[[(14, 23), (16, 23), (16, 25), (14, 25)]])
    for rect, ok in [([5, 5, 95, 95], False), ([5, 5, 95, 28], True)]:
        model = cp_model.CpModel()
        Parcel(poly).contain(model, rect, (100, 200))
        assert (cp_model.CpSolver().solve(model) == cp_model.OPTIMAL) == ok
