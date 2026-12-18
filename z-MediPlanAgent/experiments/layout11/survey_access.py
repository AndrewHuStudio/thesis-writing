"""Describe public routes in the reviewed 05-A graph. Missing edges are unknown."""

from collections import Counter

import networkx as nx

PUBLIC = {"hall", "corridor", "vestibule", "entrance"}
WORK = {"office", "staff_support", "nurse_station", "service_work_area", "medication_preparation"}
AUX = {"storage", "equipment_room", "auxiliary_room", "toilet", "patient_preparation"}
CLINICAL = {"treatment", "consultation", "examination", "laboratory", "imaging", "observation"}


def waiting_labels(parts):
    """Concordance for a descriptive count on reviewed, original hall labels only."""
    # These are the observed strings for waiting in the original annotation languages.
    # Exclude exterior and pharmacy-only queues. Save matched IDs and names for review.
    tokens = ("候诊", "等候", "等待", "待合", "waiting", "warten", "attente")
    exclusions = ("Outdoor Waiting", "候药等候区（北）", "候药等候区（南）", "药房候诊区 300")
    return {
        r["id"]: r["name"]
        for r in parts
        if r["type"] == "hall"
        and r["name"] not in exclusions
        and any(t in r["name"].casefold() for t in tokens)
    }


def public_axis(lanes, centrality):
    """One reproducible diameter path on the largest public component."""
    if not lanes:
        return {"path": [], "side_components": 0, "branch_nodes": 0}
    main = min(nx.connected_components(lanes), key=lambda g: (-len(g), min(g)))
    network = nx.Graph()
    network.add_nodes_from(sorted(main))
    network.add_edges_from(sorted(tuple(sorted(e)) for e in lanes.subgraph(main).edges()))
    routes = (
        route for k, paths in nx.all_pairs_shortest_path(network) for j, route in paths.items() if k <= j
    )
    spine = min(routes, key=lambda path: (-len(path), -sum(centrality[j] for j in path), path))
    return {
        "path": spine,
        "main_nodes": len(main),
        "side_components": nx.number_connected_components(network.subgraph(main - set(spine))),
        "branch_nodes": sum(network.degree(j) >= 3 for j in spine),
    }


def network(graph, types, rooms, waiting):
    public = {k for k, kind in types.items() if kind in PUBLIC}
    clinics = {k for k in rooms if types[k] == "consultation"}
    lanes = graph.subgraph(sorted(public))
    distances = (
        nx.multi_source_dijkstra_path_length(lanes, sorted(waiting), weight=None) if waiting else {}
    )
    hops = {
        k: min((distances[p] + 1 for p in graph[k] if p in distances), default=None)
        for k in sorted(clinics)
    }
    modes = {}
    for k in sorted(clinics):
        neighbours = set(graph[k])
        connections = {
            "waiting": neighbours & waiting,
            "other_hall": {j for j in neighbours - waiting if types[j] == "hall"},
            "circulation": {j for j in neighbours if types[j] in PUBLIC - {"hall"}},
            "room": neighbours & (rooms - public),
            "other": neighbours - rooms - public,
        }
        modes[k] = [t for t, nodes in connections.items() if nodes]
    centrality = nx.betweenness_centrality(lanes)
    articulation = set(nx.articulation_points(lanes))
    nodes = []
    for k in sorted(public):
        direct = set(graph[k])
        # Neighbourhoods may overlap. Never traverse another clinic to reach a waiting area.
        neighbours = set(lanes[k]) | {k}
        local = {r for j in neighbours for r in graph[j] if r not in public}
        local_types = Counter(types[j] for j in local)
        nodes.append(
            {
                "id": k,
                "type": types[k],
                "public_links": sorted(lanes[k]),
                "cut_vertex": k in articulation,
                "betweenness": round(centrality[k], 6),
                "rooms": len(direct & rooms),
                "clinics": len(direct & clinics),
                "near_clinic": len(local & clinics),
                "near_waiting": len(neighbours & waiting),
                "near_work": sum(local_types[t] for t in WORK),
                "near_support": sum(local_types[t] for t in AUX),
                "near_clinical": sum(local_types[t] for t in CLINICAL),
            }
        )
    return {
        "public_nodes": nodes,
        "axis": public_axis(lanes, centrality),
        "public_edges": lanes.size(),
        "components": nx.number_connected_components(lanes),
        "branches": sum(d >= 3 for _, d in lanes.degree()),
        "independent_cycles": lanes.size() - len(lanes) + nx.number_connected_components(lanes),
        "max_served": max((p["rooms"] for p in nodes), default=0),
        "waiting_hops": hops,
        "consultation_modes": modes,
        "room_room_edges": graph.subgraph(rooms - public).size(),
        "work_clinic_links": sum(bool(set(graph[i]) & clinics) for i, t in types.items() if t in WORK),
    }
