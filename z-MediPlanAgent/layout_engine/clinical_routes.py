"""Trace a department decision using only walkable, authorized cuts."""
import networkx as nx


def clinical_witness(graph, relation, verified=None):
    """Mandatory graph preflight or actual review. Never transit a functional room."""
    nodes = graph["nodes"]
    office, clinic = relation["a"], relation["b"]
    decision = relation["clinical_route"]
    wait = decision["waiting"]
    work, public, common = nx.Graph(), nx.Graph(), nx.Graph()
    admission = nx.Graph()
    shared_gates = []
    gates = {"staff": [], "patient": []}
    transport = set()
    for e in graph["relations"]:
        if e["type"] not in {"door", "open", "interface"}:
            continue
        admitted = e["level"] == "must" if verified is None else e["id"] in verified
        if not admitted:
            continue
        a, b = e["a"], e["b"]
        users = set(e["roles"])
        if e["type"] == "interface":
            gate = b[1:]
            role = e.get("entrance_role", "patient" if gate == "main" else gate)
            if role in gates and role in users:
                gates[role].append(b)
            if role=="patient" and e.get("staff_arrival") and "staff" in users:
                shared_gates.append(b)
        if "staff" in users and not {"waste","logistics"} & users:
            admission.add_edge(a,b)
        if {"waste","logistics"} & users:
            transport.update((a,b))
        if "patient" in users:
            public.add_edge(a, b)
        if users == {"patient","staff"}:
            common.add_edge(a, b)
        if users == {"staff"}:
            work.add_edge(a, b)
    if office in public or wait not in public or clinic not in public or transport & {office, wait, clinic}:
        return None
    corridors = {k for k, n in nodes.items() if n.get("transit") and n["kind"] == "traffic"} - transport
    controlled = {k for k in corridors if k not in public and nodes[k]["group"] != "public"}

    def walk(net, a, b, via):
        try:
            return nx.shortest_path(net.subgraph(via | {a, b}), a, b)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None

    arrivals = [path for gate in gates["staff"] if (path := walk(work, gate, office, controlled))]
    arrivals.extend(path for gate in shared_gates if (path := walk(admission, gate, office, corridors)))
    patients = [path for gate in gates["patient"] if (path := walk(public, gate, wait, corridors))]
    if not arrivals or not patients:
        return None
    arrivals_at={e["a"] for e in graph["relations"] if e["type"]=="interface"}
    shared = sorted(k for k in set(public[clinic]) & set(public[wait]) & corridors
                    if nodes[k]["group"] == nodes[clinic]["group"] or
                    (graph.get("explicit_passages") and k not in arrivals_at and nodes[k].get("traffic_role")=="patient"))
    arrival = dict(arrival=arrivals[0], patient_arrival=patients[0])
    if decision["mode"] == "shared":
        # The last leg intentionally shares only the assigned consultation distributor.
        for hub in shared:
            path = walk(work, office, hub, controlled)
            if path and common.has_edge(hub, clinic):
                return dict(**arrival, staff=path+[clinic], patient=[wait,hub,clinic])
    elif decision["mode"] == "independent":
        path = walk(work, office, clinic, controlled)
        if path and (public.has_edge(wait, clinic) or shared):
            patient = [wait, clinic] if public.has_edge(wait, clinic) else [wait, shared[0], clinic]
            return dict(**arrival, staff=path, patient=patient)
    return None
