"""Generate alternative access graphs from the source organization, before metric embedding."""
from collections import defaultdict
from math import sqrt

from layout_engine.clinical_access import ROLE_SETS
from layout_engine.traffic import validate_graph


def sample(p, d, intent, rng):
    c=p["source_contract"]
    rooms=c["rooms"]
    rules=c["source"]["local_rules"]
    original=d["graph"]
    # Only the commissioned entrances, typed walls and approved clinical routes
    # survive. Legacy frontage-induced mandatory local edges do not define this study.
    edges=[e.copy() for e in original["relations"]
           if e["type"] in {"wall","interface"} or e.get("clinical_route")]
    nodes={}
    sizes={}
    for k,r in rooms.items():
        nodes[k]=original["nodes"][k] | dict(group=r["service"])
        sizes[k]=p["rooms"][k].copy()
    roles=defaultdict(list)
    for k,v in intent["nodes"].items():
        roles[v["role"]].append(k)
        sizes[k]=d["sizes"][k].copy()
        nodes[k]=original["nodes"][k].copy()
        if v["role"]=="patient":
            # Protect a usable distribution floor, scaled by served destinations.
            served=[r for r,x in c["destination_obligations"].items() if "patient" in x["roles"]
                    and intent["groups"][rooms[r]["service"]]==k]
            floor=max(sizes[k]["area"], 16+2.4*len(served))
            sizes[k].update(area=floor,short=max(sizes[k]["short"],sqrt(floor)*.68))
    for e in edges:
        if e.get("entrance_role")=="patient":
            e["width"]=max(e["width"],2.4)
    if len(roles["staff"])!=1 or any(len(roles[r])!=1 for r in ("logistics","waste")):
        raise ValueError("unsupported multiplicity of controlled entries")
    staff=roles["staff"][0]

    def link(a,b,mode,basis):
        open_space=mode=="open"
        who=ROLE_SETS["patient" if open_space else mode]
        width=2.4 if open_space else 1.2
        edges.append(dict(id=f"access/{a}/{b}",a=a,b=b,type="open" if open_space else "door",
                          roles=who,width=width,level="must",source="local trial",basis=basis))

    for a,b in intent["public_links"]:
        link(a,b,"open","委托公共网络")
    for a,b in rules["work_doors"]:
        link(a,b,"work","独立受控工作开口，非共墙推定")
    for role in ("waste","logistics"):
        link(staff,roles[role][0],"work","后勤交接区仅医护可进入工作区")
    assigned=set()
    distributors=defaultdict(list)
    for route in intent["clinical_routes"]:
        if route["mode"]!="shared" or route["level"]!="must":
            raise ValueError("this local test supports required shared clinical routes")
        w,o=route["waiting"],route["office"]
        service=rooms[w]["service"]
        # Exchangeable random partition. All counts from one through N have
        # positive probability. No room order, frontage quota, side or location.
        clusters=[]
        keys=sorted(route["clinics"])
        rng.shuffle(keys)
        for room in keys:
            choice=rng.choices([*clusters,None],weights=[*(len(x) for x in clusters),.35])[0]
            if choice is None:
                choice=[]
                clusters.append(choice)
            choice.append(room)
        for group in clusters:
            k=f"branch{len(nodes)}"
            distributors[service].append(k)
            nodes[k]=dict(name="诊疗分配",transit=True,kind="traffic",group=service)
            sizes[k]=dict(area=10,cap=p["gross"][1],short=2.4,aspect=20)
            link(w,k,"open",route["basis"])
            link(rng.choice([o,staff]),k,"work","医护绕开候诊接入诊疗段")
            for room in group:
                link(k,room,"patient","诊室独立患者门")
                assigned.add(room)
    waits=defaultdict(list)
    for k,r in rooms.items():
        if r["kind"]=="hall":
            waits[r["service"]].append(k)
            nodes[k].update(transit=True,kind="waiting")
            link(intent["groups"][r["service"]],k,"open","服务范围对应的到达与候诊")
            assigned.add(k)
    for k,r in rooms.items():
        if k in assigned:
            continue
        obligation=c["destination_obligations"][k]
        if obligation["patient_service_window"]:
            raise ValueError("service windows not supported")
        users=obligation["roles"]
        service=r["service"]
        if "patient" in users:
            source=waits[service]+distributors[service]
            if not source or any(a==k for a,_ in rules["reception"]):
                source=source+[intent["groups"][service]]
            link(rng.choice(source),k,"patient","同组授权接入")
        elif "waste" in users:
            link(roles["waste"][0],k,"disposal","污物交接")
        elif "logistics" in users:
            link(roles["logistics"][0],k,"supply","清洁物资交接")
        else:
            controlled=any(t["office"]==k for t in intent["clinical_routes"])
            # Staff-only working door. Prefer access from the assigned team's
            # own public/clinical circulation over a shortcut to a remote trunk.
            via=[staff] if controlled else [*waits[service],intent["groups"][service]]
            link(rng.choice(via),k,"work","工作间受控接入")
    # A controlled office is not transit. The clinical shared front must
    # also be reachable from the staff entrance without crossing an office.
    fronts={k for group in distributors.values() for k in group}
    joins=[e for e in edges if e["b"] in fronts and e["roles"]==["staff"]]
    if joins and not any(e["a"]==staff for e in joins):
        bridge=rng.choice(joins)
        bridge.update(a=staff,id=f'access/{staff}/{bridge["b"]}')
    g=validate_graph(dict(version="traffic/1",nodes=nodes,relations=edges))
    return g,sizes
