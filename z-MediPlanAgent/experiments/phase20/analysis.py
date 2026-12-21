"""Paired definitions for comparing fixed drawings, not a design score."""

from itertools import combinations
from statistics import mean
import networkx as nx
from shapely import LineString, box, union_all
from layout_engine.structure import profile, network
from experiments.circulation.quality import usage
from experiments.circulation.itinerary import journeys
from layout_engine.openings import resolve_exterior
from layout_engine.validation import fingerprint
from experiments.circulation.analysis import exterior_waste, measure
from layout_engine import solve
from experiments.phase19.replay import inputs, build, project
from experiments.phase19.records import read
from .archive import HOME, frozen


def original(label):
    case = HOME / label
    data = read(case / "original.json")
    import sqlite3
    from tools.group_brief import BRIEF, STUDY

    with sqlite3.connect((case / "original.sqlite3").resolve().as_uri() + "?mode=ro", uri=True) as db:
        import json

        state = {
            k: json.loads(d)
            for k, d in db.execute("select key,value from project_state where key not like '_core%'")
        }
    f = data["floor"]
    assert state["floor_layout"] == f and not state.get("floor_review_report")
    assert state["project"] == project()
    brief = state[BRIEF]
    p = brief["problem"]
    d = f["delivery"]
    trial = state[STUDY]["trials"][d["candidate"] - 1]
    assert not trial["errors"] and f["plan"] == trial["plan"]
    assert fingerprint(data["check"]) == d["assessment_sha256"]
    return dict(
        label=label,
        problem=p,
        intent=f["intent"],
        check=data["check"],
        plan=f["plan"],
        record=dict(
            label=label,
            intent=f["intent"],
            seats=brief["waiting"],
            changes={
                k: r["area"]
                for k, r in p["rooms"].items()
                if r["area"] != state["project"]["rooms"][k]["area"]
            },
            control=trial["control"],
            assessment=d["assessment_sha256"],
            facts=frozen(label),
        ),
    )


def reconstruct(row):
    p = project()
    for k, a in row["changes"].items():
        assert p["rooms"][k]["area"] <= a <= p["rooms"][k]["cap"]
        p["rooms"][k]["area"] = a
    o = row["intent"]
    f = solve(p, o, **row["control"])
    q = measure(p, o, f)
    assert fingerprint(q) == row["assessment"]
    return dict(label=row["label"], problem=p, intent=o, plan=f, check=q, record=row)


def compare(v):
    from copy import deepcopy

    p, o, q = v["problem"], v["intent"], v["check"]
    f = resolve_exterior(p, deepcopy(v["plan"]))
    t, errors = journeys(p, o, f)
    assert not errors and not q["errors"], errors
    assert [(x["id"], x["role"], x["stops"]) for x in t] == [
        (x["id"], x["role"], x["stops"]) for x in project()["trips"]
    ]
    assert len(t) == 69 and len(p["rooms"]) == 52
    for k, r in p["rooms"].items():
        assert project_area(k) <= q["clear"][k] + 0.001 <= r["cap"] + 0.002
    g = network(f)
    rooms = p["rooms"]
    consult = [k for k, r in rooms.items() if r["kind"] == "consultation"]
    posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in f["columns"]])
    wall = union_all([box(*r) for r in f["boxes"].values()])
    exposed = [k for k in consult if box(*f["boxes"][k]).boundary.intersection(wall.boundary).length >= 1.5]
    minimum = min(posts.distance(LineString(z["points"])) for z in t)
    assert minimum > 0

    def by(role):
        return [z for z in t if z["role"] == role]

    stats = usage(p, f, q | dict(routes=t))
    types = {k: {d["kind"] for d in f["doors"] if k in (d["a"], d["b"])} for k in rooms}
    extra, err = journeys(p | dict(trips=[dict(id="extra", role="staff", stops=["R031", "R030"])]), o, f)
    assert not err
    return dict(
        profile=profile(f),
        inclusive=stats["incl_waiting_ratio"],
        gates=exterior_waste(f),
        area=q["footprint"],
        traffic=q["traffic_ratio"],
        net=q["net"],
        edges=len(g.edges),
        nodes=len(g),
        degree=sorted(dict(g.degree).values()),
        branch=sum(d > 2 for k, d in g.degree),
        two=sum({"public", "staff"} <= s for s in types.values()),
        two_clinic=sum({"public", "staff"} <= types[k] for k in consult),
        exposed=len(exposed),
        clearance=round(minimum, 3),
        handover=extra[0]["indoor"],
        clean=stats["waste_shares_circulation"],
        common_pairs=stats["overlap_pairs_over_10cm"],
        staff_wait=len(stats["crossing_waiting"]),
        flows={
            role: [round(mean(t[k] for t in by(role)), 2) for k in ("indoor", "outdoor")]
            for role in q["indoor"]
        },
        mean69=round(mean(z["indoor"] for z in t), 2),
        distance69=round(sum(z["indoor"] for z in t), 2),
    )


ORIGINAL = project()


def project_area(k):
    return ORIGINAL["rooms"][k]["area"]


def all_cases(rows=None):
    old = [build(x) | dict(label=x["label"]) for x in inputs()[:3]]
    if rows is None:
        rows = read(HOME / "freeze.json")["files"]
        new = [original(k) for k in rows]
    else:
        new = [reconstruct(x) for x in rows]
    for a, b in combinations(new, 2):
        assert not nx.is_isomorphic(network(a["plan"]), network(b["plan"])), (a["label"], b["label"])
    return old + new


if __name__ == "__main__":
    for v in all_cases():
        d = compare(v)
        del d["profile"]
        print(v["label"], d)
