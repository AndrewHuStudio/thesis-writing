"""Rebuild role-specific walks from openings, never infer a walk from touching walls."""

from itertools import pairwise, combinations
from collections import defaultdict
from math import dist
import networkx as nx
from shapely import LineString, box, union_all
from .site import clinical_group

STAFF = {"staff", "waste", "logistics"}


def centre(rect):
    x, y, u, v = rect
    return [round((x + u) / 2, 4), round((y + v) / 2, 4)]


def length(points):
    return sum(dist(a, b) for a, b in pairwise(points))


def port(project, org, plan, trip):
    if project.get("campus"):
        return trip["gate"]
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


def journeys(project, org, plan):
    from .accessibility import allowed
    from .clinical_access import role

    doors = plan["doors"]
    gates = {d["b"][1:]: d for d in doors if d["kind"] == "entry"}

    def graph(user):
        g = nx.Graph()
        ports = defaultdict(list)

        def edge(a, b, points, space):
            g.add_edge(a, b, cost=length(points), points=points, start=a, space=space)

        for i, d in enumerate(doors):
            if not allowed(plan, d, user):
                continue
            k = d["kind"]
            a, b = d["a"], d["b"]
            at = d["point"]
            if k == "entry":
                edge(b, i, [at], a)
                ports[a].append(i)
            elif k == "window":
                ports[b].append(i)
                edge(a, i, [at], b)
            else:
                ports[a].append(i)
                ports[b].append(i)
        for cell, ids in ports.items():
            if plan["kinds"][cell] != "room":
                for a, b in combinations(ids, 2):
                    edge(a, b, guide(plan, cell, doors[a]["point"], doors[b]["point"]), cell)
            if cell in project["rooms"]:
                for i in ids:
                    edge(cell, i, guide(plan, cell, endpoint(plan, cell), doors[i]["point"]), cell)
        return g

    try:
        graphs = {k: graph(k) for k in sorted({role(t["role"]) for t in project["trips"]})}
    except nx.NetworkXNoPath as exc:
        return [], [str(exc)]
    output, errors = [], []
    cache = {}
    for t in project["trips"]:
        entry = port(project, org, plan, t)
        staff = role(t["role"])
        stops = ["@" + entry if k == "@" else k for k in t["stops"]]
        points, cells, ids = [], [], []
        g = graphs[staff]
        try:
            for a, b in pairwise(stops):
                key = staff, a, b
                if key not in cache:
                    live = nx.subgraph_view(g, filter_node=lambda k: isinstance(k, int) or k in (a, b))
                    cache[key] = nx.shortest_path(live, a, b, weight="cost")
                nodes = cache[key]
                ids.extend(i for i in nodes if isinstance(i, int))
                cells.append(a)
                for start, end in pairwise(nodes):
                    link = g[start][end]
                    via = link["space"]
                    if via != cells[-1]:
                        cells.append(via)
                    ps = link["points"]
                    if link["start"] != start:
                        ps = ps[::-1]
                    points.extend(ps[1:] if points and ps[0] == points[-1] else ps)
            cells.append(stops[-1])
            gate = gates[entry]
            output.append(
                dict(
                    **t,
                    entry=gate["anchor"],
                    port=entry,
                    cells=cells,
                    doors=ids,
                    points=points,
                    indoor=round(length(points), 3),
                    **(
                        {}
                        if project.get("campus")
                        else {"outdoor": round(length(gate["path"]) * t["stops"].count("@"), 3)}
                    ),
                )
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound, KeyError) as exc:
            errors.append(f"{t['id']} {exc}")
    return output, errors
