"""Rebuild role-specific walks from openings, never infer a walk from touching walls."""

from itertools import pairwise
from math import dist
import networkx as nx
from shapely import LineString, box, union_all
from layout_engine.site import clinical_group

STAFF = {"staff", "waste", "logistics"}


def centre(rect):
    x, y, u, v = rect
    return [round((x + u) / 2, 4), round((y + v) / 2, 4)]


def length(points):
    return sum(dist(a, b) for a, b in pairwise(points))


def port(project, org, plan, trip):
    role = trip["role"]
    if role in STAFF:
        return plan.get("disposal", {}).get(trip["id"], "waste") if role == "waste" else "staff"
    for k in trip["stops"]:
        room = project["rooms"].get(k)
        if room and room["kind"] == "consultation":
            service = room["service"]
            if org["entries"].get(service, org["main"]) != org["main"]:
                return "split:" + clinical_group(project, plan["parts"], service)
    return "main"


def endpoint(plan, cell):
    x, y = centre(plan["boxes"][cell])
    for dx, dy in [(0, 0), (-0.5, 0), (0.5, 0), (0, 0.5), (0, -0.5)]:
        if all(max(abs(x + dx - px), abs(y + dy - py)) > 0.24 for px, py in plan["columns"]):
            return [x + dx, y + dy]
    raise nx.NetworkXNoPath("blocked stop " + cell)


def guide(plan, space, a, b):
    """Connect two points inside a rectangular cell. Route around structural posts."""
    if a == b:
        return [a]
    x, y, u, v = plan["boxes"][space]
    columns = [
        (px, py) for px, py in plan["columns"] if x - 0.2 <= px <= u + 0.2 and y - 0.2 <= py <= v + 0.2
    ]
    if not columns:
        return [a, b]
    obstacles = union_all([box(px - 0.21, py - 0.21, px + 0.21, py + 0.21) for px, py in columns])

    def free(p, q):
        return not obstacles.intersects(LineString([p, q]))

    if free(a, b):
        return [a, b]
    nodes = [tuple(a), tuple(b)]
    for px, py in columns:
        nodes.extend(
            (px + dx, py + dy)
            for dx in (-0.44, 0.44)
            for dy in (-0.44, 0.44)
            if x + 0.1 <= px + dx <= u - 0.1 and y + 0.1 <= py + dy <= v - 0.1
        )
    g = nx.Graph()
    for i, p in enumerate(nodes):
        for q in nodes[i + 1 :]:
            if free(p, q):
                g.add_edge(p, q, w=dist(p, q))
    return [list(p) for p in nx.shortest_path(g, *nodes[:2], weight="w")]


def walks(project, org, plan):
    if plan.get("assembly"):
        from .itinerary import journeys

        return journeys(project, org, plan)
    kinds = plan["kinds"]
    graphs = {staff: nx.Graph() for staff in [True, False]}
    gates = {}
    for i, d in enumerate(plan["doors"]):
        a, b = d["a"], d["b"]
        if d["kind"] == "entry":
            gates[b[1:]] = d
        if d["kind"] == "direct":
            continue  # Private through-doors are not shortcuts for routine routes.
        for staff, graph in graphs.items():
            if staff and d["kind"] == "window":
                continue
            if not staff and (d["kind"] == "staff" or "staff" in (kinds.get(a), kinds.get(b))):
                continue
            pa, pb = centre(plan["boxes"][a]), centre(plan["boxes"].get(b, d["point"] * 2))
            cost = dist(pa, d["point"]) + dist(pb, d["point"])
            if staff and "public" in (kinds.get(a), kinds.get(b)):
                cost += 8
            graph.add_edge(a, b, index=i, cost=cost)
    fails, results = [], []
    cache = {}
    for trip in project["trips"]:
        entry = port(project, org, plan, trip)
        is_staff = trip["role"] in STAFF
        stops = [k if k != "@" else "@" + entry for k in trip["stops"]]
        path, seq, ids = [], [], []
        try:
            gate = gates[entry]
            for start, end in pairwise(stops):
                key = (is_staff, start, end)
                if key not in cache:
                    graph = nx.subgraph_view(
                        graphs[is_staff],
                        filter_node=lambda k: (
                            k in (start, end) or kinds.get(k) in ("staff", "public", "cross")
                        ),
                    )
                    cache[key] = nx.shortest_path(graph, start, end, weight="cost")
                cells = cache[key]
                indices = [graphs[is_staff][a][b]["index"] for a, b in pairwise(cells)]
                ids.extend(indices)
                seq.extend(cells if not seq else cells[1:])
                for i, cell in enumerate(cells):
                    if cell.startswith("@"):
                        continue

                    def stop(j):
                        d = plan["doors"][indices[j]]
                        return d["point"] if d["kind"] == "window" else endpoint(plan, cell)

                    a = plan["doors"][indices[i - 1]]["point"] if i else stop(0)
                    b = plan["doors"][indices[i]]["point"] if i + 1 < len(cells) else stop(-1)
                    trail = guide(plan, cell, a, b)
                    path.extend(trail[1:] if path and trail[0] == path[-1] else trail)
            outdoor = length(gate["path"]) * trip["stops"].count("@")
            results.append(
                dict(
                    **trip,
                    entry=gate["anchor"],
                    port=entry,
                    cells=seq,
                    doors=ids,
                    points=path,
                    indoor=round(length(path), 3),
                    outdoor=round(outdoor, 3),
                )
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound, KeyError) as exc:
            fails.append(f"{trip['id']} {entry} disconnected: {exc}")
    return results, fails
