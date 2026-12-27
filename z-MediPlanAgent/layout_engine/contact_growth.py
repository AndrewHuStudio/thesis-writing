"""Implicit separations between receivers, used only to generate a same-run hint."""
from collections import defaultdict
from itertools import combinations, product
from math import ceil

import networkx as nx

from .receiver_fronts import max_span


def propagate(model, regions, sizes, fronts, neighbours):
    """Expose consequences of the hard wall equations to SAT before metric search."""
    edges = {}
    incident = defaultdict(list)
    for e, choices, _, width in fronts.openings:
        a, b = e["a"], e["b"]
        flags = {i: flag for flag, _, _, i in choices}
        edges[a,b] = [flags[i] if i in flags else model.new_constant(0) for i in range(4)]
        for flag, u, v, i in choices:
            margin = 2 * (ceil(width/2) + 3)
            incident[u,i].append((flag,v,margin))
            incident[v,(i+2)%4].append((flag,u,margin))
    for k, r in regions.items():
        for j in (0,1):
            model.add_linear_constraint(r[j+2]-r[j], ceil(10*sizes[k]["short"]-1e-7)+2, max_span(sizes[k]))
    for (a,i), links in incident.items():
        j = 1-i%2
        for flag, b, w in links:
            model.add(regions[a][j]+w <= regions[b][j+2]).only_enforce_if(flag)
            model.add(regions[b][j]+w <= regions[a][j+2]).only_enforce_if(flag)

    def face(a,b,d):
        return edges[a,b][d] if (a,b) in edges else edges[b,a][(d+2)%4]

    # Three rectangles with positive mutual contact form a T junction.
    # Walking the cycle, two normals oppose and the third is perpendicular.
    for cycle in nx.enumerate_all_cliques(nx.Graph(list(edges))):
        if len(cycle) < 3:
            continue
        if len(cycle) > 3:
            break
        a,b,c = cycle
        for i,j in product(range(4),repeat=2):
            clause = [~face(a,b,i), ~face(b,c,j)]
            if i != j:
                remaining = ((i+1)%4,(i+3)%4) if i%2 == j%2 else ((i+2)%4,(j+2)%4)
                clause.extend(face(c,a,d) for d in remaining)
            model.add_bool_or(clause)

    # An opening identifies a unique separating side. A non-contact pair
    # can be separated on both axes, so record the exact inequalities.
    order = {}
    for a,b in combinations(regions,2):
        if (a,b) in edges or (b,a) in edges:
            sides = [face(a,b,d) for d in range(4)]
        else:
            sides = []
            for i in range(4):
                flag = model.new_bool_var("relative")
                x,y = (a,b) if i>1 else (b,a)
                j = i%2
                model.add(regions[x][j+2] <= regions[y][j]).only_enforce_if(flag)
                model.add(regions[x][j+2] > regions[y][j]).only_enforce_if(~flag)
                sides.append(flag)
            model.add_bool_or(sides)
        order[a,b] = sides
        order[b,a] = sides[2:] + sides[:2]
    for a,b in combinations(regions,2):
        for c in regions:
            if c in (a,b) or (c not in neighbours[a] and c not in neighbours[b]):
                continue
            for i in range(4):
                chain = [~order[a,c][i], ~order[c,b][i]]
                model.add_bool_or(chain + [order[a,b][i]])
                if (a,b) in edges or (b,a) in edges:
                    model.add_bool_or(chain)
                if c in neighbours[a] and c in neighbours[b]:
                    # Two neighbours on one wall must be separated along it.
                    model.add_bool_or([~order[c,a][i], ~order[c,b][i],
                                       order[a,b][(i+1)%4], order[a,b][(i+3)%4]])


