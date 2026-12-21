"""Rebuild selected designs offline from their published decisions, without model access.

The short records in the technical report are outputs of completed experiments.
Neither the engine nor any design agent imports, retrieves or selects from them.
"""

from collections import Counter
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
from statistics import mean

import networkx as nx
from shapely import box

from layout_engine import Conflict
from experiments.circulation.analysis import measure
from experiments.phase19.axis import axis_plan
from layout_engine.study import redesign_check
from layout_engine.validation import fingerprint
from .commission import project

REPORT = Path(__file__).resolve().parents[3] / "docs" / "phase1.9" / "README.md"
SEGMENTS = {
    "入口": "R029 H043 H044 H045 H046 H047 H048 H049 H050 R027 R028",
    "全科": "R001 R002 R003 R004 R005 R006 R007 R008 R009 R010 R011 R012 R013 R014",
    "儿科": "R015 R016 R017 R018 R019 R020 R021 R022 R023 R024 R025 R026",
    "药房": "R030 R031 R032 R033",
    "检验": "H036 H037 H038 H039 H040 H041 H042",
}


def relation(plan, rooms, segment):
    """Induce the one-hop interface graph. Anonymous hubs and identical clinical uses may permute."""
    ids = set(SEGMENTS[segment].split())
    graph = nx.Graph()

    def label(k):
        return rooms[k]["name"] if k in rooms else plan["kinds"].get(k, "external")

    for d in plan["doors"]:
        a, b = d["a"], d["b"]
        if a in ids or b in ids:
            graph.add_node(a, use=label(a))
            graph.add_node(b, use=label(b))
            graph.add_edge(a, b, kind=d["kind"])
    if not ids <= graph.nodes.keys():
        raise ValueError("Missing segment")
    return graph


def different(a, b, rooms):
    def same(x, y):
        return x == y

    return [
        k
        for k in SEGMENTS
        if not nx.is_isomorphic(
            relation(a, rooms, k), relation(b, rooms, k), node_match=same, edge_match=same
        )
    ]


def describe(p, v):
    r = v["check"]
    f = v["plan"]
    a = r["axis_area"]
    bounds = box(*[op(b[i] for b in f["boxes"].values()) for i, op in enumerate([min, min, max, max])])
    k = set(p["rooms"])
    assert len(k) == 52
    assert not r["errors"], r["errors"]
    assert [(t["id"], t["role"], t["stops"]) for t in r["routes"]] == [
        (t["id"], t["role"], t["stops"]) for t in p["trips"]
    ]
    assert len(r["routes"]) == 69
    hubwidths = {
        key: round(max(x2 - x, y2 - y), 1)
        for key, (x, y, x2, y2) in f["boxes"].items()
        if f["kinds"][key] == "public"
    }
    return dict(
        net=r["net"],
        total=round(a, 2),
        gross=r["footprint"],
        traffic=r["traffic_ratio"],
        fill=round(a / bounds.area, 4),
        gates=len(f["entries"]),
        openings=dict(Counter(d["kind"] for d in f["doors"])),
        longest=max(hubwidths.values()),
        flows={
            role: [
                d["count"],
                d["mean"],
                round(mean(t["outdoor"] for t in r["routes"] if t["role"] == role), 2),
            ]
            for role, d in r["indoor"].items()
        },
        issues=r["issues"],
    )


def build(x, previous=None):
    p = project()
    assert fingerprint(p) == x["source"]
    for k, area in x["increases"].items():
        assert p["rooms"][k]["area"] <= area <= p["rooms"][k]["cap"]
        p["rooms"][k]["area"] = area
    o = x["organization"]
    group = o["first"] if previous else None
    f = axis_plan(p, o, previous=previous, editable=group, **x["control"])
    if previous:
        assert redesign_check(p, previous, f, group) == x["moved"]
    check = measure(p, o, f)
    assert fingerprint(check) == x["assessment"], (x["label"], "measurement mismatch", check["plan_id"])
    return dict(plan=f, check=check, problem=p, intent=o, record=x)


