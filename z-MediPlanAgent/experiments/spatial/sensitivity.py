"""Separate entrance sensitivity and legacy regrouping probes outside A/B/C."""

from .probe import concept, CONTROL
from .compare import evaluate
from .sites import ROOT, frozen
from layout_engine.structure import network
import networkx as nx
import json


def different(a, b):
    """Ignore orientation and naming. Preserve branching, cycles and service assignment."""

    def graph(row):
        plan = row["plan"]
        g = network(plan)
        for k in g:
            g.nodes[k]["serves"] = tuple(sorted(x for x, h in plan["access"].items() if h == k))
            g.nodes[k]["entries"] = tuple(
                sorted(d["anchor"] for d in plan["doors"] if d["kind"] == "entry" and d["a"] == k)
            )
        for k in list(g):
            if not any(g.nodes[k].values()) and g.degree(k) == 2:
                u, v = g[k]
                if not g.has_edge(u, v):
                    g.remove_node(k)
                    g.add_edge(u, v)
        return g

    return not nx.is_isomorphic(graph(a), graph(b), node_match=lambda x, y: x == y)


def attempt(size):
    p = frozen(size)
    if size == "M":
        return [evaluate(p, concept(p, True) | dict(main=k), CONTROL | dict(clearance=3)) for k in "AB"]
    o = concept(p, True)
    legacy = {
        k: o[k]
        for k in ("main", "staff", "waste", "first", "groups", "entries", "secondary", "direct", "near")
    }
    for g in legacy["groups"]:
        h = g["hubs"][0]
        if h["name"] == "public" and size == "S":
            h["rooms"] = ["R", "P"]
            g["hubs"].append(dict(name="foyer", rooms=["N", "Q", "U"]))
        if size == "L" and h["name"].startswith("W"):
            h["rooms"].append(h["name"])
            h["name"] = "passage" + h["name"]
    rest = [g["name"] for g in legacy["groups"] if g["name"] != "public"]
    return [
        evaluate(
            p,
            legacy,
            dict(
                order=["public", *rest[i:], *rest[:i]],
                breadth=50,
                link=3,
                pitch=7.5,
                weight=2,
                depth=4.5 + i * 0.5,
            ),
        )
        for i in range(3)
    ]


if __name__ == "__main__":
    for size in "MSL":
        file = ROOT / (size + "-sensitivity.json")
        if file.exists():
            raise FileExistsError(file)
        rows = attempt(size)
        file.write_text(json.dumps(rows, ensure_ascii=False), "utf8")
        print(
            size,
            [(t["errors"][:1], t.get("usage", {}).get("journeys", {}).get("patient")) for t in rows],
            flush=True,
        )
