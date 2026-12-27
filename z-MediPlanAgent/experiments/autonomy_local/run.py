"""Offline algorithm experiment. No role sessions, credentials or published artifacts."""
import argparse
from itertools import combinations, pairwise
import json
from math import ceil, exp, hypot, sqrt
from pathlib import Path
import random
import sqlite3
import tempfile

import networkx as nx
from core.tools import ToolError
from tools.clinical import conditions, counters
from tools.clinical_program import predict
from tools.traffic_intent import decode_graph, internal_rooms
from tools.floor_input import checked_graph
from layout_engine.clinical_access import role
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_check import assemble, passage_errors
from layout_engine.site import anchors, domain
from layout_engine.validation import measure


def read(path, peak=None):
    raw = json.loads(path.read_bytes())
    p = raw["project"]
    if "publication" in raw:
        from layout_engine.validation import fingerprint
        if peak is not None:
            raise ValueError("cannot override published peak")
        if fingerprint(p) != raw["sha256"]:
            raise ValueError("source digest")
        return p
    b = p["brief"]
    # Only quantitative requirements from the frozen schedule.
    p["brief"] = {k:b[k] for k in ("peak_hour","escorts","dwell_minutes","per_person")}
    b = p["brief"]
    if peak:
        b["peak_hour"] = peak
    b["occupants"] = ceil(b["peak_hour"] * (1+b["escorts"]) * b["dwell_minutes"]/60)
    b["lobby"] = ceil(b["occupants"] * b["per_person"])
    b["room_net"] = sum(v["area"] for v in p["rooms"].values())
    return p


def prepare(p, *, publication=None):
    c = conditions(p, [], []) | dict(requirements=[],version=5)
    if publication is None:
        mapped = {k:r | dict(kind=c["rooms"][k]["kind"]) for k,r in p["rooms"].items()}
        pred = predict(mapped)
    else:
        from .publication import published_prediction
        pred = published_prediction(publication,c)
    b = dict(problem=p,clinical=c,prediction=pred)
    print(pred["model"],len(pred["candidates"]),sorted(internal_rooms(b)),sorted(counters(c)))
    return b

