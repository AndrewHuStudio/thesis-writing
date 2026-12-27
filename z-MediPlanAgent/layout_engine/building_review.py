"""Frozen brief, road approach, actual access, floor and post study checks."""

from math import dist
from itertools import combinations
import networkx as nx
from shapely import Polygon, union_all, LineString, Point
from .metric_precision import box
from .boundaries import enclosure, column_audit
from .clinical_access import role
from .openings import exterior_errors
from .site import domain, anchors, approach_face
from .traffic import validate_graph
from .traffic_review import review


def itineraries(p, g, plan, check, errors):
    transit = {k for k, v in g["nodes"].items() if v.get("transit")}
    legs = {}
    for trip in p["trips"]:
        who = role(trip["role"])
        net = nx.Graph(check["access"][who])
        stops = ["@" + trip["gate"] if k == "@" else k for k in trip["stops"]]
        for d in plan["doors"]:
            if d["kind"] == "window" and who in d["roles"] and d["id"] in check["verified"]:
                net.add_edge(d["a"], "$" + d["b"])
                stops = ["$" + k if k == d["b"] else k for k in stops]
        paths = legs[trip["id"]] = []
        for a, b in zip(stops, stops[1:]):
            network = net.subgraph(transit | {a, b})
            if a not in network or b not in network or not nx.has_path(network, a, b):
                errors.append(f"{trip['id']} {who} disconnected {a} {b}")
            else:
                paths.append(nx.shortest_path(network, a, b))
    return legs


def check_posts(plan, shape, errors):
    cols = plan["columns"]
    report = column_audit(plan)
    pitch = plan["reference_pitch"]
    if not 6 <= pitch <= 9 or report["door_hits"] or report["free_posts"]:
        errors.append("wall column coordination")
    refs = {
        (i, j): (x, y)
        for i, x in enumerate(plan["grid"][0])
        for j, y in enumerate(plan["grid"][1])
        if shape.covers(Point(x, y))
    }
    if len(cols) != len(refs) or not cols:
        errors.append("incomplete post grid")
        return report
    shifts = [dist(q, v) for q, v in zip(refs.values(), cols)]
    spans = []
    ids = dict(zip(refs, cols))
    for (i, j), a in ids.items():
        for dim, key in enumerate(((i + 1, j), (i, j + 1))):
            if key not in ids:
                continue
            b = ids[key]
            spans.append(dist(a, b))
            if b[dim] - a[dim] < 4.2 - 1e-6 or dist(a, b) > pitch + 0.600001:
                errors.append(f"bay {a} {b}")
    if (
        not spans
        or max(shifts) > pitch / 2 + 1e-6
        or any(dist(a, b) < 0.36 for a, b in combinations(cols, 2))
    ):
        errors.append("post spacing")
    return report | dict(max_shift=max(shifts), max_bay=max(spans, default=None), bays=len(spans))


def staff_access(g, check, errors):
    net = nx.Graph(check["access"]["staff"])
    staff_gates={e["b"]for e in g.get("relations",[]) if e["type"]=="interface"
                 and (e.get("entrance_role")=="staff" or e.get("staff_arrival"))} or {"@staff"}
    transit={k for k,v in g["nodes"].items()if v.get("transit")}|staff_gates
    if not staff_gates<=set(net):
        errors.append("missing staff entrance")
        return []
    reached=set().union(*(nx.node_connected_component(net.subgraph(transit),gate)for gate in staff_gates))
    missing = sorted(
        k
        for k, v in g["nodes"].items()
        if v["kind"] != "court" and k not in reached and (k not in net or not set(net[k]) & reached)
    )
    errors.extend("staff access " + k for k in missing)
    return sorted(reached)


