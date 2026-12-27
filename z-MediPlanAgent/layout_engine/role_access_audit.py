"""Physical verification of the design-before role/anchor obligations.

Reads only measured, verified opening-network levels. A service window is a
terminal, never a patient doorway.
"""
import networkx as nx


def flow_errors(contract, graph, verified):
    """Rebuild paths from admissible cuts only. A controlled path cannot borrow a public segment."""
    if not contract.get("flow_requirements"):
        return []
    errors=[]
    edges=[e for e in graph["relations"] if e["id"] in verified and e["type"] in {"open","door","interface"}]
    nodes=graph["nodes"]
    for row in contract.get("flow_requirements",[]):
        a,b,role=row["origin"],row["destination"],row["role"]
        via={k for k,n in nodes.items() if n.get("transit") and
             (n["kind"]=="traffic" or role=="patient" and n["kind"]=="waiting")}
        if row["controlled"]:
            via={k for k in via if nodes[k].get("traffic_role")==role}
        net=nx.Graph()
        net.add_nodes_from([a,b])
        for e in edges:
            if role not in e["roles"]:continue
            if role=="staff" and {"logistics","waste"} & set(e["roles"]):continue
            if row["controlled"] and (role=="staff" and e["roles"]!=["staff"] or
                                      e["type"]=="interface" and e["entrance_role"]!=role):
                continue
            net.add_edge(e["a"],e["b"])
        if not nx.has_path(net.subgraph(via|{a,b}),a,b):
            errors.append(f"unserved {role} {a} {b} controlled={row['controlled']}")
    return errors


def preflight_errors(project, graph):
    from .traffic_review import distances
    from .building_review import staff_access, itineraries
    from .traffic import ROLES, OPENINGS

    doors=[e | dict(kind=e["type"]) for e in graph["relations"] if e["type"] in OPENINGS and e["level"]=="must"]
    transit={k for k,n in graph["nodes"].items() if n.get("transit")}
    check=dict(verified=[d["id"] for d in doors],levels={},access={})
    for role in ROLES:
        net=nx.Graph()
        net.add_edges_from((d["a"],d["b"]) for d in doors if d["kind"]!="window" and role in d["roles"])
        check["access"][role]=list(net.edges)
        for gate in net:
            if gate.startswith("@"):
                check["levels"][role+gate]=distances(net,gate,transit)
    plan=dict(doors=doors)
    errors=role_errors(project,graph,plan,check)
    staff_access(graph,check,errors)
    itineraries(project,graph,plan,check,errors)
    return errors


def role_errors(project, graph, plan, measurement):
    contract=project.get("source_contract")
    if not contract:return []
    errors=flow_errors(contract,graph,set(measurement["verified"]))
    levels=measurement["levels"]
    physical={e["b"][1:]:e for e in graph["relations"]if e["type"]=="interface"}
    if set(physical)!=set(contract["entrances"]):
        errors.append("physical entrance identifier set")
    for gate,entry in contract["entrances"].items():
        if gate in physical and physical[gate].get("entrance_role")!=entry["role"]:
            errors.append("entrance role mismatch "+gate)
        if graph.get("explicit_passages") and gate in physical:
            shared=gate in contract["circulation"].get("shared_staff_gates",[])
            if bool(physical[gate].get("staff_arrival"))!=shared:
                errors.append("unverified staff arrival "+gate)
    windows=[d for d in plan["doors"]if d["kind"]=="window"and d["id"]in measurement["verified"]and "patient"in d["roles"]]
    patient_reach={}
    for gate,entry in contract["entrances"].items():
        if entry["role"]=="patient":patient_reach[gate]=set(levels.get("patient@"+gate,{}))
    for k,row in contract["destination_obligations"].items():
        for role in row["roles"]:
            allowed=row["anchor_ids"].get(role,[])
            if not any(k in levels.get(role+"@"+gate,{})for gate in allowed):
                errors.append(f"role {role} cannot reach {k} from commissioned entrance")
        if row["patient_service_window"]:
            if not any(d["b"]==k and any(d["a"]in reached for reached in patient_reach.values())for d in windows):
                errors.append("required patient service window inaccessible "+k)
        if "patient"not in row["roles"] and any(k in reached for reached in patient_reach.values()):
            errors.append("patient access to controlled destination "+k)
    for gate,entry in contract["entrances"].items():
        if entry["role"]!="patient" or not entry.get("groups"):continue
        scoped=[k for group in entry["groups"]for k in contract["groups"][group]if "patient"in contract["destination_obligations"][k]["roles"]]
        absent=set(scoped)-patient_reach.get(gate,set())
        errors.extend(f"dedicated entry {gate} cannot reach {k}" for k in sorted(absent))
    return errors
