"""Bounded reorganization of experiment-generated choices only."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
from math import dist
import networkx as nx

from core.tools import ToolError
from tools.floor_input import checked_graph


def signature(g, rooms):
    """Room door type, direction, users and multiplicity; locked edges stay exact."""
    fixed = []
    ports = []
    for e in g["relations"]:
        key = (e["id"], e["type"], tuple(e["roles"]), e["level"])
        if e["source"] != "topology" or e.get("requirements") or e["type"] == "interface":
            fixed.append((key, e))
        elif e["b"] in rooms:
            ports.append((key, e["b"], g["nodes"][e["a"]]["group"]))
    return fixed, ports


def duty_routes(g):
    """A work transfer must not depend on transiting a supply or disposal lobby."""
    gates = {e["b"]: e["a"] for e in g["relations"] if e["type"]=="interface"}
    restricted = {gates["@logistics"],gates["@waste"]}
    public = {k for k,v in g["nodes"].items() if v["group"]=="public"}
    net = nx.Graph((e["a"],e["b"]) for e in g["relations"] if "staff" in e["roles"])
    if net.has_edge(*sorted(restricted)):
        raise ToolError("transfer","clean and waste lobby transfer")
    safe = net.subgraph(public|{gates["@staff"]})
    if not nx.is_connected(safe):
        raise ToolError("transfer","staff depends on clean or waste transit")


def respond(b, d, trace):
    """Try linked changes and reject every failed permission or planarity check."""
    g = deepcopy(d["graph"])
    s = d["sizes"]
    p = b["problem"]
    rooms = p["rooms"]
    report = trace["insertion"]
    blocked = {k: v for k,v in report.items() if v["status"] == "INFEASIBLE"}
    pressure = Counter()
    affected = set(blocked)
    for k,v in blocked.items():
        pressure[v["via"]] += 1
        affected.update([v["via"], *v["sufficient_obstacles"]])
    receipt = dict(sender="local.geometry.probe", receiver="local.organization.respond",
                   fixed_hint_conflicts=blocked, reopen=sorted(affected),
                   changes=[], rejected=[], position_policy="all coordinates and grid axes free")
    if not blocked:
        return d, receipt
    hubs = sorted(k for k,v in g["nodes"].items() if v["group"] == "public")
    edges = g["relations"]
    eligible = {e["id"] for e in edges if e["source"]=="topology"
                and not e.get("requirements") and e["type"]!="interface"}
    frozen = signature(g, rooms)
    hints = trace["hint"]

    def center(k):
        x,y,u,v = hints[k]
        return ((x+u)/20, (y+v)/20)

    def load(a):
        perimeter = 4 * s[a]["area"] ** .5
        if a in hints:
            x,y,u,v = hints[a]
            perimeter = (u+v-x-y)/5
        return (sum(s[e["b"]]["short"] if e["b"] in rooms else e.get("width",1.1)
                    for e in edges if a in (e["a"],e["b"])) + 3*pressure[a])/perimeter

    def apply(e, a, z, cause):
        old = e.copy()
        e.update(a=a, b=z, basis=cause)
        try:
            checked_graph(b,g,s)
            duty_routes(g)
            if signature(g, rooms)!=frozen:
                raise ValueError("frozen endpoint or permission drift")
        except ToolError as exc:
            receipt["rejected"].append(dict(edge=e.copy(),reason=str(exc)))
            e.update(old)
            return False
        receipt["changes"].append(dict(before=old,after=e.copy(),reason=cause))
        return True

    # Reconnect a congested branch across its cut, never detach its rooms.
    tree = nx.Graph((e["a"],e["b"]) for e in edges if e["type"]=="open")
    options = []
    for e in edges:
        a,z = e["a"],e["b"]
        if e["id"] not in eligible or e["type"]!="open" or not {a,z}&affected:
            continue
        sub = tree.copy()
        sub.remove_edge(a,z)
        left = nx.node_connected_component(sub,a)
        for x in sorted(left):
            for y in sorted(set(hubs)-left):
                if (x,y)==(a,z) or not {x,y,a,z}<=hints.keys():
                    continue
                gain = load(a)+load(z)-load(x)-load(y)
                gain += (dist(center(a),center(z))-dist(center(x),center(y)))/30
                options.append((gain,e["id"],x,y))
    for gain,key,x,y in sorted(options, reverse=True):
        if gain>0 and apply(next(e for e in edges if e["id"]==key),x,y,
                            "重接受阻分支，分担公共接面负荷"):
            break

    # Work transfers may move between hubs. Supply and disposal permissions stay separate.
    for e in edges:
        a,z = e["a"],e["b"]
        if e["id"] not in eligible or z in rooms or e["roles"]!=["staff"]:
            continue
        if not {a,z}&affected or not {a,z}<=hints.keys():
            continue
        candidates = []
        for u,v in combinations(sorted(hints.keys()-rooms.keys()),2):
            if {u,v}=={a,z} or (u in hubs and v in hubs):
                continue
            if any({u,v}=={t["a"],t["b"]} for t in edges):
                continue
            gain = load(a)+load(z)-load(u)-load(v)
            gain += (dist(center(a),center(z))-dist(center(u),center(v)))/30
            if gain>0:
                candidates.append((gain,u,v))
        for _,u,v in sorted(candidates, reverse=True):
            if apply(e,u,v,"重选医护工作门，释放受阻交通段共墙"):
                break

    def service_cost(k,a):
        peers = [e["b"] for e in edges if e["a"]==a and e["b"] in rooms and e["b"]!=k]
        return load(a) - .18*sum(rooms[k]["service"]==rooms[x]["service"] for x in peers)

    for e in sorted(edges,key=lambda e:(e["b"] not in blocked,e["id"])):
        a,k = e["a"], e["b"]
        if e["id"] not in eligible or k not in rooms or k not in affected or a not in hubs:
            continue
        for z in sorted(hubs,key=lambda z:service_cost(k,z)):
            if z==a or service_cost(k,z)>=service_cost(k,a):
                break
            if apply(e,z,k,"阻塞及邻室共同换接，保留门窗属性与使用人群"):
                break
    revised = checked_graph(b,g,s)
    duty_routes(revised)
    if signature(revised,rooms)!=frozen:
        raise ValueError("frozen requirement drift")
    return d|dict(graph=revised),receipt
