"""Interlocking departmental fronts in the local wall-line model (metres)."""
from copy import deepcopy

import pytest
from layout_engine.edge_refit import revise
from layout_engine.fit_detail import cuts


# An elbow, and a neighbouring space touching both inside edges.
ELBOW = {"a": [2, 2, 5, 9], "b": [5, 2, 10, 5], "c": [5, 5, 8, 8]}


def fit(boxes, *, move=None, links=True, active=("wing", "public_hall"), radius=5):
    ring = dict(polygon=dict(exterior=[[0, 0], [30, 0], [30, 30], [0, 30]]))
    p = dict(layout_site=dict(units="m", boundary=ring, buildable_areas=[ring]))
    g = dict(nodes={k: dict(group="wing" if k in "ab" else "public_hall") for k in boxes},
             relations=[])
    if links:
        g["relations"] = [
            dict(id="desk", a="b", b="c", type="window", roles=["patient"], level="must"),
            dict(id="entry", a="a", b="c", type="door", roles=["staff"], level="must"),
        ]
    sizes = {k: dict(area=3, short=1, cap=100, aspect=6) for k in boxes}

    def hold(m, r):
        for k, cell in (move or boxes).items():
            for v, x in zip(r[k], cell):
                m.add(v == round(x * 10))

    row = revise(p, g, sizes, dict(boxes=boxes, gates={}), [], .15, 1, radius, active, constrain=hold)
    return row, g


def test_interlocking_does_not_grant_access_or_change_the_window():
    row, g = fit(ELBOW)
    assert row["status"] == "OPTIMAL"
    assert row["boxes"] == ELBOW
    assert {(d["kind"], d["axis"], tuple(d["roles"])) for d in cuts(g, row)} == {
        ("window", 1, ("patient",)), ("door", 0, ("staff",)),
    }


@pytest.mark.parametrize("shift", [[4.9, 5, 8, 8], [5, 4.9, 8, 8]])
def test_cannot_penetrate_notch_when_moving_either_member(shift):
    moved = deepcopy(ELBOW)
    moved["c"] = shift
    row, _ = fit(ELBOW, move=moved, links=False)
    assert row["status"] == "INFEASIBLE"


def test_static_overlap_cannot_be_hidden_outside_active_set():
    row, _ = fit(ELBOW | {"c": [4.9, 5, 8, 8]}, active=(), links=False)
    assert row["status"] == "INFEASIBLE"


def test_same_group_overlap_is_rejected():
    row, _ = fit(ELBOW | {"b": [4.9, 2, 10, 5]}, links=False)
    assert row["status"] == "INFEASIBLE"


def test_contact_direction_and_minimum_width_survive_repair():
    for shift in ([5.1, 5, 8, 8], [5, 5, 6, 8]):
        row, _ = fit(ELBOW, move=ELBOW | {"c": shift}, radius=25)
        assert row["status"] == "INFEASIBLE"


def test_box_fast_path_and_corner_only_contact():
    simple = {"a": [2, 2, 5, 5], "c": [5, 5, 8, 8]}
    row, _ = fit(simple, links=False)
    assert row["status"] == "OPTIMAL"
    row, _ = fit(simple, links=False, move=simple | {"c": [4.9, 4.9, 8, 8]})
    assert row["status"] == "INFEASIBLE"


def test_fixed_partner_limits_horizon_and_still_blocks_penetration():
    row, _ = fit(ELBOW, links=False, radius=1, active=("public_hall",))
    assert row["status"] == "OPTIMAL"
    assert row["collision"]["interlocking"][0]["constrained"] == 2
    moved, _ = fit(ELBOW, links=False, radius=1, active=("public_hall",),
                   move=ELBOW | {"c": [4.9, 5, 8, 8]})
    assert moved["status"] == "INFEASIBLE"


def test_unreachable_members_are_pruned_and_box_path_stays_bounded():
    # A distant cell is not a collision candidate but its own minimum still applies.
    small, _ = fit(ELBOW | {"d": [16, 16, 18, 18]}, links=False, radius=1)
    assert small["status"] == "INFEASIBLE"
    distant = ELBOW | {"d": [16, 16, 19, 19]}
    trial, _ = fit(distant, links=False, radius=1)
    pair, = trial["collision"]["interlocking"]
    assert pair["possible"] == 4 and pair["constrained"] == 2
    assert trial["status"] == "OPTIMAL"
    flat, _ = fit({"a": [2, 2, 5, 5], "c": [5, 2, 8, 5]}, links=False)
    assert flat["collision"]["interlocking"] == [] and flat["status"] == "OPTIMAL"
