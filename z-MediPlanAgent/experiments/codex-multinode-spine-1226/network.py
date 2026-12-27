"""Pre-layout staff distribution on the actual clinical contact components."""
from collections import defaultdict
from math import ceil, sqrt
from itertools import combinations
import networkx as nx

from layout_engine.floor_concept import compile_mass
from layout_engine.floor_policy import member_floor, axis_limit
from layout_engine.clinical_routes import clinical_witness
from layout_engine.partitioned_floor import region_contract
from layout_engine.validation import fingerprint
from layout_engine.receiver_fronts import max_span
from layout_engine.site import domain, anchors
from prior import penalty


def components(p, d):
    g, sizes, c = (d[k] for k in ("graph","sizes","concept"))
    _, _, units = compile_mass(g, sizes, c)
    contract = region_contract(g, units, merge_shared_receivers=False)
    gate, = [e for e in g["relations"] if e["type"]=="interface"
             and e.get("entrance_role", e["b"][1:]) == "staff"]
    root = gate["a"]
    edge = {e["id"]:e for e in g["relations"]}
    rooms = p["rooms"]
    rows = []
    for r in contract["regions"]:
        ids = sorted(q["id"] for q in r["ports"] if q["receiver"] == root
                     and q["kind"] == "door" and edge[q["id"]]["roles"] == ["staff"]
                     and edge[q["id"]]["source"] == "topology")
        if not ids:
            continue
        public = sorted(set(r["receivers"]) & set(c["hierarchy"]))
        ordered = [k for k in r["members"] if k in rooms]
        area = sum(member_floor(sizes[k]) for k in r["members"]) / 100
        clinical = sum("clinical_route" in e and e["b"] in r["members"] for e in g["relations"])
        rows.append(dict(ports=ids, region=r["id"], public=public, rooms=ordered,
                         services=sorted({rooms[k]["service"] for k in ordered}),
                         clinical=clinical, landing_m=sum(2*(ceil(5*edge[k].get("width",1.1))+3)/10 for k in ids),
                         # A soft frontage estimate only, replaced by actual cell runs.
                         load_m=round(max(1.8*len(ids), sqrt(area)),2)))
    return root, rows, contract


