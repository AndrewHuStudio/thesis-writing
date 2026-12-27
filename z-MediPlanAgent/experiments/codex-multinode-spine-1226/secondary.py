"""Conditional local CP runs on current registered work networks, without saved coordinates."""
from itertools import combinations
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "codex-group-joint-1226"))
from baseline import inputs, replay
sys.path.insert(0, str(HERE))
from network import expand
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_concept import compile_mass, structural_limits
from layout_engine.floor_policy import span_limits, member_floor, axis_limit
from layout_engine.joint_search import entry_limits
from layout_engine.orthogonal import separate
from layout_engine.partitioned_floor import region_contract
from layout_engine.site import anchors
from layout_engine.validation import fingerprint
from inspect_floor import review

WORK = replay.ACCEPTANCE / HERE.name


def load(n):
    p, base = inputs(n)
    org = json.loads((WORK / f"net-arm-{n}/organization.json").read_bytes())
    intent = org["intent"]
    assert intent["binding"] == fingerprint({k:v for k,v in intent.items() if k!="binding"})
    net = next(q for q in intent["staff_network"].values() if q["source"] == fingerprint(base["graph"]))
    d = expand(base, net)
    # Same diagnostic turns as the previous local comparison. No saved shapes or coordinates.
    log = json.loads((WORK / f"first-control-{n}/study.json").read_bytes())
    turn = 1 if n == 80 else 0
    event = log["search"][0]["solver"]["events"][turn]
    joint = event["position"]["partition"]["joint_macro"]
    hint = joint["capacity_refinement"]["joint_receivers"]
    budget = hint["witness"]["budget"] + (hint.get("entry_trial") or {}).get("deterministic", 0)
    meta = dict(n=n, turn=turn, budget=budget, seed=joint["seed"], pitch=d["concept"]["pitch"],
                binding=intent["binding"], staff_nodes=list(net["nodes"]), source=net["source"],
                scope="Independent partial local solve. All entries, all staff junctions, complete selected regions.")
    return p, d, meta, set(hint["nodes"])


def subsets(d, initial, support=False):
    g, s, c = (d[k] for k in ("graph", "sizes", "concept"))
    net = d["staff_network"]
    units = compile_mass(g, s, c)[2]
    regions = region_contract(g, units, merge_shared_receivers=False)["regions"]
    clinical = {e["b"] for e in g["relations"] if "clinical_route" in e}
    windows = {e["b"] for e in g["relations"] if e["type"] == "window"}
    supply = next(e["a"] for e in g["relations"] if e["b"] == "@logistics")
    base = initial | set(net["nodes"])
    choices = {}
    for r in regions:
        members = set(r["members"])
        if members & initial:
            assert members <= initial
            continue
        if members & clinical:
            choices[next(k for k in r["members"] if k in clinical)] = r
        elif supply in r["receivers"] and members & windows:
            choices["pharmacy"] = r
    def extend(keys):
        if support:
            for k, ports in net["nodes"].items():
                if any(e["id"] in ports and {e["a"],e["b"]} <= keys for e in g["relations"]):
                    continue
                pool = [r for r in regions if r["receivers"]==[k]]
                if pool:
                    # The smallest complete receiving component on a currently unserved junction.
                    group = min(pool, key=lambda row: sum(member_floor(s[k]) for k in row["members"]))
                    keys = keys | set(group["members"])
        return keys
    yield "seed", extend(base)
    for count in range(1, len(choices) + 1):
        for items in combinations(choices, count):
            selected = set(base)
            for k in items:
                selected.update(choices[k]["members"])
                selected.update(choices[k]["receivers"])
            yield "+".join(items), extend(selected)


