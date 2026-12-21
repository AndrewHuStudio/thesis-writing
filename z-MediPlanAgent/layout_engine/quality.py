"""Expose plan structure in addition to mean lengths. Exterior contact is not daylight."""

from collections import Counter
from shapely import box, union_all
import networkx as nx


def network(plan):
    g = nx.Graph()
    g.add_nodes_from(k for k, v in plan["kinds"].items() if v != "room")
    g.add_edges_from((d["a"], d["b"]) for d in plan["doors"] if d["kind"] == "open")
    return g


def profile(plan):
    g = network(plan)
    b = {k: box(*r) for k, r in plan["boxes"].items()}
    shell = union_all(list(b.values()))
    exterior = {k for k in plan["access"] if b[k].boundary.intersection(shell.boundary).length >= 1.5}
    doors = Counter(
        k
        for d in plan["doors"]
        if d["kind"] not in ("window", "open")
        for k in (d["a"], d["b"])
        if k in plan["access"]
    )
    return dict(
        outline_fill=round(shell.area / shell.envelope.area, 3),
        exposed_rooms=len(exterior),
        rooms_checked=len(plan["access"]),
        openings_per_room={str(k): v for k, v in Counter(doors.values()).items()},
        shared_links=[[a, b] for a, b in g.edges],
        dead_ends=[k for k, d in g.degree if d == 1],
        enclosed_rooms=sorted(plan["access"].keys() - exterior),
    )
