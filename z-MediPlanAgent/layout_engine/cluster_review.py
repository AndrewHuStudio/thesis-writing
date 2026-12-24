"""Independent review of actual openings, separate from geometry generation."""

import networkx as nx
from .accessibility import connections
from .clinical_access import ROLE_SETS


def review(p, o, plan, errors):
    public = {k for k, v in plan["groups"].items() if v == "public" and k not in p["rooms"]}
    graph = connections(plan, "patient")
    if not public or not public.issubset(graph) or not nx.is_connected(graph.subgraph(public)):
        errors.append("public network depends on a clinical unit")
    for u in o["units"]:
        entry = plan["ports"][u["services"][0]]
        if entry not in graph or not public.intersection(graph[entry]):
            errors.append("missing unit entrance " + entry)
        if u["distribution"] == "shared_foyer" and not entry.startswith("$junction:"):
            errors.append("missing distribution hall " + entry)
        for k in u["front"]:
            if plan["access"][k] != entry:
                errors.append("missing front relation " + k)
    direct = {frozenset([d["a"], d["b"]]): d for d in plan["doors"] if d["kind"] == "direct"}
    relaxed = check_requirements(p, o, plan, errors, direct, graph)
    realized = set(direct)
    for d in plan["doors"]:
        if d["kind"] in {"public", "open"}:
            ids = [
                "FOY" if k == "$hall" else "SPINE" if k.startswith("$street") else k
                for k in (d["a"], d["b"])
            ]
            realized.add(frozenset(ids))
    return dict(
        relaxed=relaxed,
        adopted=[
            [e["a"], e["b"]]
            for e in o["review"]
            if e["action"] == "adopt" and frozenset([e["a"], e["b"]]) in realized
        ],
        public_nodes=len(public),
        units=len(o["units"]),
    )


def check_requirements(p, o, plan, errors, direct=None, graph=None):
    if direct is None:
        direct = {frozenset([d["a"], d["b"]]): d for d in plan["doors"] if d["kind"] == "direct"}
    if graph is None:
        graph = connections(plan, "patient")
    relaxed = []
    for e in o["care"].get("requirements", []):
        a, b, mode = e["a"], e["b"], e["mode"]
        pair = frozenset([a, b])
        if mode == "serves":
            service = p["rooms"][a]["service"]
            entry = plan["ports"][service] if "units" in o else plan["access"][a]
            ok = True
            for user in e["users"]:
                access = graph if user == "patient" else connections(plan, user)
                nodes = {k for k in access if k.startswith(("$clinic:", "$junction:"))}
                if "units" not in o:
                    nodes = {k for k in access if k not in p["rooms"] and not k.startswith("@")}
                inside = access.subgraph(nodes)
                reached = nx.node_connected_component(inside, entry) if entry in inside else set()
                ok &= all(k in access and bool(reached.intersection(access[k])) for k in (a, b))
        elif mode == "separate":
            ok = pair not in direct
        else:
            roles = set(direct[pair]["roles"]) if pair in direct else set()
            ok = roles == set(ROLE_SETS[mode]) and set(e["users"]) <= roles
        if not ok:
            if e["level"] == "must":
                errors.append(f"unrealized {mode} {a} {b}")
            else:
                relaxed.append(e)
    return relaxed


def structure(plan):
    """Count openings to distinct public nodes. Exterior portals are reported separately."""
    graph = connections(plan, "patient")
    public = {k for k, v in plan["groups"].items() if v == "public"}
    local = {k for k in graph if k.startswith(("$clinic:", "$junction:"))}
    lanes = {k for k in local if k.startswith("$clinic:")}
    cross = 0
    for part in nx.connected_components(graph.subgraph(local)):
        neighbors = set().union(*(set(graph[k]) & public for k in part))
        if len(neighbors) > 1:
            cross += len(part & lanes)
    axes = set()
    for k in lanes:
        l, b, r, t = plan["boxes"][k]
        axes.add("x" if r - l >= t - b else "y")
    return dict(
        clinical_corridors=len(lanes),
        through_corridors=cross,
        axes=sorted(axes),
        foyers=len(local - lanes),
        units=len(set(plan["ports"].values())),
    )
