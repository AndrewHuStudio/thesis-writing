"""Check the actual pharmacy paths on either side of a service counter."""
from allocate import *
from layout_engine.partitioned_floor import region_contract
from layout_engine.floor_concept import compile_mass
from layout_engine.orthogonal import fill_cycle


def counter_groups(d):
    g,s,c = (d[k] for k in ("graph","sizes","concept"))
    regions = region_contract(g,compile_mass(g,s,c)[2],merge_shared_receivers=False)["regions"]
    by_member = {k:r for r in regions for k in r["members"]}
    edges = g["relations"]
    for e in edges:
        if e["type"]!="window" or e["level"]!="must":
            continue
        a,k = e["a"],e["b"]
        reg = by_member[k]
        office, = [v["a"] for v in edges if v["type"]=="door" and v["b"]==k and v["roles"]==["staff"]]
        hall, = [v["a"] for v in edges if v["type"]=="open" and v["b"]==a]
        assert office in reg["receivers"] and hall in reg["receivers"]
        yield reg,(hall,a,k,office,d["staff_network"]["root"])


def from_registered(tag):
    p,d,groups = read193(tag)
    rec = json.loads((WORK/tag/"study.json").read_bytes())
    trial = rec["geometry_trial"]
    part = trial["search"]["events"][0]["position"]["partition"]
    proposal = part["joint_macro"]["capacity_refinement"]["joint_receivers"]
    cp = proposal["witness"]
    return p,d,groups,dict(selected=proposal["selected"],placement=cp,
                           graph=subgraph(d["graph"],cp["boxes"],gates=True))


def anchor_cycle(m,r,ring,side):
    # The two access points may share a wall. Only declared openings admit
    # a person. The service counter is a terminal on the patient side.
    hall,pub,counter,rear,staff = ring
    fill_cycle(m,r,ring)
    m.add(r[hall][3]==r[staff][1])
    m.add(r[staff][side]==r[hall][side])
    m.add(r[pub][2-side]==r[hall][side])
    m.add(r[rear][2-side]==r[staff][side])
    m.add(r[pub][3]==r[counter][1])
    m.add(r[rear][1]==r[counter][3])
    m.add(r[counter][2-side]==r[hall][side])


def run(tag,label):
    p,d,groups,prev=from_registered(tag)
    out=WORK/label
    out.mkdir(exist_ok=False)
    tests=list(counter_groups(d))
    for i,(reg,ring) in enumerate(tests):
        extra=set(reg["members"]+reg["receivers"])
        q=project(p,d,groups,prev,staff=False,public=False,counters=False,fix=True,
                  extras=extra,budget=.36)
        record(out,i,q)
    ordered=sorted(tests,key=lambda item: len(item[0]["members"]))
    for i,batch in enumerate((ordered[:1],ordered[0:2],ordered[-1:],ordered[0:1]+ordered[-1:])):
        def guard(m,r):
            for side,(_,ring) in zip((0,2),batch):
                anchor_cycle(m,r,ring,side)
        extras=set().union(*(set(r["members"]+r["receivers"]) for r,_ in batch))
        q=project(p,d,groups,{},staff=False,public=False,counters=False,extras=extras,
                  budget=1.1,pressure=guard)
        record(out,10+i,q)
        if "state" in q["placement"]:
            anchors=project(p,d,groups,q,staff=True,public=True,counters=True,fix=True,budget=.32)
            record(out,20+i,anchors)


def first_service(d, macro, pool, groups, pressure, audit, seed, budget):
    p = d["problem"]
    ordered = sorted(counter_groups(d),key=lambda item:len(item[0]["members"]))
    # Probe the two sides of a primary access seam. All additional counters
    # remain in the unrestricted original program.
    batch = ordered[:2]
    def guard(m,r):
        for side,(_,ring) in zip((0,2),batch):
            anchor_cycle(m,r,ring,side)
    extras = set().union(*(set(r["members"]+r["receivers"]) for r,_ in batch))
    initial = project(p,d,groups,{},staff=False,public=False,counters=False,extras=extras,
                      seed=seed,budget=.47*budget,pressure=guard)
    used = initial["placement"]["deterministic"]
    latest = initial
    events = []
    network = d["staff_network"]
    tree = nx.Graph(network["connections"])
    absent = [k for k,row in groups.items() if row["h"]["patient"] not in initial["graph"]["nodes"]]
    # Prefer the nearest available work branch for a new public catchment.
    def priority(k):
        host = groups[k]["h"]["staff"]
        return (nx.shortest_path_length(tree,network["root"],host),k)
    for rid in sorted(absent,key=priority):
        if "state" not in latest["placement"] or budget-used<.05:
            break
        h = groups[rid]["h"]
        path = nx.shortest_path(tree,network["root"],h["staff"])
        active = set(path)|{h["patient"]}
        nxt = project(p,d,groups,latest,fix=True,staff=False,public=False,counters=False,
                      add=[rid],extras=active,budget=budget-used-.04,seed=seed)
        q = nxt["placement"]
        used += q["deterministic"]
        events.append(dict(region=rid,status=q["status"],used=q["deterministic"]))
        if "state" in q:
            latest = nxt
            break
    if budget-used>.01 and "state" in latest["placement"]:
        adjuncts = project(p,d,groups,latest,fix=True,budget=budget-used-.004,seed=seed)
        q = adjuncts["placement"]
        used += q["deterministic"]
        events.append(dict(backbone=True,status=q["status"],used=q["deterministic"]))
        if "state" in q:
            latest = adjuncts
    proof = latest["placement"] | dict(deterministic=used,budget=budget)
    if "state" in proof:
        valid = {owner(macro,k) for k in macro["nodes"]}
        proof["partial_state"] = proof["state"]
        proof["state"] = {k:v for k,v in proof["state"].items() if k in valid}
    print("services",latest["selected"],events,"nodes",len(latest["graph"]["nodes"]),flush=True)
    return dict(service_pair=[ring[2] for _,ring in batch], selected=latest["selected"],
                nodes=sorted(latest["graph"]["nodes"]),layers=events,witness=proof,
                initial=initial["placement"],audit=audit,scope="Conditional service and branch study")


def experiment(n):
    from distribute import experiment as context
    return context(n,outreach=True,projection=first_service)


if __name__=="__main__":
    run(*sys.argv[1:])