def audit(p, g, sizes, plan):
    validate_graph(g)
    if plan.get("version") != "orthogonal/1":
        raise ValueError("unknown geometry version")
    rects = plan["boxes"]
    shape = union_all([box(*r) for r in rects.values()])
    errors = []
    if shape.geom_type != "Polygon":
        errors.append("disconnected footprint")
    if not domain(p).covers(shape.buffer(0.16, join_style="mitre")):
        errors.append("setback")
    for x, y in plan["columns"]:
        if not domain(p).covers(box(x - 0.18, y - 0.18, x + 0.18, y + 0.18)):
            errors.append("post setback")
    entries = [d | dict(kind="entry") for d in plan["doors"] if d["kind"] == "interface"]
    if sorted(d["b"][1:] for d in entries) != sorted(anchors(p)):
        errors.append("gate set")
    for d in entries:
        k = d["b"][1:]
        face = approach_face(p, k)
        pt = d["point"]
        if (
            not d.get("path")
            or d["path"][0] != anchors(p)[k]
            or d["path"][-1] != pt
            or d["axis"] != face % 2
            or rects[d["a"]][face] != pt[face % 2]
            or shape.boundary.distance(Point(pt)) > 1e-6
            or LineString(d["path"]).relate_pattern(shape, "T********")
        ):
            errors.append("approach " + k)
    if not errors:
        errors.extend(exterior_errors(p, plan | dict(doors=entries)))
    yards = {}
    for i, yard in enumerate(plan.get("courts", [])):
        region = Polygon(yard["outline"])
        l, b, u, v = region.bounds
        short, long = sorted([u - l, v - b])
        adjacent = [
            k for k, r in rects.items() if box(*r).boundary.intersection(region.boundary).length >= 2.4
        ]
        if (
            region.intersection(shape).area > 1e-6
            or region.boundary.difference(shape.boundary).length > 1e-6
            or short < 7.6 - 1e-6
            or long > short * 2.35
            or region.envelope.area - region.area > 1e-6
            or not any(g["nodes"][k]["group"] == "public" for k in adjacent)
        ):
            errors.append("court " + str(i))
        yards[f"yard{i}"] = region.bounds
    site = dict(size=domain(p).bounds[2:], building=True, holes=yards, columns=plan["columns"])
    if not set(p["rooms"]) <= rects.keys() or set(sizes) != set(g["nodes"]):
        errors.append("program")
    frozen = sizes | p["rooms"]
    check = review(g, frozen, site, plan)
    contract=p.get("source_contract")
    primary=contract["primary"] if contract else "main"
    lobby = next((d["a"] for d in entries if d["b"] == "@"+primary), None)
    if check["areas"].get(lobby, 0) < p["brief"]["lobby"]:
        errors.append("lobby")
    env = enclosure(plan | dict(doors=entries))
    from .floor_policy import envelope_errors
    errors.extend(envelope_errors(env, p["gross"]))
    posts = check_posts(plan, shape, errors)
    legs = itineraries(p, g, plan, check, errors)
    from .patient_access import missing

    windows = [(d["a"], d["b"]) for d in plan["doors"]
               if d["kind"] == "window" and "patient" in d["roles"] and d["id"] in check["verified"]]
    via = {k for k, v in g["nodes"].items() if v.get("transit")}
    if contract:
        from .role_access_audit import role_errors
        errors.extend(role_errors(p,g,plan,check))
        if g.get("explicit_passages"):
            from .floor_check import passage_errors
            errors.extend(passage_errors(plan,g,sizes))
            from .floor_policy import public_spans, span_excess
            spans=public_spans(dict(pitch=plan["reference_pitch"],clear_span=p["traffic_design"].get("single_span",[])))
            dm={k:[v*10 for v in r] for k,r in rects.items()}
            errors.extend("single span "+k for k,_,_ in span_excess(dm,spans))
        patient_gates=["@"+k for k,a in contract["entrances"].items()if a["role"]=="patient"]
    else:
        errors.extend("patient access " + k for k in missing(p, nx.Graph(check["access"]["patient"]), via, windows))
        patient_gates=["@main"]
    public = nx.Graph(check["access"]["patient"]).subgraph(
        [k for k, v in g["nodes"].items() if v["group"] == "public"] + patient_gates
    )
    if (
        not public
        or not nx.is_connected(public)
        or len(public) != len(patient_gates) + sum(v["group"] == "public" for v in g["nodes"].values())
    ):
        errors.append("public disconnected")
    check["staff_transit"] = staff_access(g, check, errors)
    for d in plan["doors"]:
        for k in (d["a"], d["b"]):
            if k not in rects:
                continue
            landing = list(d["point"])
            i = d["axis"]
            landing[i] += 0.4 if rects[k][i] == landing[i] else -0.4
            segment = LineString([box(*rects[k]).centroid, landing, d["point"]])
            if any(
                segment.intersects(box(x - 0.18, y - 0.18, x + 0.18, y + 0.18))
                for x, y in plan["columns"]
            ):
                errors.append("blocked centre line " + d["id"])
    check["errors"].extend(errors)
    return check | dict(enclosure=env, posts=posts, legs=legs, public=sorted(map(sorted, public.edges)))


def measured(p, intent, plan):
    from .validation import geometry_id

    if intent.get("version") != "traffic/1" or intent["graph"]["version"] != intent["version"]:
        raise ValueError("wrong traffic intent")
    g = intent["graph"]
    targets = intent.get("area_policy")
    if targets is not None:
        from .programme_area import effective

        original = p
        p = effective(original, targets)
        if any(intent["sizes"].get(k) != r for k, r in p["rooms"].items()):
            raise ValueError("planning room mismatch")
    a = audit(p, g, intent["sizes"], plan)
    if targets is not None and not a["errors"]:
        from .programme_area import deviations

        main = next(e["a"] for e in plan["doors"] if e["b"] == "@main")
        a["area_deviations"] = deviations(original, a["areas"], main)
    if "concept" in intent:
        from .floor_concept import failures, owner

        c = intent["concept"]
        a["errors"].extend(failures(c, plan, g))
        for gate, units in c["catchments"].items():
            who = (p["source_contract"]["entrances"][gate]["role"] if p.get("source_contract")else
                   "patient" if gate == "main" else gate)
            reached = a["levels"].get(who + "@" + gate, {})
            served = {owner(g, k) for k in reached if k in g["nodes"]}
            a["errors"].extend(f"unserved {gate} {u}" for u in units if u not in served)
    patient_gates=["patient@"+k for k,e in p["source_contract"]["entrances"].items()if e["role"]=="patient"] if p.get("source_contract")else ["patient@main"]
    public_reach=set().union(*(set(a["levels"].get(gate,{}))for gate in patient_gates))
    exposed = set(intent.get("internal", [])) & public_reach
    if exposed:
        a["errors"].append("patient access to restricted work areas " + str(sorted(exposed)))
    total = sum(a["areas"].values())
    traffic = sum(v for k, v in a["areas"].items() if g["nodes"][k]["kind"] == "traffic")
    if any(t["id"] == "T18" for t in p["trips"]) or "emergency" in anchors(p):
        a["errors"].append("critical transfer not verified")
    return a | dict(
        plan_id=geometry_id(plan),
        net=round(total, 3),
        footprint=a["enclosure"]["shell_m2"],
        traffic_ratio=round(traffic / total, 4) if total else None,
        transfer=dict(status="unverified" if "emergency" in anchors(p) else "not_applicable"),
    )

