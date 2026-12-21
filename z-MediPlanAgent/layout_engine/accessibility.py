"""Boolean access via built openings. No trip distances, weights or routing scores."""

from itertools import pairwise
import networkx as nx
from .site import clinical_group


def connections(plan, staff):
    graph = nx.Graph()
    for d in plan["doors"]:
        a, b, kind = d["a"], d["b"], d["kind"]
        if kind == "window":
            if staff:
                continue
        elif not staff and (kind in ("direct", "staff") or "staff" in
                            (plan["kinds"].get(a), plan["kinds"].get(b))):
            continue
        graph.add_edge(a, b)
    return graph


def entrance(project, org, plan, trip):
    if trip["role"] in {"staff", "logistics", "waste"}:
        return "@waste" if trip["role"] == "waste" else "@staff"
    for k in trip["stops"]:
        room = project["rooms"].get(k)
        if room and room["kind"] == "consultation":
            service = room["service"]
            if org["entries"].get(service, org["main"]) != org["main"]:
                return "@split:" + clinical_group(project, plan["parts"], service)
    return "@main"


def connectivity(project, org, plan):
    graphs = {staff: connections(plan, staff) for staff in (False, True)}
    circulation = {k for k, v in plan["kinds"].items() if v != "room"}
    errors = []
    for trip in project["trips"]:
        gate = entrance(project, org, plan, trip)
        graph = graphs[gate in ("@staff", "@waste")]
        stops = [gate if k == "@" else k for k in trip["stops"]]
        for a, b in pairwise(stops):
            # Treatment rooms and service windows are endpoints only.
            allowed = graph.subgraph(circulation | {a, b})
            if a not in allowed or b not in allowed or not nx.has_path(allowed, a, b):
                errors.append(f"unreachable {trip['id']} {a} {b}")
                break
    return errors
