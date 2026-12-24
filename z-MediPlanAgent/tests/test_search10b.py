import pytest
from ortools.sat.python import cp_model as cp
from layout_engine.branch_pool import conflicts, proposal, exchange, release
from layout_engine.floor_concept import structural_limits


def test_alternate_front_and_conflict_release():
    # Two admissible local layouts. The receiver can take only a 5m deep unit.
    def option(w, h):
        return dict(
            ports={"opening": "S"}, result=dict(status="verified", plan=dict(boxes={"r": [0, 0, w, h]}))
        )

    rows = [option(4, 6), option(6, 4)]

    def solve(ids):
        m = cp.CpModel()
        i = m.new_int_var(0, len(ids) - 1, "select")
        depth = m.new_int_var(1, 5, "clear depth")
        m.add_element(i, [rows[j]["result"]["plan"]["boxes"]["r"][3] for j in ids], depth)
        return cp.CpSolver().solve(m)

    assert solve([0]) == cp.INFEASIBLE
    assert solve(exchange(rows, [0], [0])) == cp.OPTIMAL
    g = dict(
        nodes={"room": dict(group="u"), "branch": dict(group="public"), "other": dict(group="b")},
        relations=[dict(type="door", level="must", a="room", b="branch")],
    )
    assert release(g, [dict(spaces=["room"])], {}) == {"u", "branch"}


def test_relaxed_proposal_keeps_court_and_rejects_wrong_side():
    court = dict(fronts=list("ABCD"), min=7.6, max=11)
    c = dict(
        form=dict(spec={}, bands=[["A", ["U"], 1, 1]], units=dict(U=["x"])),
        court=court,
        clear_span=[],
        pitch=8,
        orientation={"A": 0},
        min_length={"A": 8},
    )
    z = proposal(c, "screen")
    assert z["court"] == court
    m = cp.CpModel()
    r = {k: [m.new_int_var(0, 220, k) for i in range(4)] for k in court["fronts"]}
    for a, b, u, v in r.values():
        m.add(u >= a + 32)
        m.add(v >= b + 32)
    structural_limits(m, r, z)
    assert cp.CpSolver().solve(m) == cp.OPTIMAL
    assert conflicts(c, dict(A=[0, 0, 9, 4], x=[1, -4, 7, 0])) == ["side A U"]
    assert not conflicts(c, dict(A=[0, 0, 9, 4], x=[1, 4, 7, 8]))
