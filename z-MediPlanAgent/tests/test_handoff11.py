import pytest
from core.tools import ToolError
from tools.organization11 import routes, rank, receipt
from layout_engine.handoff11 import protected, reserve
from ortools.sat.python import cp_model


def test_same_owners_different_circulation():
    c = dict(public=[dict(id=x) for x in "ABC"], back=[], structure=dict(routes=["AB", "BC"], returns=[]))
    assert routes(c)[0] == [["A", "B"], ["B", "C"]]
    c["structure"]["routes"] = ["AB", "AC", "BC"]
    assert len(routes(c)[0]) == 3
    c["structure"]["routes"] = ["AB", "AC", "AW"]
    with pytest.raises(ToolError):
        routes(c)


def test_frequency_can_change_winner_but_never_resurrect_veto():
    b = dict(
        prediction=dict(candidates=[dict(from_id="A", to_id=k, logit=v) for k, v in zip("BCD", [0.1, 3, 7])])
    )
    cfg = dict(limit=1, scoring=True)
    i = dict(
        building=dict(structure=cfg),
        review=[
            dict(id=f"P{n}", a="A", b=k, logit=v, action="prefer" if n < 3 else "reject", reason="fixture")
            for n, (k, v) in enumerate(zip("BCD", [0.1, 3, 7]), 1)
        ],
    )
    i["ranked"] = rank(i, b)
    assert [x["disposition"] for x in receipt(i)] == ["reserve", "selected", "reject"]
    cfg["scoring"] = False
    assert rank(i, b)[0]["id"] == "P1"


@pytest.mark.parametrize("use", ["forecourt", "protected", "recess", "unprogrammed"])
def test_front_reserve_survives_solver_and_measurement(use):
    e = dict(node="H", side=0, use=use, depth=0 if use == "unprogrammed" else 3)
    c = dict(exterior_uses=[e], reserve_domain=dict(exterior=[[0, 0], [25, 0], [25, 25], [0, 25]]))
    b = dict(H=[6, 4, 12, 9], unit=[2, 5, 4, 8])
    m = cp_model.CpModel()
    r = {k: [m.new_constant(x * 10) for x in row] for k, row in b.items()}
    reserve(m, r, c)
    assert (cp_model.CpSolver().solve(m) == cp_model.INFEASIBLE) == (use != "unprogrammed")
    assert bool(list(protected(c, dict(boxes=b)))) == (use != "unprogrammed")


@pytest.mark.parametrize("use", ["forecourt", "recess", "protected", "unprogrammed"])
def test_published_use_controls_arrival_recovery(monkeypatch, use):
    from layout_engine import arrival10b as engine
    from shapely import box

    monkeypatch.setattr(engine, "domain", lambda p: box(-5, -5, 25, 25))
    row = dict(
        plan=dict(
            boxes=dict(H=[6, 0, 11, 12], N=[0, 12, 9, 20], S=[0, 0, 6, 6]),
            doors=[dict(a="H", b="@main", axis=0, point=[6, 9])],
            courts=[],
        ),
        check=dict(
            enclosure=dict(other_recesses=[dict(condition="entry", bounds=[0, 6, 6, 12], area_m2=36)])
        ),
        intent=dict(
            concept=dict(
                exterior_uses=[dict(node="H", side=0, use=use, depth=0 if use == "unprogrammed" else 3)]
            )
        ),
    )
    assert bool(engine.recess({}, row, designation="unprogrammed")) == (use == "unprogrammed")
