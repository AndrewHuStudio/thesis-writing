"""Conditional candidates for a shared set of paired distribution corridors.
No coordinates in the input. Keep each terminal, reception and staff host movable.
"""
from collections import defaultdict
from math import ceil

from baseline import inputs, replay, ROOT, save
from layout_engine.coordination_graph import coordinate, rotations
from layout_engine.floor_concept import structural_limits
from layout_engine.floor_policy import span_limits
from layout_engine.regional_portfolio import receiving_face
from layout_engine.traffic import OPENINGS
from layout_engine.orthogonal import fill_cycle
from layout_engine.fit_detail import cuts
from layout_engine.post_grid import posts
from layout_engine.packing import Conflict
from layout_engine.floor_check import passage_errors
from layout_engine.building_review import check_posts
from layout_engine.boundaries import enclosure
from layout_engine.metric_precision import box
from layout_engine.traffic_review import review
from layout_engine.site import domain
from shapely import union_all


def motif(g, sizes, region, failed=None):
    from paired.feedback import revise
    selected = revise(g, sizes, region, failed=failed)
    if not selected:
        return
    members = set(region["members"])
    links = defaultdict(set)
    for e in g["relations"]:
        if e["type"] in {"door", "open"} and e["level"] == "must":
            links[e["a"]].add(e["b"])
            links[e["b"]].add(e["a"])
    wait, work, hubs = (selected[k] for k in ("waiting","work","branches"))
    aux = sorted((links[wait] & members) - set(hubs))
    front = links[wait] - members
    if len(aux) != 1 or len(front) != 1 or len(region["receivers"]) != 2:
        return
    arms = hubs + aux + [work]
    leaves = {u:sorted((links[u] & members) - {wait,*arms}) for u in arms}
    if {wait,*arms}.union(*map(set,leaves.values())) != members or not all(leaves.values()):
        return
    return dict(wait=wait, work=work, office=selected["office"], branches=hubs,
                aux=aux[0], leaves=leaves, patient=front.pop(), staff=selected["staff_root"],
                clinics=sorted(sum(selected["clinics"].values(),[])), feedback=selected)


def subgraph(g, keys, gates=False):
    return g | dict(nodes={k:v for k,v in g["nodes"].items() if k in keys},
                    relations=[e for e in g["relations"] if e["a"] in keys
                               and (e["b"] in keys or (gates and e["type"] == "interface"))])


def site_guard(m, r, g, sizes, pitch):
    span_limits(m, r, [(k, round(10*(pitch+.4))) for k in sorted(r)])
    for k, v in sorted(r.items()):
        if g["nodes"][k].get("transit"):
            # Two half columns, including the two half walls, rounded up to dm.
            for j in (0, 1):
                m.add(v[j+2]-v[j] >= ceil(10*(sizes[k]["short"]+.36)-1e-7))


def condition(g, h, mode):
    """Relative fronts only. Two different trunk approaches, plus all whole poses."""
    w, t = h["wait"], h["work"]
    data = h["feedback"]
    faces = data["options"][0]["faces"]
    sides = {(e["a"],e["b"]):"WSEN"[faces[e["id"]]] for e in data["contacts"]}
    sides[w,h["aux"]] = "E"
    sides[h["patient"],w] = "E" if mode==1 else "N"
    for i,k in enumerate(h["branches"]):
        for u in h["leaves"][k]:
            sides[k,u] = ("W","E")[i]
    for u in h["leaves"][t]:
        sides[t,u] = "N"
    for u in h["leaves"][h["aux"]]:
        sides[h["aux"],u] = "E"
    edges = []
    for e in g["relations"]:
        face = sides.get((e["a"], e["b"]))
        if face and e["type"] in ("door","open"):
            assert e.get("face", face) == face
            e = e | dict(face=face)
        edges.append(e)
    return g | dict(nodes={k:v | dict(group="back") for k,v in g["nodes"].items()}, relations=edges)


def channel(m, r, h, sizes, pitch, mode):
    w, t = h["wait"], h["work"]
    a, b = h["branches"]
    # Choose the chord of the waiting / clinic / work / clinic circulation cycle.
    # Physical contact does not create a cut. No court may be converted to area.
    fill_cycle(m, r, [w,a,t,b])
    m.add(r[a][2] == r[b][0])
    # Keep a contact continuous without assigning a width, length or room order.
    for k in (a,b):
        leaf = h["leaves"][k]
        min_depth = sum(ceil(10*sizes[u]["short"]-1e-7)+2 for u in leaf)
        m.add(r[k][3]-r[k][1] >= min_depth)
        for u in leaf:
            m.add(r[u][1] >= r[k][1])
            m.add(r[u][3] <= r[k][3])
        # Eliminate equivalent permutations only in identical clinic classes.
        for x,y in zip(leaf,leaf[1:]):
            if all(sizes[x][q] == sizes[y][q] for q in ("area","cap","short","kind")):
                m.add(r[x][1] <= r[y][1])
    # The staff trunk can reach the end of the work aisle without
    # cutting across a consultation room. Mode 2 allows a one-strip setback.
    inset = ceil(10*(sizes[h["staff"]]["short"]+.36)-1e-7) if mode==2 else 0
    for k in h["leaves"][a]:
        m.add(r[k][0] == r[t][0]-inset)
    m.add(r[t][2] == r[b][2])
    m.add(r[w][2] == r[b][2])
    m.add(r[h["staff"]][3] == r[t][3])
    aux = h["aux"]
    # A through trunk may continue behind the work rooms. A setback shorter
    # than a doorway would leave an unserviceable slot against that trunk.
    m.add(r[h["leaves"][t][0]][0] == r[t][0])
    m.add(r[aux][3] == r[w][3])
    for k,axis in [(t,0),(aux,1)]:
        line = h["leaves"][k]
        m.add(r[line[-1]][axis+2] == r[k][axis+2])
        for x,y in zip(line,line[1:]):
            m.add(r[x][axis+2] == r[y][axis])
    for u in h["leaves"][b]:
        m.add(r[u][2] == r[h["leaves"][b][0]][2])
    if mode!=1:
        m.add(r[h["patient"]][2] == r[w][2])
    else:
        m.add(r[h["patient"]][3] == r[w][3])
    m.add(r[w][0] == r[t][0]-inset)
    # Surfaces on a common reference grid are preferred, never substituted
    # for the occupied geometry or the independent column check.
    ticks = round(10*pitch)
    drift = []
    for k in (w,t,h["aux"],b):
        for j in (0,1):
            index = m.new_int_var(-20,20,"bay")
            d = m.new_int_var(0, ticks, "wall drift")
            m.add_abs_equality(d, 2*(r[k][j]-r[a][j]) - index*ticks)
            drift.append(d)
    m.minimize(sum(drift) + r[w][2]-r[w][0] + r[w][3]-r[w][1])