def faces(g, c, staff, profile):
    if profile == "free":
        return {}
    edges = g["relations"]
    public = c["hierarchy"]
    staff = set(staff)
    gates = {e["a"]: e["face"] for e in edges if e["type"] == "interface"}
    lobby = next(k for k, rank in public.items() if rank == 0)
    toward = dict(W="E", E="W", S="N", N="S")[gates[lobby]]
    root = next(k for k in gates if k in staff)
    work = gates[root]
    patients = {e["clinical_route"]["waiting"] for e in edges if "clinical_route" in e}
    work_side = {e["a"]:e["clinical_route"]["waiting"] for e in edges if "clinical_route" in e}
    peers = {e["b"]:e["a"] for e in edges if e["a"] in staff and e["b"] not in staff}
    waiting_face = {}
    for off, wait in work_side.items():
        receiver = peers.get(off)
        if not receiver:
            receiver = next((peers[e["a"]] for e in edges if e["b"] == off and e["a"] in peers), None)
        waiting_face[wait] = gates[lobby] if receiver == root else toward
    spurs = {e["a"]:e["b"] for e in edges if e["b"] in patients and e["a"] in public}
    logistics = next(e["a"] for e in edges if e["b"] == "@logistics")
    supply = next(e["a"] for e in edges if e["b"] == logistics)
    dispense = {e["b"] for e in edges if e["a"] == logistics}
    slots = [e for e in edges if e["a"] in staff and e["b"] in staff]
    assign = {}
    for e in edges:
        a, b = e["a"], e["b"]
        if e["type"] not in ("door", "open", "window"):
            continue
        side = None
        if b in gates and a in public:
            side = gates[b]
        elif a in public and b in public:
            side = work if b in spurs else toward
            if b == supply and profile not in ("guide","spread","chain"):
                side = gates[logistics]
        elif a in spurs and spurs[a] == b:
            side = waiting_face[b] if a in public and c["hierarchy"][a] == 1 else work
        elif e["id"].startswith("clinical/door/"):
            side = work if a in patients else waiting_face.get(work_side.get(a), toward)
        elif a in staff and b in staff:
            if profile == "spread":
                side = toward if len(slots)==1 or slots.index(e)==0 else work
            if profile.startswith("turn_aim"):
                side = toward if a==root else work
            if profile == "chain":
                side = toward
        elif a in staff and b in peers:
            side = gates[lobby] if a == root else toward
            if profile.startswith(("plus","turn")) and b not in work_side:
                attached = [z["b"] for z in edges if z["a"]==b and z["type"]=="door"]
                if attached and not any(z["id"].startswith("clinical/door/") for z in edges if z["a"]==b):
                    side = gates[lobby] if any(q["a"]==root and q["b"]==a for q in edges) else toward
                elif a==root and b not in patients:
                    side = gates[lobby]
        elif a == logistics or a == supply or e["type"] == "window":
            side = gates[logistics] if e["type"] == "window" else toward
        elif a in dispense and e["type"] == "door":
            side = work if any(z["b"] == b and z["type"] in ("window","wall") for z in edges) else toward
        if side:
            assign[e["id"]] = side
    return assign


