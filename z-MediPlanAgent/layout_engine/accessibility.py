"""Boolean access via built openings. No trip distances, weights or routing scores."""

from itertools import pairwise
import networkx as nx
from .site import clinical_group


def allowed(plan, d, user):
    if "roles" in d:
        return user in d["roles"]
    if d["kind"] == "window":
        return user == "patient"
    return user != "patient" or (
        d["kind"] not in ("direct", "staff")
        and all(plan["kinds"].get(k) != "staff" for k in (d["a"], d["b"]))
    )


def connections(plan, staff):
    user = ("staff" if staff else "patient") if isinstance(staff, bool) else staff
    graph = nx.Graph()
    for d in plan["doors"]:
        if allowed(plan, d, user):
            graph.add_edge(d["a"], d["b"])
    return graph


def entrance(project, org, plan, trip):
    if project.get("campus"):
        return "@" + trip["gate"]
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
    from .clinical_access import role

    graphs = {role(t["role"]): None for t in project["trips"]}
    graphs = {k: connections(plan, k) for k in graphs}
    circulation = {k for k, v in plan["kinds"].items() if v != "room"}
    errors = []
    for trip in project["trips"]:
        gate = entrance(project, org, plan, trip)
        graph = graphs[role(trip["role"])]
        stops = [gate if k == "@" else k for k in trip["stops"]]
        for a, b in pairwise(stops):
            # Treatment rooms and service windows are endpoints only.
            allowed = graph.subgraph(circulation | {a, b})
            if a not in allowed or b not in allowed or not nx.has_path(allowed, a, b):
                errors.append(f"unreachable {trip['id']} {a} {b}")
                break
    return errors