def measure(p, g, sizes, q, pitch, seed, budget):
    result = dict(status="not placed", errors=[], grid={}, accepted=False)
    errors, record = result["errors"], result["grid"]
    if "boxes" not in q:
        return result
    cells = q["boxes"]
    assert cells.keys() == g["nodes"].keys()
    axes = union_all([box(*v) for v in cells.values()])
    assert domain(p).covers(axes.buffer(.16,join_style="mitre"))
    try:
        doors = cuts(g,q)
        plan = result["plan"] = dict(boxes=cells,doors=doors,pitch=pitch,reference_pitch=pitch,
                                    courts=[],parts={k:[k] for k in cells})
        result["enclosure"] = enclosure(plan)
        widths = {k:sizes[k]["short"] for k,v in g["nodes"].items() if v.get("transit")}
        record.update(budget=budget, seed=seed)
        plan.update(posts(plan | dict(_strip_widths=widths), pitch, seed, None, record, budget=budget))
    except Conflict as exc:
        return result | dict(status="geometry", errors=[str(exc)])
    result["posts"] = check_posts(plan,axes,errors)
    errors.extend(passage_errors(plan,g,sizes))
    if any(not domain(p).covers(box(x-.18,y-.18,x+.18,y+.18)) for x,y in plan["columns"]):
        errors.append("post setback")
    result["review"] = test = review(g,sizes,dict(size=domain(p).bounds[2:],building=True,
                                                holes={},columns=plan["columns"]),plan)
    required = {e["id"] for e in g["relations"] if e["level"]=="must" and e["type"] in OPENINGS}
    assert required == {d["id"] for d in doors}
    result.update(verified=len(required & set(test["verified"])), required=len(required))
    # Local review has no building entrances. Keep the raw unresolved
    # reachability results, and check the two in-department legs separately.
    outside = {e["id"] for e in g["relations"] if "clinical_route" in e}
    result["pending_entrances"] = [v for v in test["errors"] if v.split()[0] in outside]
    errors.extend(v for v in test["errors"] if v not in result["pending_entrances"])
    assert len(outside) == len(result["pending_entrances"])
    if result["enclosure"]["unassigned_m2"]:
        errors.append("enclosure")
    return result | dict(status="checked",accepted=not errors)


def candidate(p, graph, specs, region, h, mode, seed, budget):
    keys = set(region["members"] + region["receivers"])
    g = subgraph(graph, keys)
    sizes = {k:specs[k] for k in keys}
    pitch = region["reference_pitch"]
    def guard(m,r):
        site_guard(m,r,g,sizes,pitch)
        channel(m,r,h,sizes,pitch,mode)
    cp = coordinate(p,condition(g,h,mode),sizes,{},exact=True,budget=budget*.47,seed=seed,
                    constrain=guard,report_time=True)
    result = measure(p,g,sizes,cp,pitch,seed,max(0,budget-cp["deterministic"]))
    return dict(mode=mode, cp=cp, result=result, budget=budget,
                deterministic=cp["deterministic"]+result["grid"].get("deterministic",0))


def alternatives(p, g, sizes, region, h, seed, budget):
    rows = []
    for mode in (1,0):
        left = budget - sum(q["deterministic"] for q in rows)
        if left <= .008:
            break
        rows.append(candidate(p,g,sizes,region,h,mode,seed,min(.60*budget,left-.008)))
    return rows


def green(number, label):
    import json
    r = json.loads((ROOT / f"red/{number}.json").read_bytes())
    p,d = inputs(193)
    g, sizes = d["graph"],d["sizes"]
    assert replay.digest(g) == r["graph_hash"]
    h = motif(g,sizes,r["group"],r)
    rows = alternatives(p,g,sizes,r["group"],h,r["seed"],r["budget"])
    for q in rows:
        v = q["result"]
        print(number,q["mode"],q["cp"]["status"],q["deterministic"],v.get("verified"),
              v["errors"],v.get("enclosure",{}).get("unassigned_m2"),flush=True)
    save(f"{label}/{number}.json",dict(source=r["input_hash"], graph=r["graph_hash"],
         seed=r["seed"], budget=r["budget"],region=r["group"], motif=h, candidates=rows))
    return any(q["result"]["accepted"] for q in rows)


if __name__ == "__main__":
    import sys
    assert all([green(n,sys.argv[1]) for n in (24,25)])