def organize(b, seed):
    p, c = b["problem"], b["clinical"]
    rooms, gates = p["rooms"], anchors(p)
    rng = random.Random(seed)
    internal = internal_rooms(b)
    windows = counters(c)
    visitors = (rooms.keys()-internal) | windows
    affinity = nx.Graph()
    affinity.add_nodes_from(rooms)
    demand = {k:set() for k in rooms}
    arrivals = {k:0 for k in rooms}

    def add(a,z,w):
        affinity.add_edge(a,z,weight=affinity.get_edge_data(a,z,{}).get("weight",0)+w)

    for a,z in combinations(rooms,2):
        if rooms[a]["service"] == rooms[z]["service"]:
            add(a,z, rng.uniform(.3,1.6))
    for e in b["prediction"]["candidates"]:
        a,z = e["from_id"],e["to_id"]
        w = 1/(1+exp(-e["logit"]))
        if a in rooms and z in rooms:
            add(a,z,w)
        elif "FOY" in (a,z):
            for k in (a,z):
                if k in rooms:
                    arrivals[k] += w
    for t in p["trips"]:
        who = role(t["role"])
        for k in t["stops"]:
            if k in rooms:
                demand[k].add(who)
        for a,z in pairwise(t["stops"]):
            if "@" not in (a,z):
                add(a,z,1)
            elif who=="patient":
                arrivals[z if a=="@" else a] += 1
    communities = nx.community.louvain_communities(
        affinity.subgraph(visitors),resolution=rng.uniform(.45,1.65),seed=seed)
    pools = {f"P{i}":sorted(group) for i,group in enumerate(communities)}
    main = max(pools,key=lambda k:sum(arrivals[x] for x in pools[k])+rng.random())
    gate_nodes = {k:main if k=="main" else "D"+k for k in gates}
    links = []

    def link(a,z,mode,basis):
        links.append(dict(id=f"e{len(links)}",a=a,targets=z,mode=mode,basis=basis))

    def closeness(xs,ys):
        return sum(affinity.get_edge_data(x,y,{}).get("weight",0) for x in xs for y in ys)

    def tree(items,score,mode):
        graph = nx.Graph()
        for a,z in combinations(items,2):
            graph.add_edge(a,z,weight=score(a,z)+rng.random())
        for a,z in nx.maximum_spanning_tree(graph).edges:
            link(a,z,mode,"行程交集与功能联系的候选生成树")

    tree(pools,lambda a,z:closeness(pools[a],pools[z]),"open")
    back = {v:[] for k,v in gate_nodes.items() if k!="main"}
    groups = []
    for k,r in rooms.items():
        wait = c["rooms"][k]["kind"]=="hall"
        groups.append(dict(id="unit"+k,rooms=k,waiting=k if wait else "",distribution=""))
        if k in visitors:
            via = next(a for a,v in pools.items() if k in v)
            link(via,k,"window" if k in windows else "patient","患者服务权限")
        for who,mode in (("logistics","supply"),("waste","disposal")):
            if who in demand[k]:
                via = gate_nodes[who]
                link(via,k,mode,"任务行程要求的受控到达")
                back[via].append(k)
        if not demand[k] & {"logistics","waste"} and (k in internal or "staff" in demand[k]):
            via = gate_nodes["staff"]
            link(via,k,"work","医护工作到达")
            back[via].append(k)
    # Select controlled transfers using shared endpoints and approach proximity.
    names = {v:k for k,v in gate_nodes.items()}
    def benefit(a,z):
        if a in pools or z in pools:
            return closeness((pools|back)[a],(pools|back)[z])*.25
        x,y = gates[names[a]]
        u,v = gates[names[z]]
        return 24/(1+hypot(x-u,y-v))
    net = nx.Graph()
    for a,z in combinations(sorted(pools.keys() | back.keys()),2):
        score = 1000 if a in pools and z in pools else benefit(a,z)+rng.random()
        net.add_edge(a,z,weight=score)
    for a,z in nx.maximum_spanning_tree(net).edges:
        if a in back or z in back:
            link(a,z,"work","受控工作交通衔接")
    hubs = []
    for key,members in (pools|back).items():
        public = key in pools
        minimum = max(p["brief"]["lobby"] if key==main else 0,12 if public else 10)
        short = max(3 if public else 2.4,sqrt(minimum/4.5))
        cap = max(minimum+48, sum(rooms[k]["short"] for k in members)*short*1.6)
        label = "入口大厅" if key==main else "公共交通" if public else next(
            x["label"] for x in p["layout_site"]["entrance_anchors"] if x["id"]==names[key])+"厅"
        hubs.append(dict(id=key,name=label,group="public" if public else "back",
                         minimum=minimum,maximum=cap,short=short))
    a = dict(groups=groups,hubs=hubs,links=links,
             entrances=[dict(gate=k,node=v) for k,v in gate_nodes.items()])
    g,s = decode_graph(a,p)
    s[main]["aspect"] = 4.5
    g = checked_graph(b,g,s)
    return dict(version=g["version"],graph=g,sizes=s,internal=sorted(internal))