def clinical_cycles(m, r, g, c, net, profile):
    """Test continuous seams, no inserted cells or after-the-fact enclosure edits.

    Conditional on the chosen approach directions of this local comparison.
    A clinic loop has a public spur, waiting, shared distributor and office
    or office corridor. The public and work side share the same junction.
    """
    edges = g["relations"]
    public = c["hierarchy"]
    lobby = next(k for k, rank in public.items() if rank == 0)
    root = net["root"]
    staff = set(net["nodes"])
    physical = [e for e in edges if e["type"] in ("open","door") and e["level"] == "must"]
    arriving = {e["b"]:e["a"] for e in physical if e["a"] in public or e["a"] in staff}
    sinks = {}
    for e in physical:
        if e["id"].startswith("clinical/door/"):
            sinks.setdefault(e["b"], []).append(e["a"])
    for hub, pair in sinks.items():
        wait = next(k for k in pair if arriving.get(k) in public)
        rear = next(k for k in pair if k != wait)
        spur, receiver = arriving[wait], arriving[rear]
        if receiver != root and [root,receiver] not in net["connections"]:
            continue
        m.add(r[wait][3] == r[rear][1])
        if public[spur] == 1:
            m.add(r[spur][3] == r[wait][3])
            m.add(r[wait][1] == r[spur][1])
            if receiver == root:
                m.add(r[spur][2] == r[root][0])
                m.add(r[rear][0] <= r[spur][0])
            else:
                m.add(r[spur][0] == r[root][2])
                m.add(r[receiver][0] == r[spur][0])
                m.add(r[receiver][1] == r[spur][3])
                m.add(r[receiver][2] == r[spur][2])
        elif receiver != root:
            m.add(r[lobby][2] == r[root][2])
            m.add(r[spur][0] == r[root][2])
            m.add(r[wait][0] == r[root][2])
            m.add(r[receiver][0] == r[root][2])
            m.add(r[receiver][1] == r[wait][3])
            m.add(r[spur][2] <= r[wait][2])
            if profile == "lock":
                m.add(r[spur][2] == r[wait][2])
    for e in physical:
        if e["a"] in staff and e["b"] in staff:
            a,b = r[e["a"]], r[e["b"]]
            # A full opening must leave room beside its perpendicular neighbour.
            for j in (0,1):
                m.add(b[j+2] - b[j] >= 34)
    if profile != "lock":
        return
    # Face-aligned medication handoff. The counter remains a non-transit window.
    supply = next(e["a"] for e in edges if e["b"] == "@logistics")
    front = arriving[supply]
    for e in edges:
        if e["type"] != "window" or arriving.get(e["a"]) != front:
            continue
        distribution = next(q["a"] for q in physical if q["b"] == e["b"])
        m.add(r[front][1] == r[distribution][3] + r[e["b"]][3] - r[e["b"]][1])
        m.add(r[supply][2] == r[front][2])
        m.add(r[e["a"]][1] == r[front][1])
        m.add(r[e["b"]][0] == r[front][2])


def adjacency(m, r, g, c, net, profile):
    """Continuous frontage of co-served consultation rooms and one controlled service window."""
    root = net["root"]
    edges = g["relations"]
    physical = [e for e in edges if e["type"] == "door" and e["level"] == "must"]
    def receivers(h):
        return [e["b"] for e in physical if e["a"] == h and not e["id"].startswith("clinical/door/")]
    def before(room):
        return next(e["a"] for e in physical if e["b"] == room)
    def contiguous(line, axis):
        for k,l in zip(line,line[1:]):
            m.add(r[k][axis+2]==r[l][axis])

    for wait in sorted({e["clinical_route"]["waiting"] for e in edges if "clinical_route" in e}):
        gate = before(wait)
        access = next((e["b"] for e in physical if e["a"]==wait and e["id"].startswith("clinical/")),None)
        if not access:
            continue
        rear = next(e["a"] for e in physical if e["b"]==access and e["a"]!=wait)
        receiver = before(rear)
        lower = c["hierarchy"][gate] == 1
        side = 0 if receiver == root else 2
        for k in receivers(access):
            m.add(r[k][1] == r[access][3])
        upper = receivers(access)
        contiguous(upper,0)
        if profile in ("datum","deep","cohort","cohort_deep"):
            for k in upper[1:]:
                m.add(r[k][3] == r[upper[0]][3])
        k = upper[0] if side==2 else upper[-1]
        m.add(r[k][2-side] == r[access][2-side])
        if lower and profile not in ("seam","datum","deep","cohort","cohort_deep"):
            m.add(r[rear][3] == r[access][3])
        outer = receivers(wait)
        fringe = outer if lower else outer[-1:]
        for k in fringe:
            m.add(r[k][2-side]==r[wait][side])
        if fringe:
            contiguous(fringe,1)
            m.add(r[fringe[0]][1] == r[wait][1])
            if len(fringe)==1 and profile in ("datum","deep","cohort","cohort_deep"):
                m.add(r[fringe[0]][3] == r[wait][3])
        if not lower:
            strip = [gate] + outer[:-1]
            contiguous(strip,0)
            for k in strip:
                m.add(r[k][3] == r[wait][1])
                m.add(r[k][1] == r[gate][1])
            m.add(r[strip[-1]][2] == r[wait][2])
        if lower and receiver != root:
            m.add(r[receiver][3] == r[rear][3])
        if profile.startswith("cohort"):
            m.add(r[upper[0]][0] == r[access][0])
            m.add(r[upper[-1]][2] == r[access][2])
            if fringe:
                m.add(r[fringe[-1]][3] == r[wait][3])
                for k in fringe[1:]:
                    m.add(r[k][side] == r[fringe[0]][side])
            rooms = receivers(rear)
            if not rooms:
                m.add(r[rear][3] == r[upper[0]][3])
            else:
                for k in rooms:
                    m.add(r[k][1] == r[rear][3])
                contiguous(rooms[::-1],0)
                m.add(r[rooms[0]][2] == r[rear][2])
                m.add(r[rooms[-1]][0] == r[receiver][0])
        if profile in ("order","spacing"):
            for k in receivers(rear):
                m.add(r[k][1] == r[rear][3] if k == receivers(rear)[0] else r[k][3] == r[rear][1])
    supply = next(e["a"] for e in edges if e["b"] == "@logistics")
    if profile in ("datum","deep","cohort","cohort_deep"):
        waste = next(e["a"] for e in edges if e["b"]=="@waste")
        lobby = next(k for k,rank in c["hierarchy"].items() if rank==0)
        m.add(r[supply][2]==r[waste][0])
        if profile in ("deep","cohort_deep"):
            m.add(r[lobby][3]-r[lobby][1]>=ceil(10*c["pitch"])+4)
    window = next((e for e in edges if e["type"]=="window" and before(e["b"]) in receivers(supply)), None)
    if not window:
        return
    counter, pickup = window["b"],window["a"]
    back, front = before(counter), before(pickup)
    m.add(r[front][1] == r[pickup][1])
    m.add(r[supply][2] == r[front][2])
    m.add(r[counter][0] == r[front][2])
    m.add(r[supply][1] == r[back][1])
    m.add(r[counter][1] == r[back][3])
    for k in receivers(back):
        if k==counter:
            continue
        if any(e["a"]==counter and e["b"]==k and e["type"]=="wall" for e in edges):
            m.add(r[k][0] == r[counter][2])
            m.add(r[k][1] == r[counter][1])
            m.add(r[k][2] == r[back][2])
        else:
            m.add(r[k][1] == r[back][1])
    if profile=="spacing":
        lobby = next(k for k,rank in c["hierarchy"].items() if rank==0)
        trunk = next(e["b"] for e in edges if e["a"]==lobby and e["b"] in c["orientation"])
        for k in [pickup,*receivers(back)]:
            m.add(r[k][3]+ceil(10*c["pitch"])+4 <= r[trunk][1])


