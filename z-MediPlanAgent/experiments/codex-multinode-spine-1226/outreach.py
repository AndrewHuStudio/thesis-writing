"""Use the distal working nodes to position complete service fronts across public sectors."""
from functools import partial
import networkx as nx
from distribute import experiment as projected
from allocate import pair, ranked, project, terminals
from layout_engine.floor_concept import owner

experiment = partial(projected,outreach=True)


def outward(d, macro, pool, groups, pressure, audit, seed, budget, *, reprice=False):
    p,net = d["problem"],d["staff_network"]
    tree = nx.Graph(net["connections"])
    root = net["root"]
    rank = d["concept"]["hierarchy"]

    def balance(ids):
        ports = []
        for k in ids:
            cells = groups[k]["rows"][0]["result"]["plan"]["boxes"]
            h = groups[k]["h"]
            r = cells[h["work"]]
            ports.append([r[2]-r[0],r[1],cells[h["wait"]][3]])
        return (rank[h["patient"]],sum(abs(a-b) for a,b in zip(*ports)), -sum(r[0] for r in ports))
    pairs = [ids for ids in ranked(d,groups) if all(
        any(len(set(row["ports"].values()))==1 for row in groups[k]["rows"]) for k in ids)]
    if not pairs:
        return
    first = min(pairs,key=balance)
    base = pair(p,d,groups,first,seed=seed,budget=budget*.26,review=False)
    if not base:
        return
    events = []
    used = base["placement"]["deterministic"]
    latest = base
    # Reach distant public catchments via actual connected staff paths, before
    # occupying proximal segments. Each probe can move nonprimary public hosts.
    depth = nx.single_source_shortest_path_length(tree,root)
    remaining = set(groups)-set(first)
    assigned = {groups[k]["h"]["patient"] for k in first}
    peripheral = [k for k in remaining if groups[k]["h"]["patient"] not in assigned]
    def reach(k):
        h = groups[k]["h"]
        return (-depth[h["staff"]],len(groups[k]["rows"]),k)
    for rid in sorted(peripheral,key=reach):
        if "state" not in latest["placement"] or budget-used < .065:
            break
        h = groups[rid]["h"]
        if h["patient"] in assigned:
            continue
        path = nx.shortest_path(tree,root,h["staff"])
        anchors = {k:v for k,v in latest["placement"]["state"].items()
                   if k not in rank or rank[k]==0}
        trial = project(p,d,groups,latest|dict(placement=dict(state=anchors)),fix=True,staff=False,
                        public=False,counters=False,extras=set(path)|{h["patient"]},add=[rid],
                        seed=seed,budget=min(budget*.43,budget-used-.055))
        q = trial["placement"]
        used += q["deterministic"]
        events.append(dict(region=rid,path=path,status=q["status"],used=q["deterministic"],budget=q["budget"]))
        if "state" in q:
            latest = trial
            assigned.add(h["patient"])

    if "state" in latest["placement"] and budget-used>.01:
        # Free trunk dimensions. Keep only the simultaneous rigid clinical cells;
        # the final full CP will also be free to release those.
        anchors = {k:v for k,v in latest["placement"]["state"].items() if k in groups}
        if reprice:
            # Keep the complete clinical poses. First move the entry receivers
            # under the measured area cut, then retain only the public cells.
            trial = project(p,d,groups,latest|dict(placement=dict(state=anchors)),counters=False,
                            fix=True,budget=min(.05,budget-used-.006),seed=seed,pressure=pressure)
            q = trial["placement"]
            used += q["deterministic"]
            events.append(dict(release="entry and branch receivers",status=q["status"],
                               used=q["deterministic"],budget=q["budget"]))
            if "state" in q:
                anchors.update({k:v for k,v in q["state"].items() if k in rank})
        test = project(p,d,groups,latest|dict(placement=dict(state=anchors)),
                       fix=True,budget=max(.001,budget-used-.003),seed=seed,pressure=pressure)
        q = test["placement"]
        used += q["deterministic"]
        events.append(dict(release="work receivers" if reprice else "all receivers",status=q["status"],used=q["deterministic"],budget=q["budget"]))
        if "state" in q:
            latest = test
    print("outward",latest["selected"],events,"axis",audit["available_axis_dm2"],flush=True)
    proof = latest["placement"] | dict(deterministic=used,budget=budget)
    if "state" in proof:
        keys = {owner(macro,k) for k in macro["nodes"]}
        assert set(proof["state"])<=keys
    return dict(service_pair=[groups[k]["h"]["office"] for k in first],
                nodes=sorted(latest["graph"]["nodes"]),witness=proof,initial=base["placement"],
                audit=audit,selected=latest["selected"],layers=events,
                scope="Complete clinical regions and actual work/patient ports, CP hint only")
