"""Legacy route comparison with shared geometric primitives."""
from itertools import pairwise
from math import dist
import networkx as nx
from layout_engine.journeys import STAFF, centre, port, length, endpoint, guide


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
