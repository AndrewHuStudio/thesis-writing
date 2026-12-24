"""Offer local bounds and interface faces. Keep only real occupied cells in the result."""

from math import ceil, sqrt
from .traffic import OPENINGS
from .orthogonal import embed


def split(g):
    groups = {}
    for k, v in g["nodes"].items():
        groups.setdefault(v["group"], []).append(k)
    return groups


def local(g, sizes, keys, faces):
    nodes = {k: g["nodes"][k] for k in keys}
    edges = []
    for e in g["relations"]:
        a, b = e["a"], e["b"]
        if a in nodes and b in nodes:
            # Cross-room service can run via an external distributor. Check it on the whole graph.
            if e["type"] == "reachable" and e["id"].startswith("service/"):
                continue
            edges.append(e)
        elif (a in nodes or b in nodes) and e["type"] in OPENINGS and e["level"] == "must":
            room, other = (a, b) if a in nodes else (b, a)
            edges.append(
                e | dict(type="interface", a=room, b="@" + other.lstrip("@"), face=faces[e["id"]])
            )
    for i, e in enumerate(edges):
        if e.get("face", False) is None:
            edges[i] = {k: v for k, v in e.items() if k != "face"}
    rooms = {k: sizes[k] | dict(area=sizes[k]["area"] + 0.55) for k in nodes}
    return g | dict(nodes=nodes, relations=edges), rooms


def proposal(g, sizes, unit, stretch=1, second="E", bound=None, budget=0.16, **options):
    keys = split(g)[unit]
    ports = {}
    faces = {}
    for e in g["relations"]:
        a, b = e["a"], e["b"]
        if (a in keys) != (b in keys) and e["type"] in OPENINGS and e["level"] == "must":
            other = a if b in keys else b
            ports[e["id"]] = faces.setdefault(other, e.get("face", "W" if not ports else second))
    sub, r = local(g, sizes, keys, ports)
    length = sqrt(sum(v["area"] for v in r.values()))
    if not bound:
        bound = [ceil(length * 1.32 * stretch), ceil(length * 1.32 / stretch)]
    site = dict(size=bound, envelope=True, **options)
    row = embed(sub, r, site, budget=budget, attempts=5)
    if row["status"] == "verified":
        ports = {k: row["check"]["faces"][k] for k in ports}
    return dict(unit=unit, graph=sub, rooms=r, site=site, ports=ports, result=row)
