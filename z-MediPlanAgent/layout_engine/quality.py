"""Expose plan structure in addition to mean lengths. Exterior contact is not daylight."""

from collections import Counter
from shapely import box, union_all, LineString
from statistics import mean
import networkx as nx


def network(plan):
    g = nx.Graph()
    g.add_nodes_from(k for k, v in plan["kinds"].items() if v != "room")
    g.add_edges_from((d["a"], d["b"]) for d in plan["doors"] if d["kind"] == "open")
    return g


def usage(project, plan, check):
    """Distinguish exposure from overlap, and full arrival from the indoor portion."""
    g = network(plan)
    routes = check["routes"]
    waiting = {k for k, r in project["rooms"].items() if r["kind"] == "hall"}
    groups = {role: [r for r in routes if r["role"] == role] for role in check["indoor"]}
    supply = groups.get("logistics", [])
    waste = groups.get("waste", [])
    same = set().union(*(set(r["cells"]) & set(g) for r in supply))
    lengths = {
        role: dict(
            n=len(trips),
            indoor_m=round(mean(t["indoor"] for t in trips), 2),
            outside_m=round(mean(t["outdoor"] for t in trips), 2),
            combined_m=round(mean(t["outdoor"] + t["indoor"] for t in trips), 2),
        )
        for role, trips in groups.items()
    }

    def path(t):
        pts = t["points"]
        return LineString(pts) if len(pts) > 1 else LineString()

    return dict(
        travel_by_task=lengths,
        crossing_waiting=[
            t["id"] for t in groups.get("staff", []) if set(t["cells"]) & waiting - set(t["stops"])
        ],
        waste_shares_circulation=[t["id"] for t in waste if set(t["cells"]) & same],
        waste_supply_pairs=len(supply) * len(waste),
        overlap_pairs_over_10cm=sum(
            path(a).intersection(path(b)).length > 0.1 for a in waste for b in supply
        ),
        incl_waiting_ratio=round(
            (check["traffic"] + sum(box(*plan["boxes"][k]).area for k in waiting)) / check["axis_area"], 5
        ),
    )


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