def attach_service(m,r,g,c,net,profile,s):
    """Every junction must actually serve a selected component."""
    staff,root = set(net["nodes"]),net["root"]
    eligible = {e["a"] for e in g["relations"] if e["type"]=="door" and e["id"] in net["nodes"].get(e["a"],[])}
    if not staff <= eligible:
        raise ValueError("A work junction still lacks an assigned component")
    for e in g["relations"]:
        if e["a"] not in staff or e["type"]!="door" or e["id"] not in net["nodes"][e["a"]]:
            continue
        branch,hall=e["a"],e["b"]
        outgoing = [z for z in g["relations"] if z["a"]==hall and z["type"]=="door"]
        if not outgoing or any(z["id"].startswith("clinical/door/") for z in outgoing):
            continue
        rooms = [z["b"] for z in outgoing]
        if [root,branch] in net["connections"]:
            m.add(r[branch][2] == r[root][0])
            m.add(r[branch][3] == r[root][3])
        else:
            parent = next(a for a,b in net["connections"] if b==branch)
            m.add(r[branch][1] == r[parent][3])
            m.add(r[branch][0] == r[parent][0])
            if profile.startswith("turn"):
                for q in g["relations"]:
                    if "clinical_route" in q:
                        m.add(r[branch][2] == r[q["a"]][2])
                        m.add(r[branch][1] == r[q["a"]][3])
                        m.add(r[q["b"]][3] == r[hall][1])
                        if profile.startswith("turn_aim"):
                            # Try a half-bay depth. Net area and minimum room span stay in the model.
                            office,room = q["a"],q["b"]
                            m.add(r[room][3]-r[room][1] == round(5*c["pitch"]))
                            short = ceil(10*s[office]["short"])+3
                            m.add(r[office][2]-r[office][0] == short)
                            for z in g["relations"]:
                                if z["a"]==office and z["type"]=="door":
                                    a = z["b"]
                                    m.add(r[a][3]-r[a][1]==ceil(10*s[a]["short"])+4)
                            if profile.endswith("tight"):
                                depth = floor((short-2)*s[office].get("aspect",2.35))+2
                                m.add(r[office][3]-r[office][1] == depth)
            else:
                m.add(r[branch][2] == r[parent][2])
        if profile in ("plus_edge","plus_grid","plus_span"):
            # New work branch receiving co-served clinics must coincide with their rear front.
            for q in g["relations"]:
                if "clinical_route" not in q or q["level"] != "must":
                    continue
                m.add(r[q["a"]][3] == r[hall][1])
                m.add(r[q["b"]][3] == r[hall][1])
            if profile == "plus_span":
                lobby = next(k for k,rank in c["hierarchy"].items() if rank==0)
                trunk = next(e["b"] for e in g["relations"] if e["a"]==lobby and e["b"] in c["orientation"])
                for k in r:
                    if k in {z["a"] for z in g["relations"] if z["type"]=="window"}:
                        m.add(r[k][3]+ceil(10*c["pitch"])+4 <= r[trunk][1])
        if profile in ("turn_span","turn_aim_tight","turn_aim_space"):
            lobby = next(k for k,rank in c["hierarchy"].items() if rank==0)
            trunk = next(e["b"] for e in g["relations"] if e["a"]==lobby and e["b"] in c["orientation"])
            for e in g["relations"]:
                if e["type"]=="window":
                    m.add(r[e["a"]][3]+ceil(10*c["pitch"])+4 <= r[trunk][1])
        if profile not in ("plus_free","plus_span") and not profile.startswith("turn"):
            m.add(r[hall][3] == r[branch][3])
        for room in rooms:
            m.add(r[room][1] == r[hall][3])
            if profile in ("plus_equal","plus_grid","turn_equal","turn_span","turn_aim_tight","turn_aim"):
                m.add(r[room][3] == r[rooms[0]][3])
        for a,b in zip(rooms,rooms[1:]):
            m.add(r[a][2] == r[b][0])
        m.add(r[rooms[0]][0] == r[hall][0])
        m.add(r[rooms[-1]][2] == r[hall][2])


