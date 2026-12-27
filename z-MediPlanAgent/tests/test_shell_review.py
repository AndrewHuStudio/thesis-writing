"""A smaller void cannot buy a gross overrun or occupation of a reserved strip."""
from ortools.sat.python import cp_model as cp
from layout_engine.floor_observation import balance, improvement
from layout_engine.floor_policy import axis_limit, shell_debt


def bay(bottom, *, protected=False):
    plan = dict(reference_pitch=8, doors=[], boxes={
        "left": [0, 0, 4, 8], "right": [5, 0, 9, 8], "bridge": [4, bottom, 5, 8],
    })
    c = dict(exterior_uses=[dict(node="left", side=2, use="recess", depth=.6)] if protected else [],
             reserve_domain=dict(exterior=[[-2,-2],[11,-2],[11,12],[-2,12]]))
    return balance(dict(gross=[20, 75]), c, plan)


def test_deeper_fill_reduces_gap_but_breaks_gross():
    before, after = bay(6), bay(0)
    assert before["unassigned_m2"] == 6 and after["unassigned_m2"] == 0
    assert before["shell_m2"] < 75 < after["shell_m2"]
    assert improvement(before, after) == "gross"


def test_compatible_legal_repair_and_real_wall_projection():
    first, better = bay(6), bay(5)
    assert better["pose"] != first["pose"]
    assert improvement(first, better) == "improved"
    assert first["wall_m2"] > 0 and first["shell_m2"] == round(66 + first["wall_m2"], 3)
    m = cp.CpModel()
    area = m.new_int_var(6600, 7200, "axis dm2")
    p = dict(gross=[20, 75])
    debt = shell_debt(m, area, p, first)
    m.minimize(1000 * debt - area)
    solver = cp.CpSolver()
    assert solver.solve(m) == cp.OPTIMAL
    assert solver.value(area) == axis_limit(p, first)
    assert solver.value(debt) == 0


def test_protected_use_not_a_credit_and_may_not_be_filled():
    # A separate arrival apron at the west face, wholly within the parcel.
    c = dict(exterior_uses=[dict(node="hall", side=0, use="forecourt", depth=1.6)],
             reserve_domain=dict(exterior=[[0,0],[14,0],[14,14],[0,14]]))
    def pose(x):
        plan = dict(reference_pitch=8, doors=[], boxes={
            "hall": [4,3,9,9], "below": [1,0,9,3], "above": [1,9,9,12], "other": [x,3,x+1,9],
        })
        return balance(dict(gross=[10, 200]), c, plan)
    old, new = pose(1), pose(3)
    assert old["protected_gap_m2"] == 12 and old["unexplained_m2"] == 0
    assert old["shell_m2"] > old["axis_m2"] and old["unassigned_m2"] == 12
    assert improvement(old, new) == "outdoor"


def test_gross_already_failed_must_not_deteriorate():
    assert improvement(bay(2), bay(0)) == "gross"


def test_partial_sweep_reaches_next_stage_without_publishing(monkeypatch):
    from layout_engine import form_lines, concept_grid, floor_observation

    def row(bottom):
        return dict(errors=["enclosure"], gaps=[dict(spaces=["bridge"])],
                    plan=dict(boxes={"bridge": [4, bottom, 5, 8]}), score=bay(bottom))

    old, good, worse = row(6), row(5), row(0)
    outputs = iter([good, worse])
    monkeypatch.setattr(form_lines, "sweep", lambda *args: dict(status="OPTIMAL", position=next(outputs)["plan"]))
    monkeypatch.setattr(concept_grid, "review_with_grid", lambda *args: good if args[3] is good["plan"] else worse)
    monkeypatch.setattr(floor_observation, "measured", lambda p, g, c, r: r["score"])
    trace = []
    best = form_lines.adjust(
        dict(commission09=True, rooms=["bridge"]), {}, {}, dict(frontage=dict(main="bridge"), pitch=8),
        old["plan"], old, 1, trace, axes=(1, 0), radius=20, budget=.01, scope="joint walls",
    )
    assert best is good and best["errors"] == ["enclosure"]
    assert [item["decision"] for item in trace] == ["improved", "gross"]
    assert [item["accepted"] for item in trace] == [True, False]


def test_conditional_wall_target_never_rules_out_a_valid_floor():
    from layout_engine.coordination_graph import reservation_search

    m = cp.CpModel()
    cells = m.new_int_var(6700, 7200, "axis")
    m.add(cells >= 7100)
    solver, status, phases = reservation_search(m, .25, 1, 1, preferred=cells <= 7000)
    assert status == cp.OPTIMAL and solver.value(cells) >= 7100
    assert [phase["status"] for phase in phases] == ["INFEASIBLE", "OPTIMAL"]
    assert [phase["projected"] for phase in phases] == [True, False]
    assert phases[1]["limit"] <= .25 - phases[0]["deterministic"] + 1e-8
    solver, status, phases = reservation_search(m, .25, 1, 1, preferred=cells <= 7105)
    assert status == cp.OPTIMAL and solver.value(cells) <= 7105
    assert len(phases) == 1 and phases[0]["projected"]
    assert not m.has_objective() and len(m.proto.constraints) == 1
