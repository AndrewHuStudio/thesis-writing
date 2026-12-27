"""Independent acceptance against the frozen registered commission, not solver status."""
import json
from collections import defaultdict
from itertools import combinations, pairwise
from pathlib import Path

import networkx as nx
from shapely import LineString, box, union_all

from layout_engine.boundaries import INTERIOR
from layout_engine.building_review import audit
from layout_engine.clinical_routes import clinical_witness
from layout_engine.floor_check import passage_errors
from layout_engine.journeys import endpoint, guide, length
from layout_engine.openings import common

PREFLIGHT = Path(__file__).resolve().parent / "preflight/study.json"


def strip(rect, columns):
    """Widest straight clear band parallel to the long axis, net of posts and walls."""
    i = 0 if rect[2]-rect[0] >= rect[3]-rect[1] else 1
    j = 1-i
    start, end = rect[j]+INTERIOR, rect[j+2]-INTERIOR
    blocked = sorted((q[j]-.18, q[j]+.18) for q in columns
                     if rect[i]+INTERIOR-.18 < q[i] < rect[i+2]-INTERIOR+.18)
    width = 0
    for lo, hi in blocked:
        if lo < end and hi > start:
            width = max(width, lo-start)
            start = max(start, hi)
    return round(max(width, end-start), 5)


def aperture(plan, d, verified):
    """Clip the cut itself to its host wall and subtract any crossing post face."""
    a, b = d["a"], d["b"]
    i, j = d["axis"], 1-d["axis"]
    wall = plan["boxes"][a]
    low, high = wall[j], wall[j+2]
    if b in plan["boxes"]:
        other = plan["boxes"][b]
        low, high = max(low, other[j]), min(high, other[j+2])
    at, mid, width = d["point"][i], d["point"][j], d["width"]
    lo, hi = max(low, mid-width/2), min(high, mid+width/2)
    for q in plan["columns"]:
        if abs(q[i]-at) <= .18:
            if q[j] < mid:
                lo = max(lo, q[j]+.18)
            else:
                hi = min(hi, q[j]-.18)
    return dict(clear_m=round(max(hi-lo, 0), 6), cut_m=width,
                wall_m=round(high-low, 6), verified=d["id"] in verified)


def network(plan, nodes, verified, role):
    """Verified door centres only. Non-transit spaces may occur at stops only."""
    graph = nx.Graph()
    ports = defaultdict(list)
    points = {}
    for d in plan["doors"]:
        if d["id"] not in verified or role not in d["roles"] or d["kind"] == "window":
            continue
        name = d["id"]
        points[name] = d["point"]
        for k in (d["a"], d["b"]):
            if k.startswith("@"):
                graph.add_edge(k, name, start=k, points=[d["point"]], cost=0, space=k)
            else:
                ports[k].append(name)

    if points.keys() & nodes.keys():
        raise ValueError("ambiguous door and room IDs")
    for k, ids in ports.items():
        def landing(key):
            door = points[key].copy()
            r = plan["boxes"][k]
            for axis in (0, 1):
                if abs(door[axis]-r[axis]) < 1e-6:
                    door[axis] += .4
                elif abs(door[axis]-r[axis+2]) < 1e-6:
                    door[axis] -= .4
            return door

        pairs = combinations(ids, 2) if nodes[k].get("transit") else ()
        for u, v in (*pairs, *((k, key) for key in ids)):
            a = endpoint(plan, k) if u == k else landing(u)
            path = guide(plan, k, a, landing(v))
            path = ([] if u == k else [points[u]]) + path + [points[v]]
            graph.add_edge(u, v, start=u, points=path, space=k, cost=length(path))
    return graph, set(points)


def leg(net, a, b, posts):
    graph, doors = net
    path = nx.shortest_path(graph.subgraph(doors | {a, b}), a, b, weight="cost")
    points, cuts, cells = [], [], []
    for u, v in pairwise(path):
        edge = graph[u][v]
        section = edge["points"]
        if edge["start"] != u:
            section = section[::-1]
        if points and section[0] != points[-1]:
            raise ValueError("discontinuous indoor route")
        points.extend(section[1:] if points else section)
        cells.append(edge["space"])
        if v in doors:
            cuts.append(len(points)-1)
    if len(points) > 1 and posts.intersects(LineString(points)):
        raise ValueError("indoor route intersects a post")
    return dict(start=a, end=b, spaces=cells, doors=path[1:-1], points_m=points,
                indoor_m=round(length(points), 3),
                to_last_door_m=round(length(points[:cuts[-1]+1]), 3),
                door_to_door_m=round(length(points[cuts[0]:cuts[-1]+1]), 3))