def guard(p, d, g, s, profile):
    c, pitch = d["concept"], d["concept"]["pitch"]
    code = profile
    if profile.startswith(("plus","turn")):
        profile = "seam" if "form" in c else "cohort_deep" if profile=="plus_deep" else "cohort"
    active = c | dict(clear_span=[k for k in c["clear_span"] if k in s])
    if "form" in c:
        f = c["form"]
        spec = f["spec"] | dict(depth={k:v for k,v in f["spec"]["depth"].items() if k in s})
        fronts = {k:[u for u in units if set(f["units"][u]) <= s.keys()] for k,units in f["fronts"].items()}
        active["form"] = f | dict(spec=spec, fronts=fronts)
        assert all(e["node"] in s for e in active["exterior_uses"])
    other = sum(member_floor(t) for k,t in d["sizes"].items() if k not in s)
    bound = axis_limit(p) - other
    lobby = next(e["a"] for e in g["relations"] if e["b"] == "@main")

    def protect(m,r):
        structural_limits(m, r, active)
        if profile in ("joint","lock","order","seam","spacing","datum","deep","cohort","cohort_deep"):
            clinical_cycles(m, r, g, c, d["staff_network"], profile)
        if profile in ("order","seam","spacing","datum","deep","cohort","cohort_deep"):
            adjacency(m,r,g,c,d["staff_network"],profile)
        if code.startswith(("plus","turn")):
            attach_service(m,r,g,c,d["staff_network"],code,s)
        if c.get("frontage"):
            entry_limits(m, r, c)
        span_limits(m, r, ((k, round(10*pitch)+4) for k in r))
        terms = []
        for k,z in r.items():
            paid = m.new_int_var(1, bound, "axis area")
            m.add_multiplication_equality(paid, [z[2]-z[0], z[3]-z[1]])
            terms.append(paid)
            if g["nodes"][k]["kind"] == "traffic" and (k != lobby or "form" in c):
                upper = ceil(s[k]["short"]*10)+10
                separate(m, [z[j+2]-z[j] <= upper for j in (0,1)])
            if g["nodes"][k].get("transit"):
                for j in (0,1):
                    m.add(z[j+2]-z[j] >= ceil(10*s[k]["short"] - 1e-7) + 4)
            band = s[k].get("range_m2")
            if band:
                net = m.new_int_var(ceil(100*band[0])+13, floor(100*band[1]), "room area")
                m.add_multiplication_equality(net, [z[2]-z[0]-2, z[3]-z[1]-2])
        m.add(sum(terms) <= bound)
        z = r[lobby]
        area = m.new_int_var(ceil(100*p["brief"]["lobby"]), floor(100*s[lobby]["cap"]), "lobby area")
        m.add_multiplication_equality(area, [z[2]-z[0]-2, z[3]-z[1]-2])
    return protect, bound