def suggest(p, g, working, sizes, concept, guards, seed, budget, trace):
    """Reduce the current contact graph, then restore the competing wall loads.

    Only hints leave this function. Neither a reduced infeasibility nor a
    successful metric projection decides the feasibility of the floor.
    """
    from .coordination_graph import coordinate
    from .edge_refit import revise
    from .floor_concept import owner
    from .floor_policy import wall_load
    from .skeleton_seed import connected_seeds
    from .traffic import OPENINGS

    graph = nx.Graph((e["a"],e["b"]) for e in g["relations"]
                     if e["level"] == "must" and e["type"] in OPENINGS | {"wall"})
    graph.add_nodes_from(g["nodes"])
    core = {k for k in g["nodes"] if graph.degree(k) > 1 or any(u.startswith("@") for u in graph[k])}
    core.update(p["traffic_design"]["nodes"])
    for key in ("clear_span", "retained_spans", "orientation"):
        core.update(concept.get(key, ()))
    trace.update(receivers=sorted(core), steps=[], deterministic=0, budget=budget, seed=seed,
                 scope="same-run hint only, never a floor feasibility decision")
    if not core or core == set(g["nodes"]):
        return {}
    pitch = concept["pitch"]

    def project(keys, limit, **kwargs):
        sub = working | dict(nodes={k:v for k,v in working["nodes"].items() if k in keys},
                             relations=[e for e in working["relations"] if e["a"] in keys and
                                        (e["b"] in keys or e["type"] == "interface")])
        q = coordinate(p,sub,sizes,{},budget=limit,seed=seed,exact=True,report_time=True,
                       constrain=guards,initial_pitch=pitch,**kwargs)
        trace["deterministic"] += q["deterministic"]
        return q

    q = project(core, budget, receiver_network=graph)
    relations = [e["id"] for e in g["relations"] if e["level"] == "must"
                 and e["type"] in OPENINGS | {"wall"} and e["a"] in core
                 and (e["b"] in core or e["type"] == "interface")]
    trace["network"] = dict(status=q["status"], deterministic=q["deterministic"], relations=relations)
    if "state" not in q:
        return {}
    stalled = set()
    quota = None
    hints = q["state"]
    while trace["deterministic"] < budget:
        base = q["state"]
        singles = {owner(g,k):k for k in g["nodes"] if k not in base}
        hints, detail = connected_seeds(p,g,{},base,singletons=singles,sizes=sizes,max_groups=len(singles))
        missing = [singles[u] for u in detail["remaining"]]
        trace["unplaced"] = missing
        if not missing:
            break
        # Re-estimate pressure after every reflow. Keep a witness to the
        # contested segment in the next projection, never its previous pose.
        pressure = defaultdict(int)
        for k in missing:
            for u in graph[k]:
                pressure[u] += 1
        pool = [k for k in missing if k not in stalled and graph[k]]
        if not pool:
            break
        quota = quota or budget / len(missing)
        key = max(pool, key=lambda k:pressure[next(iter(graph[k]))])
        keys = set(base) | {key}
        trial = project(keys, min(quota,budget-trace["deterministic"]),
                        hint={k:v for k,v in hints.items() if k in keys})
        step = dict(witness=key, loads=dict(pressure), status=trial["status"],
                    deterministic=trial["deterministic"], cells=len(keys))
        trace["steps"].append(step)
        if "state" in trial:
            step["moved"] = [k for k in base if base[k] != trial["state"][k]]
            q = trial
            hints = trial["state"]
            stalled.clear()
        else:
            stalled.add(key)

    left = budget - trace["deterministic"]
    if left > 0 and hints.keys() == g["nodes"].keys():
        # Jointly repair site approaches and area before full unconstrained
        # re-entry. A seed for a wall-only neighbour need not support a door.
        boxes = {k:[x/10 for x in r] for k,r in hints.items()}
        base = dict(boxes=boxes,gates=q["gates"],state=hints)
        target = dict(pose="contact_hint",wall_m2=wall_load(boxes)/100)
        fit = revise(p,g,sizes,base,[],left,seed,round(10*pitch),
                     {owner(g,k) for k in g["nodes"]},pitch,constrain=guards,target=target)
        trace["deterministic"] += fit["deterministic"]
        trace["projection"] = dict(status=fit["status"], deterministic=fit["deterministic"])
        if "boxes" in fit:
            hints = {k:[round(10*x) for x in box] for k,box in fit["boxes"].items()}
    trace["unplaced"] = sorted(g["nodes"].keys() - hints.keys())
    return hints
