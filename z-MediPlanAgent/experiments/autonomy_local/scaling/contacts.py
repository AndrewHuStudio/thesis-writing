"""Bind declared clinical obligations to S proposals before any geometry search."""
from copy import deepcopy
from itertools import combinations

import networkx as nx

from core.tools import ToolError
from layout_engine.clinical09 import cases
from layout_engine.site import anchor_roles
from layout_engine.traffic import OPENINGS
from tools.floor_input import checked_graph
from tools.care09 import service_edges
from tools.traffic_intent import MODES
from .. import run
from ..feedback import duty_routes


def constraints(p):
    roles = anchor_roles(p)
    unresolved = [k for k,v in roles.items() if not v]
    if unresolved:
        raise ToolError("unknown_gate_role",str(unresolved))
    if set(roles.values()) != {"patient","staff","logistics","waste"}:
        raise ToolError("unsupported_gate_roles",str(roles))
    pairs = cases(p)
    # Only the commission09 contract explicitly requires paired machine controls.
    return dict(roles=roles, pairs=pairs,
                walls=[r for r in pairs if r["kind"]=="operation" and "commission09" in p],
                windows=[r for r in pairs if r["kind"]=="window"])


def check(b,d,policy):
    p,g = b["problem"],d["graph"]
    duty_routes(g)
    edges=g["relations"]
    gate_edges=[e for e in edges if e["type"]=="interface"]
    mode=dict(patient="patient",staff="work",logistics="supply",waste="disposal")
    for k,who in policy["roles"].items():
        matches=[e for e in gate_edges if e["b"]=="@"+k]
        if len(matches)!=1 or matches[0]["roles"]!=MODES[mode[who]]:
            raise ToolError("role",k)
    for kind,required in (("wall",policy["walls"]),("window",policy["windows"])):
        for pair in required:
            a,z=pair["a"],pair["b"]
            matching=[e for e in edges if (e["a"],e["b"])==(a,z) and e["type"]==kind]
            if len(matching)!=1 or matching[0]["level"]!="must" or matching[0]["roles"]!=MODES[kind]:
                raise ToolError("interface",str(pair))
            if kind=="wall" and any(e["type"] in OPENINGS and {e["a"],e["b"]}=={a,z} for e in edges):
                raise ToolError("ungranted_opening",str(pair))
    if set(p["rooms"]) - d["sizes"].keys() or any(d["sizes"][k]!=v for k,v in p["rooms"].items()):
        raise ToolError("register","changed room register")
    if checked_graph(b,g,d["sizes"])!=g:
        raise ToolError("binding","graph changed on readback")
    return dict(entrances=gate_edges,mandatory=[e for e in edges if e["type"] in ("wall","window")],
                room_permissions={k:[(e["type"],e["roles"]) for e in edges
                                 if e["b"]==k and e["type"] in OPENINGS] for k in p["rooms"]},
                ungranted=[r for r in policy["pairs"] if r not in policy["walls"]+policy["windows"]])


def transfer_candidates(g):
    # Only move a generated staff transfer. Never move a door required by the programme.
    hubs=sorted(k for k,v in g["nodes"].items() if v["group"] in {"public","back"})
    gates={e["b"]:e["a"] for e in g["relations"] if e["type"]=="interface"}
    occupied=[{e["a"],e["b"]}for e in g["relations"]]
    forbidden={gates["@logistics"],gates["@waste"]}
    for e in g["relations"]:
        if not (e["source"]=="topology" and e["type"]=="door" and e["roles"]==MODES["work"]
                and e["a"] in hubs and e["b"] in hubs and not e.get("requirements")):
            continue
        for x,y in combinations(hubs,2):
            if {x,y} in occupied or {x,y}==forbidden:
                continue
            if all(g["nodes"][u]["group"]=="public" for u in (x,y)):
                continue
            trial=deepcopy(g)
            new=next(t for t in trial["relations"] if t["id"]==e["id"])
            new.update(a=x,b=y,basis="候选受控工作门，禁止依赖洁污厅中转")
            yield trial,dict(before=e,after=new)


def generate(b,seed,policy):
    p=b["problem"]
    proposal=run.organize(b,seed)
    g=deepcopy(proposal["graph"])
    log=dict(transfers=[],windows=[],walls=[])
    for row in policy["walls"]:
        edge=dict(id="clinical/"+row["a"]+"/"+row["b"],a=row["a"],b=row["b"],
                  source="programme",basis=row["basis"],type="wall",level="must",roles=[])
        g["relations"].append(edge)
        log["walls"].append(edge)
    for row in policy["windows"]:
        a,z=row["a"],row["b"]
        matches=[e for e in g["relations"] if e["type"]=="window" and e["b"]==z]
        if len(matches)!=1 or g["nodes"][a]["kind"]!="waiting":
            raise ToolError("counter_scope",str(row))
        e=matches[0]
        log["windows"].append(dict(before=e.copy(),after=row))
        e.update(a=a,source="programme",basis=row["basis"])
        # Same waiting-side service policy as care09. No right through the counter.
        g["nodes"][a]["transit"]=True
    if "commission09" in p:
        service_edges(g,p)
    try:
        duty_routes(g)
    except ToolError as err:
        log["transfer_failure"]=str(err)
        choices=[]
        for trial,delta in transfer_candidates(g):
            try:
                duty_routes(trial)
                checked_graph(b,trial,proposal["sizes"])
            except ToolError:
                continue
            net=nx.Graph((e["a"],e["b"]) for e in trial["relations"] if e["type"] in OPENINGS)
            choices.append((sum(n*n for _,n in net.degree()),trial,delta))
        if not choices:
            raise ToolError("transfer_options","no permitted single transfer exchange")
        _,g,change=min(choices,key=lambda t:t[0])
        log["transfers"].append(change)
    d=proposal|dict(graph=checked_graph(b,g,proposal["sizes"]))
    log["readback"]=check(b,d,policy)
    return d,log