def trial(folder, index, p, d, meta, keys, profile, name):
    graph = d["graph"]
    local = graph | dict(nodes={k:v for k,v in graph["nodes"].items() if k in keys},
                         relations=[e for e in graph["relations"] if e["a"] in keys and
                                    (e["b"] in keys or e["b"].startswith("@"))])
    assert {e["b"][1:] for e in local["relations"] if e["type"] == "interface"} == set(anchors(p))
    s = {k:d["sizes"][k] for k in local["nodes"]}
    assign = faces(local,d["concept"],meta["staff_nodes"],profile)
    work = local | dict(nodes={k:v | dict(group=v["group"] if v["group"] in ("public","back") else "back")
                               for k,v in local["nodes"].items()},
                        relations=[e | dict(face=assign[e["id"]]) if e["id"] in assign else e
                                   for e in local["relations"]])
    protect, bound = guard(p,d,local,s,profile)
    cp = coordinate(p,work,s,{},seed=meta["seed"],budget=meta["budget"],exact=True,report_time=True,
                    gate_anchor_tolerance=meta["pitch"],frontage_probe=True,constrain=protect)
    result = meta | dict(profile=profile, selection=name, graph=local, sizes=s, placement=cp,
                         conditional_faces=assign, axis_budget_dm2=bound)
    path = folder / f"{index}.json"
    replay.save(path,result)
    print(index,name,profile,len(s),cp["status"],round(cp["deterministic"],5),flush=True)
    if cp.get("boxes"):
        row = review(path,meta["n"])
        replay.save(folder / f"review-{index}.json",row)
        print(index, row["summary"] | {"assembly_errors": row["summary"]["assembly_errors"][:2]}, flush=True)


def main(n,tag,profiles,selection,*,figure=False):
    if n not in (46,80) or not tag.isascii() or not tag.replace("-","").replace("_","").isalnum():
        raise ValueError("Specify a local case and a new label")
    if figure and (len(profiles)!=1 or len(selection)!=1):
        raise ValueError("Render a single explicit trial")
    folder = WORK / f"secondary{n}-{tag}"
    folder.mkdir(exist_ok=False)
    p,d,meta,initial = load(n)
    print(meta,flush=True)
    index = 0
    for name, keys in subsets(d, initial, all(a.startswith(("plus","turn")) for a in profiles)):
        if selection and name not in selection:
            continue
        for profile in profiles:
            trial(folder,index,p,d,meta,keys,profile,name)
            index += 1
    if not index:
        raise ValueError("No selection matched a complete clinical component")
    if figure:
        name = f"local-{n}-{tag}.png"
        if (HERE/name).exists():
            raise FileExistsError(name)
        result = review(folder/"0.json",n,figure=name)
        print("figure",name,"whole_floor",result["summary"]["floor_pass"],flush=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[4:] if a!="--figure"]
    main(int(sys.argv[1]),sys.argv[2],sys.argv[3].split(","),args,figure="--figure" in sys.argv[4:])