def propose(p, d):
    root, rows, contract = components(p,d)
    g, s, c = d["graph"], d["sizes"], d["concept"]
    pitch = c["pitch"]
    hall = next(k for k, rank in c["hierarchy"].items() if rank == 0)
    # Group by actual public catchment. Adjacent groups share a work node if
    # their predicted frontage and receiving side demand warrant the merge.
    keys = sorted(range(len(rows)), key=lambda i: (hall not in rows[i]["public"],
                  not rows[i]["clinical"], rows[i]["public"], -rows[i]["load_m"], rows[i]["ports"]))
    if len(keys) < 2:
        raise ValueError("No independent staff recipients to distribute")
    spec = s[root]
    width = ceil(10*(spec["short"]+.36)-1e-7)/10
    x,y,u,v = domain(p).bounds
    span = min(max_span(spec)/10, max(u-x,v-y)-.48)
    min_axis = sum(member_floor(a) for a in s.values())/100
    public = nx.Graph()
    public.add_nodes_from(c["hierarchy"])
    for e in g["relations"]:
        if e["a"] in public and e["b"] in public and e["type"] in ("open","door"):
            public.add_edge(e["a"],e["b"])
    distances = dict(nx.all_pairs_shortest_path_length(public))
    def distance(a,b):
        return min((distances[i].get(j,len(public)) for i in a for j in b),default=1)
    loads = lambda batch: sum(rows[i]["load_m"] for i in batch)
    sectors = lambda batch: sorted({k for i in batch for k in rows[i]["public"]})
    choices = []
    parts = [[i] for i in keys]
    # Agglomeration yields a variable node count, with no prescribed shape.
    while len(parts) > 1:
        order = sorted(range(len(parts)), key=lambda j: (distance([hall],sectors(parts[j])), j))
        links = []
        degrees = [0]*len(parts)
        for j, child in enumerate(order[1:],1):
            parent = min(order[:j], key=lambda k: (
                distance(sectors(parts[k]), sectors(parts[child])) + .65*degrees[k],
                loads(parts[k]), k))
            links.append([parent,child])
            degrees[parent] += 1
            degrees[child] += 1
        lengths = [max(width,(spec["area"]+1)/(width-.2)+.2,
                   loads(batch)/2 + 1.5*degrees[j]) for j,batch in enumerate(parts)]
        prior = penalty(list(map(len,parts)),lengths,[width]*len(parts),degrees)
        pressure = sum(max(0,L-min(span,3*pitch)) for L in lengths)/pitch
        conflicts = sum(max(0,sum(bool(rows[i]["clinical"]) and a in rows[i]["public"]
                                  for i in batch)-2) for batch in parts for a in sectors(batch))
        debt = max(0, min_axis + width*sum(lengths) - axis_limit(p)/100)
        score = prior + .17*len(parts) + pressure + conflicts + debt/pitch**2
        choices.append(dict(score=round(score,6), training=round(prior,6),parts=parts,
                            length_estimate_m=[round(L,2) for L in lengths], links=links,
                            root_index=order[0], pressure=pressure, common_face_risk=conflicts))
        def cost(pair):
            a,b = (parts[i] for i in pair)
            together = a+b
            return (distance(sectors(a),sectors(b)) + loads(together)/(2*pitch)
                    + max(0,len(together)-2)*.45, min(a), min(b))
        a,b = min(combinations(range(len(parts)),2), key=cost)
        parts = [batch if i!=a else batch+parts[b] for i,batch in enumerate(parts) if i!=b]
    selected = min(choices,key=lambda q:q["score"])
    labels = [root if i==selected["root_index"] else f"{root}_branch{i+1}"
              for i in range(len(selected["parts"]))]
    nodes = {k:[eid for j in batch for eid in rows[j]["ports"]]
             for k,batch in zip(labels,selected["parts"])}
    return dict(schema="staff-network/1",source=fingerprint(g), root=root, nodes=nodes,
                groups=rows, connections=[[labels[a],labels[b]] for a,b in selected["links"]],
                pitch=pitch, site_bounds=[x,y,u,v], anchors=anchors(p), public=sorted(public),
                skeleton=contract["skeleton"], comparisons=choices, selected=selected,
                intent="Whole clinical components, mobile linked staff receivers; no historical coordinates")


def expand(d, net):
    old = d["graph"]
    if net["source"] != fingerprint(old):
        raise ValueError("wrong source graph")
    root = net["root"]
    nodes, sizes, edges = dict(old["nodes"]), dict(d["sizes"]), []
    destinations = {}
    for k, ids in net["nodes"].items():
        if k != root:
            if k in nodes:
                raise ValueError(k)
            nodes[k] = nodes[root] | dict(name="医护工作通道 "+k)
            sizes[k] = dict(sizes[root])
        for eid in ids:
            if eid in destinations:
                raise ValueError("duplicate landing "+eid)
            destinations[eid] = k
    for e in old["relations"]:
        if e["id"] in destinations:
            if e["type"] != "door" or e["roles"] != ["staff"] or e["source"]!="topology":
                raise ValueError("unassignable landing")
            key, = [side for side in ("a","b") if e[side] == root]
            e = e | {key:destinations.pop(e["id"])}
        edges.append(e)
    if destinations:
        raise ValueError("unknown work port")
    for a,b in net["connections"]:
        edges.append(dict(id=f"staff-link/{a}/{b}",a=a,b=b,type="open",width=sizes[root]["short"],
                          level="must",roles=["staff"],source="topology",basis="医护干路连续净开口"))
    g = old | dict(nodes=nodes,relations=edges)
    mass, _, _ = compile_mass(g,sizes,d["concept"])
    if any(not clinical_witness(g,e) for e in edges if "clinical_route" in e and e["level"]=="must"):
        raise ValueError("lost clinical access")
    out = d | dict(graph=g,sizes=sizes,staff_network=net)
    if "compile_receipt" in d:
        out["compile_receipt"] = d["compile_receipt"] | dict(graph_sha256=fingerprint(g),
            all_nodes=len(nodes),relations=len(edges),mass_nodes=len(mass["nodes"]),
            original_graph=fingerprint(old), network=fingerprint(net))
    return out
