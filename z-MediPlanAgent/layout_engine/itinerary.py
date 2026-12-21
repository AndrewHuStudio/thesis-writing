"""Measured shortest paths between actual portals; no surrogate penalty in the length."""

from collections import defaultdict
from itertools import pairwise, combinations
import networkx as nx
from .routes import STAFF, guide, endpoint, length, port


def journeys(project, org, plan):
    doors = plan["doors"]
    gates = {d["b"][1:]: d for d in doors if d["kind"] == "entry"}

    def graph(staff):
        g = nx.Graph()
        ports = defaultdict(list)

        def edge(a, b, points, space):
            g.add_edge(a, b, cost=length(points), points=points, start=a, space=space)

        for i, d in enumerate(doors):
            k = d["kind"]
            a, b = d["a"], d["b"]
            at = d["point"]
            if k == "entry":
                edge(b, i, [at], a)
                ports[a].append(i)
            elif k == "window":
                if not staff:
                    ports[b].append(i)
                    edge(a, i, [at], b)
            elif not staff and (k in ("direct", "staff") or "staff" in (plan["kinds"][a], plan["kinds"][b])):
                continue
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
        graphs = [graph(False), graph(True)]
    except nx.NetworkXNoPath as exc:
        return [], [str(exc)]
    output, errors = [], []
    cache = {}
    for t in project["trips"]:
        entry = port(project, org, plan, t)
        staff = t["role"] in STAFF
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
                    outdoor=round(length(gate["path"]) * t["stops"].count("@"), 3),
                )
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound, KeyError) as exc:
            errors.append(f"{t['id']} {exc}")
    return output, errors