def probe(p,d,hint,seed):
    """Isolate one insertion against frozen hints. Never certify a partial floor."""
    from ortools.sat.python import cp_model as cp
    from layout_engine.orthogonal import dimensions, contact, separate
    from layout_engine.parcel import Parcel
    s,g = d["sizes"],d["graph"]
    parcel = Parcel(domain(p),.24)
    extent = [round(x*10) for x in domain(p).bounds[2:]]
    report = {}
    for k in sorted(s.keys()-hint.keys()):
        incident = [e for e in g["relations"] if k in (e["a"],e["b"])]
        if len(incident)!=1 or incident[0]["a"] not in hint:
            continue
        e = incident[0]
        m = cp.CpModel()
        x,y,w,h = [m.new_int_var(0,max(extent),n) for n in "xywh"]
        r = [x,y,x+w,y+h]
        dimensions(m,k,s[k]|dict(area=s[k]["area"]+1),w,h)
        parcel.contain(m,r)
        contact(m,e,hint|{k:r},{},extent,{},[],1)
        flags = {}
        for a,t in hint.items():
            flag = m.new_bool_var(a)
            flags[flag.index] = a
            m.add_assumption(flag)
            separate(m,[u[i+2]<=v[i] for u,v in ((r,t),(t,r)) for i in (0,1)],flag)
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = seed
        solver.parameters.max_deterministic_time = .03
        status = solver.solve(m)
        entry = dict(via=e["a"],status=solver.status_name(status))
        if status==cp.INFEASIBLE:
            entry["sufficient_obstacles"] = [flags[i] for i in solver.sufficient_assumptions_for_infeasibility()]
        elif status in (cp.FEASIBLE,cp.OPTIMAL):
            entry["possible"] = [solver.value(v) for v in r]
        report[k] = entry
    return report


def project(b,d,seed,pitch,budget):
    from layout_engine.contact_growth import suggest
    p = b["problem"]
    g,s = d["graph"],d["sizes"]
    working = g | dict(nodes={k:v|dict(group="back") if k in p["rooms"] else v
                              for k,v in g["nodes"].items()})
    trace = {}
    projection = p | dict(traffic_design=dict(nodes=[k for k in s if k not in p["rooms"]]))
    hint = suggest(projection,g,working,s,dict(pitch=pitch),None,seed,budget,trace)
    trace["remaining"] = sorted(s.keys()-hint.keys())
    trace["insertion"] = probe(p,d,hint,seed)
    trace["hint"] = hint.copy()
    for k in sorted(trace["remaining"],key=lambda k:-s[k]["area"]):
        entry = trace["insertion"].get(k,{})
        if "possible" in entry:
            from layout_engine.skeleton_seed import overlap
            r = entry["possible"]
            if not any(overlap(r,t) for t in hint.values()):
                hint[k] = r
    trace["after_insertion"] = sorted(s.keys()-hint.keys())
    return working,hint,trace


def search(b,d,seed,pitch,budget):
    p = b["problem"]
    g,s = d["graph"],d["sizes"]
    working,hint,trace = project(b,d,seed,pitch,budget/3)
    position = coordinate(p,working,s,{},exact=True,initial_pitch=pitch,
                          budget=budget,seed=seed,hint=hint,report_time=True,frontage_probe=bool(seed%2))
    result = dict(position=position,pitch=pitch,trace=trace)
    if "boxes" in position:
        row = assemble(p,g,s,position,pitch,seed)
        from .repair import repair
        result["initial_review"] = row
        result["review"] = row
        row = repair(p,d,result,budget)
        result["review"] = row
        if not row["errors"]:
            check = measure(p,d,row["plan"])
            check["errors"].extend(passage_errors(row["plan"],g,s))
            if not p["gross"][0]<=check["footprint"]<=p["gross"][1]:
                check["errors"].append("gross")
            result["check"] = check
    return result


def source_audit(path,p, *, database=None):
    from experiments.campus.schedule import request
    from tools import campus
    from layout_engine.validation import fingerprint
    from hashlib import sha256
    raw = json.loads(path.read_bytes())
    if raw["sha256"]!=fingerprint(raw["project"]):
        raise ValueError("source digest")
    if "publication" in raw or database is not None:
        from .publication import audit
        return audit(database,raw,p)
    original = campus.expand(request("S"),p["brief"]|dict(adjust=[]))
    for name in original.keys()-{"brief","rooms"}:
        if original[name]!=p[name]:
            raise ValueError(name)
    if original["rooms"].keys()!=p["rooms"].keys():
        raise ValueError("room inventory")
    audit = {}
    for k,r in original["rooms"].items():
        f = p["rooms"][k]
        if f["area"]<r["area"] or any(f[x]!=r[x] for x in r.keys()-{"places"}):
            raise ValueError("source mismatch "+k)
        audit[k] = dict(minimum=r["area"],area=f["area"],source_places=r["places"],places=f["places"])
    return dict(source="experiments.campus.schedule.request(S)",frozen=raw["sha256"],
                campus_sha256=sha256(Path(campus.__file__).read_bytes()).hexdigest(),
                rooms=audit,trips=fingerprint(p["trips"]),brief=p["brief"])