def refined(v):
    """Apply the final approach rule to a frozen drawing without changing its evidence."""
    from layout_engine.openings import resolve_exterior

    p = v["problem"]
    plan = resolve_exterior(p, deepcopy(v["plan"]))
    check = measure(p, v["intent"], plan)
    assert not check["errors"], check["errors"]
    assert check["indoor"] == v["check"]["indoor"]
    return v | dict(plan=plan, check=check)


def factor(v):
    """Change only the service of an external approach. Same schedule, routes and Layout controls."""
    p, o, x = v["problem"], v["intent"], v["record"]
    entries = o["entries"].copy()
    if "儿科" in entries:
        del entries["儿科"]
    else:
        entries["儿科"] = "B2" if o["main"] != "B2" else "B1"
    new = o | dict(entries=entries)
    f = axis_plan(p, new, **x["control"])
    check = measure(p, new, f)
    return dict(plan=f, check=check, problem=p, intent=new, record=x)


def waste_factor(v, anchor):
    from experiments.phase19.axis import solve

    p = v["problem"]
    o = v["intent"] | {"waste": anchor}
    f = solve(p, o, **v["record"]["control"])
    assert f["boxes"] == v["plan"]["boxes"]
    check = measure(p, o, f)
    assert not check["errors"]
    return dict(plan=f, check=check, problem=p, intent=o, record=v["record"])


def interface_test(v, pair):
    """Append exactly one hard relation and regenerate with the recorded sizing controls."""
    p = v["problem"]
    o = v["intent"] | dict(direct=[*v["intent"]["direct"], list(pair)])
    f = axis_plan(p, o, **v["record"]["control"])
    return v | dict(plan=f, intent=o, check=measure(p, o, f))


def handover(v):
    """A diagnostic outside the 69 commissioned trips. No re-optimisation."""
    from experiments.circulation.routes import walks

    trip = dict(id="extra", role="staff", stops=["R031", "R030"])
    routes, errors = walks(v["problem"] | dict(trips=[trip]), v["intent"], v["plan"])
    assert not errors, errors
    return routes[0]


def verify(rows):
    cases = {}
    for x in rows:
        parent = cases[x["base"]]["plan"] if "base" in x else None
        v = cases[x["label"]] = build(x, parent)
        print(x["label"], describe(v["problem"], v))
        current = describe(v["problem"], refined(v))
        print("exterior after correction", {k: row[2] for k, row in current["flows"].items()})
    base = [k for k, v in cases.items() if "base" not in v["record"]]
    for a, b in combinations(base, 2):
        diff = different(cases[a]["plan"], cases[b]["plan"], cases[a]["problem"]["rooms"])
        assert set(diff) == set(SEGMENTS), (a, b, diff)
        print(a, b, diff)
    return cases


def inputs():
    text = REPORT.read_text(encoding="utf8")
    code = text.split("<!-- replay -->")[1].split(chr(96) * 3 + "json")[1].split(chr(96) * 3)[0]
    return json.loads(code)


if __name__ == "__main__":
    data = verify(inputs())
    for label, v in data.items():
        if label == "B10":
            for key in ("B1", "B2", "B3"):
                alt = waste_factor(v, key)
                print(label, key, describe(v["problem"], alt))
        if "base" not in v["record"]:
            print(label, "R031 to R030 (extra)", handover(v)["indoor"])
        if label in ("B07", "B08"):
            for condition in ("entry", ("R030", "R031"), ("R029", "H048")):
                try:
                    alt = factor(v) if condition == "entry" else interface_test(v, condition)
                    print(
                        label,
                        condition,
                        describe(v["problem"], alt)["flows"]["patient"],
                        alt["check"]["indoor"]["patient"]["maximum"],
                    )
                except Conflict as exc:
                    print(label, condition, "infeasible", exc)
