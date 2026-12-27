"""Commissioned journeys and proposed physical connections are different contracts."""
from copy import deepcopy
import math

from core.tools import SHORT_TEXT, ToolError, object_schema
from .group_brief import NAME
from .traffic_intent import MODES

ROLES = {"staff", "patient", "logistics", "waste"}
FLOW = object_schema(role={"enum":sorted(ROLES)}, origin=NAME, destination=NAME,
                     controlled={"type":"boolean"}, basis=SHORT_TEXT)
PASSAGE = object_schema(a=NAME, b=NAME, mode={"enum":["patient","open","work","supply","disposal","window"]},
                        basis=SHORT_TEXT)
SIZE = object_schema(node=NAME, clear=dict(type="number",exclusiveMinimum=0),
                     minimum=dict(type="number",minimum=0), basis=SHORT_TEXT)


def fail(reason, *ids):
    raise ToolError("circulation", reason + " " + " ".join(ids), affected_entities=ids, retry_unchanged=False)


def case_evidence():
    """Aggregate only direct annotations. Neither rights nor measured geometry are inferred."""
    import json
    from hashlib import sha256
    from collections import defaultdict
    from .organization_examples import ROOT

    samples, matched, digest = 0, [], sha256()
    files=sorted(ROOT.glob("**/annotation.json"))
    for path in files:
        raw=path.read_bytes()
        digest.update(raw)
        obj=json.loads(raw)
        kinds={s["id"]:s["type"] for s in obj["spaces"]}
        if not {"office","consultation"}<=set(kinds.values()):
            continue
        samples+=1
        near=defaultdict(set)
        for rel in obj["relations"]:
            if rel["type"]=="access":
                a,b=rel["source"],rel["target"]
                near[a].add(kinds.get(b))
                near[b].add(kinds.get(a))
        if any(kinds.get(k)=="corridor" and {"office","consultation"}<=v for k,v in near.items()):
            matched.append(path.relative_to(ROOT).parts[0].split("_")[0])
    return dict(source="标注试样/annotation.json", sha256=digest.hexdigest(), plans=len(files),
                with_office_and_consultation=samples, common_corridor=len(matched), cases=matched,
                scope="direct access labels only, permissions, infection risk and time sharing unknown")


def policy(source, gates):
    data = deepcopy(source.get("circulation", {}))
    if not isinstance(data,dict) or data.keys()-{"basis","shared_staff_gates","requirements","limits"}:
        fail("Unsupported circulation conditions; keep unresolved restrictions blocked")
    if data and (not isinstance(data.get("basis"),str) or not data["basis"].strip()):
        fail("Missing commission basis")
    shared = data.get("shared_staff_gates", [])
    if not isinstance(shared,list) or any(not isinstance(k,str) or k not in gates or gates[k]["role"]!="patient" for k in shared):
        fail("Only commissioned patient gates may additionally admit staff")
    if not isinstance(data.get("limits",{}),dict) or not isinstance(data.get("requirements",[]),list):
        fail("Malformed movement rules")
    for role,row in data.get("limits",{}).items():
        if role not in ROLES | {"primary"} or not isinstance(row,dict) or set(row)!={"clear","minimum"}:
            fail("Invalid circulation limits",role)
        check_size(row, role)
    return data


def check_size(row, k):
    if (any(type(row[x]) not in (float,int) or not math.isfinite(row[x]) for x in ("minimum","clear"))
            or row["minimum"]<0 or row["clear"]<=0):
        fail("Invalid net demand", k)


def demands(c, additions):
    rows=[]
    for source, values in (("commission",c["circulation"].get("requirements",[])),("analyst",additions)):
        for row in values:
            if not isinstance(row,dict) or set(row)!=set(FLOW["required"]):
                fail("Incomplete flow requirement")
            a,b,r=row["origin"],row["destination"],row["role"]
            if (not isinstance(a,str) or not isinstance(b,str) or a==b or not isinstance(r,str) or r not in ROLES
                    or type(row["controlled"])!=bool or not isinstance(row["basis"],str) or not row["basis"].strip()):
                fail("Invalid role, isolation or source")
            if r=="patient" and row["controlled"]:
                fail("Separate patient cohorts require verified zoning and buffers",a,b)
            for k in (a,b):
                if k.startswith("@"):
                    other=b if k==a else a
                    if k[1:] not in c["destination_obligations"].get(other,{}).get("anchor_ids",{}).get(r,[]):
                        fail("Unauthorized gate or service",a,b)
                elif r not in c["destination_obligations"].get(k,{}).get("roles",[]):
                    fail("Unauthorized endpoint",k)
            rows.append(deepcopy(row) | dict(source=source))
    c["flow_requirements"]=rows