def main():
    from concurrent.futures import ThreadPoolExecutor
    from .feedback import respond,duty_routes
    ap = argparse.ArgumentParser()
    ap.add_argument("input",type=Path)
    ap.add_argument("--published-db",type=Path,help="Read-only source for a pinned design_brief export")
    ap.add_argument("--peak",type=int)
    ap.add_argument("--draw",action="store_true",help="Render only the validated selection")
    ap.add_argument("--attempts",type=int,default=3)
    ap.add_argument("--budget",type=float,default=4.5)
    args = ap.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="autonomy_local_"))
    print(folder)
    db = sqlite3.connect(folder/"trial.db")
    db.execute("CREATE TABLE evidence (name TEXT PRIMARY KEY, data TEXT)")
    def save(name,data):
        db.execute("INSERT INTO evidence VALUES (?,?)",(name,json.dumps(data,ensure_ascii=False)))
        db.commit()
    save("input",read(args.input,args.peak))
    p = json.loads(db.execute("SELECT data FROM evidence WHERE name='input'").fetchone()[0])
    audit = source_audit(args.input,p,database=args.published_db)
    save("source",audit)
    b = prepare(p,publication=audit.get("artifact"))
    save("brief",b)
    accepted = []
    for seed in range(args.attempts):
        try:
            d = organize(b,seed)
            duty_routes(d["graph"])
        except ToolError as exc:
            print(seed,str(exc))
            save(str(seed),dict(error=str(exc)))
            continue
        extent = domain(p).bounds
        span = extent[seed%2+2] - extent[seed%2]
        pitch = round(min(9,max(6,span/round(span/random.Random(seed).uniform(6,9)))),1)
        _,_,trace = project(b,d,seed,pitch,.65)
        revised,receipt = respond(b,d,trace)
        print(seed,"blocked",len(receipt["fixed_hint_conflicts"]),"changes",len(receipt["changes"]))
        save(f"{seed}/diagnosis",dict(trace=trace,intent=d,receipt=receipt,revised=revised))
        with ThreadPoolExecutor(max_workers=2) as pool:
            arms = {"control":d,"feedback":revised}
            jobs = {k:pool.submit(search,b,v,seed,pitch,args.budget) for k,v in arms.items()}
            for arm,job in jobs.items():
                row = job.result()
                key = f"{seed}/{arm}"
                intent = arms[arm]
                if any(intent["sizes"][k]!=v for k,v in p["rooms"].items()):
                    raise ValueError("schedule drift")
                save(key,dict(intent=intent,result=row))
                print(key,row["position"]["status"],row["trace"]["after_insertion"],
                      row.get("review",{}).get("errors"),row.get("check",{}).get("errors"))
                if "check" in row and not row["check"]["errors"]:
                    check = row["check"]
                    deviation = sum(abs(check["areas"][k]/r["area"]-1) for k,r in p["rooms"].items())
                    transfers = sum(len(path)-1 for trip in check["legs"].values() for path in trip)
                    accepted.append((transfers,deviation,key))
    if source_audit(args.input,p,database=args.published_db)!=audit:
        raise ValueError("source version changed")
    print("selection",sorted(accepted))
    save("selection",min(accepted) if accepted else None)
    db.close()
    if args.draw and accepted:
        from .sheet import draw
        draw(folder)


if __name__=="__main__":
    main()