def routes(plan, graph, frozen, check):
    posts = union_all([box(x-.18, y-.18, x+.18, y+.18) for x, y in plan["columns"]])
    nets, trips, clinics = {}, {}, {}
    for trip in frozen["journeys"]:
        who = trip["role"]
        if who not in nets:
            nets[who] = network(plan, graph["nodes"], check["verified"], who)
        stops = ["@"+trip["gate"] if k == "@" else k for k in trip["stops"]]
        legs = [leg(nets[who], a, b, posts) for a, b in pairwise(stops)]
        trips[trip["id"]] = dict(role=who, stops=stops, legs=legs,
                                 indoor_m=round(sum(length(t["points_m"]) for t in legs), 3))
    for witness in check["clinical_witnesses"].values():
        if witness:
            w, *_, dest = witness["patient"]
            clinics[dest] = leg(nets["patient"], w, dest, posts)
    check.update(routes=trips, waiting_to_consult=clinics,
                 max_waiting_to_consult_door_m=max((r["door_to_door_m"] for r in clinics.values()), default=None),
                 max_waiting_centre_to_consult_door_m=max((r["to_last_door_m"] for r in clinics.values()), default=None))


def source_checks(row, frozen, base, result):
    plan, graph = row["plan"], row["graph"]
    original = base["compiled"]
    edges = {e["id"]: e for e in graph["relations"]}
    verified, errors = set(result["verified"]), result["errors"]
    if row["source"] != frozen["source_contract_sha256"] or row["binding"] != base["intent"]["binding"]:
        errors.append("source or organization binding mismatch")
    if row["rooms"] != frozen["rooms"] or frozen != original["problem"]["source_contract"]:
        errors.append("schedule or frozen commission mismatch")
    for k, node in graph["nodes"].items():
        if k in frozen["rooms"]:
            use = frozen["rooms"][k]["kind"]
            if node["kind"] != ("waiting" if use == "hall" else "room") or (use != "hall" and node.get("transit")):
                errors.append("room use or transit mismatch " + k)
        elif node["kind"] != "traffic" or not node.get("transit"):
            errors.append("unscheduled functional space " + k)

    result.update(shared_walls_m={}, clinical_witnesses={})
    for old in original["graph"]["relations"]:
        if old["level"] != "must" or not (old["type"] in {"interface", "wall"} or "clinical_route" in old):
            continue
        key = old["id"]
        edge = edges.get(key, {})
        fields = ("a", "b", "type", "roles", "level", "clinical_route", "face", "primary", "entrance_role")
        if (key not in verified or any(edge.get(k) != old.get(k) for k in fields)
                or edge.get("width", 0) < old.get("width", 0)):
            errors.append("missing or weakened source obligation " + key)
        a, b = old["a"], old["b"]
        if old["type"] == "wall":
            wall = common(plan["boxes"][a], plan["boxes"][b])
            result["shared_walls_m"][key] = round(wall[3]-wall[2], 5) if wall else 0
            if result["shared_walls_m"][key] < old["width"]:
                errors.append("required wall " + key)
        elif "clinical_route" in old:
            witness = clinical_witness(graph, old, verified)
            result["clinical_witnesses"][key] = witness
            if not witness:
                errors.append("missing controlled clinical route " + key)
        else:
            spec = original["sizes"][a]
            if not spec["area"]-.001 <= result["areas"][a] <= spec["cap"]+.001 or result["clear_widths_m"][a] < spec["short"]:
                errors.append("arrival size " + a)
    for pair, kind, roles, width in (
        *[(p, "door", {"staff"}, 1.1) for p in frozen["source"]["local_rules"]["work_doors"]],
        *[(p, "open", {"staff","patient"}, 1.8) for p in base["intent"]["public_links"]]
    ):
        if not any(d["id"] in verified and edges[d["id"]]["level"] == "must" and d["kind"] == kind
                   and {d["a"], d["b"]} == set(pair) and set(d["roles"]) == roles and d["width"] >= width
                   for d in plan["doors"]):
            errors.append(f"missing {kind} {pair}")


def audit_row(row, frozen):
    base = json.loads(PREFLIGHT.read_text(encoding="utf8"))
    p = base["compiled"]["problem"]
    plan, graph, sizes = row["plan"], row["graph"], row["sizes"]
    if not (set(frozen["rooms"]) <= set(plan["boxes"]) == set(sizes) == set(graph["nodes"])):
        return dict(errors=["incomplete rooms or different graph, schedule and geometry"], verified=[])
    result = dict(errors=[], verified=[])
    try:
        result = audit(p, graph, sizes, plan)
        result["engine_errors"] = result["errors"].copy()
        result["passage_errors"] = passage_errors(plan, graph, sizes)
        result["errors"].extend(result["passage_errors"])
        result["clear_widths_m"] = {k: strip(r, plan["columns"]) for k, r in plan["boxes"].items()}
        result["area_deviation"] = {
            k: dict(net_m2=result["areas"][k], target_m2=r["area"],
                    delta_m2=round(result["areas"][k]-r["area"], 4),
                    fraction=round(result["areas"][k]/r["area"]-1, 6))
            for k, r in frozen["rooms"].items()}
        result["openings"] = {d["id"]: aperture(plan, d, result["verified"])
                              for d in plan["doors"]}
        for key, cut in result["openings"].items():
            if cut["clear_m"] + 1e-6 < cut["cut_m"]:
                result["errors"].append("obstructed cut " + key)
        source_checks(row, frozen, base, result)
        routes(plan, graph, frozen, result)
    except (ValueError, KeyError, StopIteration, nx.NetworkXException) as exc:
        result["errors"].append(f"review {type(exc).__name__}: {exc}")
    return json.loads(json.dumps(result, allow_nan=False))