def bind_passages(g, args, c):
    if "passages" not in args:
        if c.get("circulation") or c.get("flow_requirements") or {e["role"] for e in c["entrances"].values()}!=ROLES:
            fail("Submit explicit passages for current role requirements")
        return
    g["flow_requirements"]=deepcopy(c["flow_requirements"])
    g["passages"]=deepcopy(args["passages"])
    for flow in g["flow_requirements"]:
        if flow["controlled"] and flow["role"]=="staff":
            pair={flow["origin"],flow["destination"]}
            for row in g.get("clinical_routes",()):
                if row["mode"]=="shared" and row["level"]=="must" and any(
                        pair=={row["office"],k} for k in row["clinics"]):
                    fail("Clinical sharing contradicts isolation",*sorted(pair))
    seen={frozenset(pair): {"open"} for pair in g["public_links"]}
    nodes=g["nodes"]
    for edge in g["passages"]:
        a,b,mode=edge["a"],edge["b"],edge["mode"]
        pair=frozenset((a,b))
        if len(pair)!=2 or mode not in PASSAGE["properties"]["mode"]["enum"] or not edge["basis"].strip():
            fail("Conflicting or untyped opening",a,b)
        modes=seen.setdefault(pair,set())
        if mode in modes or (modes and modes | {mode} != {"window","work"}):
            fail("Repeated or conflicting opening " + mode,a,b)
        modes.add(mode)
        for k in (a,b):
            if k in nodes:
                role=nodes[k]["role"]
                if mode!="work" and role not in MODES[mode]:
                    fail("Incompatible passage",a,b)
                if role=="staff" and mode in ("patient","open","supply","disposal"):
                    fail("Controlled circulation",a,b)
                if mode=="window" and k==b:
                    fail("Missing service counter",b)
            else:
                ob=c["destination_obligations"].get(k)
                if not ob:
                    fail("Unknown endpoint",k)
                if mode=="window" and k==b:
                    if not ob["patient_service_window"]:
                        fail("No commissioned patient service window",a,b)
                    continue
                if not set(MODES[mode])<=set(ob["roles"]):
                    fail("Unauthorized room access",k)
        if mode=="window" and (a not in nodes or nodes[a]["role"]!="patient"):
            fail("Counter requires patient frontage",a,b)
        if mode=="work":
            kinds={nodes[k]["role"] if k in nodes else role_of(c,k) for k in (a,b)}
            if {"waste","logistics"}<=kinds or ("waste" in kinds and "patient" in kinds):
                fail("Separate waste from clean and public traffic",a,b)
    for k,n in nodes.items():
        if n["role"] not in ROLES or not any(k in pair for pair in seen):
            fail("Unused or unknown circulation node",k)


def role_of(c,k):
    roles=c["destination_obligations"][k]["roles"]
    return next((r for r in roles if r!="staff"),"staff")


def physical_graph(c,g,layout):
    """Produce the same decode_graph inputs, with exactly the requested cuts and transit nodes."""
    sizes={}
    for row in layout.get("traffic_sizes",[]):
        k=row["node"]
        if k not in g["nodes"] or k in sizes or not row["basis"].strip():
            fail("Unknown or repeated net demand",k)
        check_size(row,k)
        sizes[k]=row
    primary=g["gates"][c["primary"]]["node"]
    hubs=[]
    for k,n in g["nodes"].items():
        role=n["role"]
        bounds=c["circulation"].get("limits",{})
        policies=[bounds.get(role,{}), bounds.get("primary",{}) if k==primary else {}, sizes.get(k,{})]
        clear=max(x.get("clear",0) for x in policies)
        minimum=max(x.get("minimum",0) for x in policies)
        if not layout.get("_connections_only") and (not clear or (k==primary and not minimum)):
            fail("Layout must justify clear width and primary arrival capacity",k)
        hubs.append(dict(id=k,name=k,group="public" if role=="patient" else "back",
                         minimum=minimum,maximum=c["buildable_area"],short=clear))
    pods=[]
    internal=[]
    for k,r in c["rooms"].items():
        wait=k if r["kind"]=="hall" else ""
        pods.append(dict(id="unit/"+k,rooms=k,waiting=wait,through=wait,distribution=""))
        if "patient" not in c["destination_obligations"][k]["roles"]:
            internal.append(k)
    rows=[dict(a=u,b=v,mode="open",basis="Topology public link") for u,v in g["public_links"]]+g["passages"]
    links=[dict(id=f"flow/{i}",a=e["a"],targets=e["b"],mode=e["mode"],basis=e["basis"]) for i,e in enumerate(rows)]
    access={}
    for e in rows:
        for k,other in [(e["a"],e["b"]),(e["b"],e["a"])]:
            if k in c["rooms"] and (k not in access or e["mode"]!="work"):
                access[k]=other
    lobby=next(h["minimum"] for h in hubs if h["id"]==primary)
    return lobby,hubs,links,pods,internal,access
