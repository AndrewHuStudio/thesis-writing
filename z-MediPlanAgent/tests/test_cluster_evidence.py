"""December 23 controls, exclusively for reproducing the historical counterexamples."""

import pytest
from experiments.campus.run import frozen
from tools.clinical import conditions, interfaces
from layout_engine.cluster import alternatives, compose
from layout_engine.department import shapes
from layout_engine.accessibility import connections
from layout_engine.openings import common
from layout_engine.validation import measure, geometry_id
from layout_engine.packing import Conflict


def case():
    p = frozen("M")
    care = conditions(p, [], "capacity") | {"version": 5}
    links = [
        dict(a=a, b=b, mode=mode)
        for mode, spec in [
            ("patient", "B01-B02 C01-C02 D01-D02 H01-H02"),
            ("work", "B08-B02 B08-B07 J03-J02"),
            ("supply", "J04-J03"),
            ("work", "K05-K02 K05-K06 U01-U04"),
            ("disposal", "W04-W05"),
            ("supply", "W01-W02"),
            ("work", "H06-H04"),
            ("patient", "Z01-Z06"),
        ]
        for a, b in (pair.split("-") for pair in spec.split())
    ]
    units = [
        dict(
            services=[s],
            front=["A01", "A03"] if s == "A" else [] if s in "WYZ" else [s + "01"],
            distribution="flexible",
        )
        for s in "ABCDEGHJKUWYZ"
    ]
    o = dict(
        units=units,
        groups=[],
        review=[dict(a="Z01", b="Z06", action="adopt")],
        to=dict(staff="U", logistics="W", waste="W"),
        main="main",
        staff="staff",
        logistics="logistics",
        waste="waste",
        **interfaces(p, care, links, ["A03", "A04", "J02"]),
    )
    return p, o, dict(streets=1, gap=6, pitch=8, branch=3.2, street=4.0)


def test_two_frontages_same_integer_bucket_only_one_fits():
    p, o, c = case()
    o["units"][4]["distribution"] = "shared_foyer"
    options = alternatives(p, o, c)

    def dims(row):
        return row["width"], row["height"]

    raw = shapes(p | dict(care=o["care"]), ["E"], 32, ["E01"], "fork")
    assert (181, 188) in map(dims, options[4])
    assert (185, 180) not in map(dims, options[4])
    with pytest.raises(Conflict, match="INFEASIBLE"):
        compose(p, o, c, options)
    options[4].append(next(row for row in raw if dims(row) == (185, 180)))
    plan = compose(p, o, c, options)
    assert not measure(p, o, plan)["errors"]


def test_same_path_is_neither_separation_nor_proof_of_waiting_distribution():
    p, o, c = case()
    o["care"]["requirements"] = [
        dict(a="B01", b="B02", mode="serves", users=["patient"], level="must"),
        dict(a="A01", b="A02", mode="separate", users=["patient"], level="prefer"),
    ]
    plan = compose(p, o, c, alternatives(p, o, c))
    result = measure(p, o, plan)
    assert not result["errors"] and not result["relations"]["relaxed"]
    assert result["relations"]["adopted"] == [["Z01", "Z06"]]
    g = connections(plan, "patient")
    assert g.has_edge("B01", "B02")
    assert set(g[plan["access"]["B01"]]) >= {"B02", "B03", "B04", "B05", "B06"}
    assert not g.has_edge("A01", "A02")
    assert plan["access"]["A01"] == plan["access"]["A02"]
    assert common(plan["boxes"]["A01"], plan["boxes"]["A02"])
    assert geometry_id(plan) == geometry_id(
        compose(p, o, c, alternatives(p, o, c | dict(rotate_units=True)))
    )
