"""Layout12 measurements. Never infer metres from a raster or doors from polygon contact."""

from collections import Counter, defaultdict
from math import dist, hypot

import networkx as nx
import shapely as sh

from experiments.layout09.survey import cases, close
from experiments.layout11.survey import BINS, load_case
from experiments.layout11.survey_access import PUBLIC, network, waiting_labels
from experiments.layout11.survey_geometry import clusters, contacts, door_spans, shell

# Closed concordance for existing annotations. These labels never parse project instructions.
ROLE_CODES = {
    "unit": {"unit_interface", "open_interface", "exterior_interface"},
    "level": {"level_boundary"},
    "exit": {"egress", "stair_exit", "exit", "service_exit"},
    "patient": {"outpatient_main", "main_outpatient", "outpatient", "outpatient_entrance"},
    "secondary": {"side_outpatient"},
    "main": {"main", "main_entrance"},
    "public": {"public", "public_entrance", "pedestrian"},
    "side": {"secondary", "side", "side_entrance", "secondary_entrance"},
    "staff": {"staff", "staff_entrance", "staff_service"},
    "logistics": {"logistics", "logistics_entrance"},
    "service": {"service", "support", "support_entrance", "service_entrance"},
    "waste": {"waste", "waste_exit"},
    "emergency": {"emergency", "emergency_entrance", "emergency_rescue",
                  "emergency_resuscitation", "resuscitation", "rescue"},
    "ambulance": {"ambulance"},
    "specialty": {"pediatric", "pediatric_entrance", "specialty", "department", "department_specific",
                  "dedicated", "infectious", "fever", "intestinal", "imaging", "vip"},
    "inpatient": {"inpatient", "vip_inpatient", "inpatient_entrance", "inpatient_pedestrian"},
    "visitor": {"visitor", "visiting"},
}
INDEX = {code: role for role, codes in ROLE_CODES.items() for code in codes}
GATE_NAMES = {
    "patient": {"门诊主入口", "北侧门诊主入口", "门诊入口", "门诊出入口", "门诊共享大厅主入口",
                "门诊大厅西侧主入口", "首层门诊南侧主入口", "entrance for outpatients"},
    "waste": {"污物通道入口", "污物用房入口", "医疗废物间外门", "垃圾间外门", "垃圾存放外门",
              "垃圾收集间外门", "污物出口", "污梯入口", "医废间外门", "污物支持用房外门"},
    "ambulance": {"Ambulance Bay 气闸入口"},
    "inpatient": {"住院主入口", "出入院大厅主入口", "住院门厅独立入口"},
    "emergency": {"儿科急诊入口", "妇产科急诊入口", "急诊入口"},
}
LOBBY_NAMES = {"门诊大厅", "公共大厅", "入口大厅", "门诊大厅通行区", "门诊大厅南部", "公共大厅（中段）"}


def arrival_role(code, name):
    role = INDEX.get(code, "unknown")
    if role in {"unit", "level", "exit"}:
        return role
    for key, names in GATE_NAMES.items():
        if name in names:
            return key
    return role


def edge_flags(shapes, unit):
    """Touching a coherent annotation perimeter is only a proxy for façade access."""
    mass = close(sh.union_all(list(shapes.values())), 0.025 * unit)
    largest = max(sh.get_parts(mass), key=lambda p: p.area)
    if largest.area < 0.9 * mass.area:
        return dict.fromkeys(shapes)
    band = largest.exterior.buffer(0.05 * unit, quad_segs=2)
    return {
        key: None if not largest.covers(shape.representative_point())
        else int((shape.boundary & band).length >= 0.4 * unit)
        for key, shape in shapes.items()
    }


def through_public(graph, public, starts):
    """Count steps on verified access edges. A non-public destination can only terminate a trip."""
    origins = set(starts) & public
    result = dict.fromkeys(starts, 0)
    if origins:
        routes = nx.multi_source_dijkstra_path_length(graph.subgraph(public), sorted(origins), weight=None)
        result.update(routes)
        for key, hops in routes.items():
            for end in graph[key]:
                result[end] = min(result.get(end, hops + 1), hops + 1)
    return result


def distance_from(points, center, diagonal):
    return round(min(dist(pt, center) for pt in points) / diagonal, 6) if points else None


def door_axis(spans):
    if not spans:
        return None, None, None
    # Multiple annotated door leaves on the same bearing must not overweight a room.
    values = {(v["frontage_u"], v["depth_u"]) for v in spans}
    if len(values) != 1:
        return None, None, None
    (front, depth), = values
    return front, depth, round(depth / front, 5)


def entrances(annotations, graph, public, types, shapes, unit):
    result = []
    for r in annotations:
        key = r["target"]
        role = arrival_role(r["entrance_type"], r["name"])
        if r["source"] is not None or key not in types:
            raise ValueError(f"Invalid entrance {r['id']}")
        point = sh.Point(r["position_px"])
        hops = through_public(graph, public, [key])
        result.append({
            **r, "role": role, "first": types[key], "gap_u": round(point.distance(shapes[key].boundary)/unit, 5),
            "next": sorted(graph[key]), "next_types": sorted({types[k] for k in graph[key]}),
            "within_two": sorted({types[k] for k, d in hops.items() if 0 < d <= 2}),
        })
    return result


def measure(sample, access, sem, split):
    """Measure one complete annotation, retaining source IDs for every design inference."""
    zones = {k: node["functional_zone"] for k, node in sem.items()}
    annotation = load_case(sample, access, zones)
    raw = annotation["spaces"]
    by_id = {node["id"]: node for node in raw}
    for key, node in by_id.items():
        if any(node[k] != v for k, v in sem[key]["raw"].items()):
            raise ValueError(f"Raw field mismatch {sample['sample_id']}/{key}")
    indoor, polys, gardens, unit = cases(raw)
    inside = {node["id"]: poly for node, poly in zip(indoor, polys, strict=True)}
    shapes = inside | {node["id"]: sh.Polygon(node["polygon_px"]) for node in gardens}
    types = {key: node["type"] for key, node in sem.items()}
    public = {k for k, t in types.items() if t in PUBLIC}
    graph = nx.Graph()
    graph.add_nodes_from(types)
    graph.add_edges_from(access["access"])
    if set(graph) != set(types) or graph.size() != len(access["access"]):
        raise ValueError("Duplicate or unknown access")
    relations = annotation["relations"]
    entries = entrances([r for r in relations if r["type"] == "entrance"], graph, public, types, shapes, unit)
    lanes = graph.subgraph(inside)
    clinical = {k for k in inside if sem[k]["level"] == "room"}
    waiting = set(waiting_labels(indoor))
    lobby = {k for k in public if types[k] == "hall" and by_id[k]["name"] in LOBBY_NAMES}
    flow = network(lanes, types, clinical, waiting)
    morphology = shell(inside, gardens, unit)
    flags = edge_flags(inside, unit)
    walls = contacts(inside, unit)
    groups, links = clusters(lanes, inside, zones, walls)
    membership = {m: group for group in groups for m in group["members"]}
    openings = defaultdict(list)
    for door in door_spans(relations, lanes, inside, types, clinical, unit):
        openings[door["room"]].append(door)
    patient = [e for e in entries if e["role"] == "patient"]
    patient_points = [e["position_px"] for e in patient]
    lobby_centers = [shapes[k].centroid.coords[0] for k in lobby]
    patient_hops = through_public(graph, public, [e["target"] for e in patient])
    hall_hops = through_public(graph, public, lobby)
    envelope = sh.union_all(polys)
    x, y, a, b = envelope.bounds
    diagonal = hypot(a-x, b-y)
    nodes = []
    for key, r in by_id.items():
        obj = sem[key]
        kind = types[key]
        shape = shapes[key]
        group = membership.get(key)
        p, q = shape.centroid.coords[0]
        xy = [round((p - x) / (a - x), 6), round((q - y) / (b - y), 6)]
        eligible = (key in inside and obj["known"] == "confirmed"
                    and obj["level"] not in {"functional_block", "landscape"})
        tags = [kind]
        if key in waiting:
            tags.append("waiting")
        if key in lobby:
            tags.append("lobby")
        front, depth, aspect = door_axis(openings[key])
        connected = Counter(types[n] for n in graph[key])
        near_staff = {i for j in graph[key] if j in public for i in graph[j] if i != key}
        nodes.append({
            "id": key, "name": r["name"], "kind": kind, "raw_type": r["type"],
            "level": obj["level"], "known": obj["known"], "scope": obj["scope"], "zone": zones[key],
            "eligible": eligible, "tags": tags, "area_ratio": r.get("area_ratio"),
            "area": round(shape.area / unit**2, 6), "front": front, "depth": depth, "aspect": aspect,
            "fill": round(shape.area / shape.minimum_rotated_rectangle.area, 6), "xy": xy,
            "perimeter": flags.get(key), "entry_dist": distance_from(patient_points, (p, q), diagonal),
            "lobby_dist": distance_from(lobby_centers, (p, q), diagonal),
            "entry_hops": patient_hops.get(key), "lobby_hops": hall_hops.get(key),
            "group": group["id"] if group else None, "patch_dist": round(dist(xy, group["xy"]), 5)
            if group and len(group["members"]) > 1 else None,
            "semi_open": int(obj["level"] == "semi_open_space"),
            "open": int(obj["level"] in {"semi_open_space", "open_space"}),
            "direct_types": connected, "around": Counter(types[i] for i in sorted(near_staff)),
        })
    pairs = {
        "access": access["access"],
        **{t: [[r["source"], r["target"]] for r in relations if r["type"] == t]
           for t in ("service", "shared_wall")},
    }
    confirmed = {k for k, v in sem.items() if v["known"] == "confirmed" and k in inside}
    physical = {
        t: sorted({tuple(sorted((types[i], types[j]))) for i, j in edges
                   if i in confirmed and j in confirmed})
        for t, edges in pairs.items()
    }
    dims = morphology["0.05"]
    size = next(label for label, (lo, hi) in BINS.items() if lo <= len(clinical) <= hi)
    baseline = {
        "id": sample["sample_id"], "title": sample["project"], "split": split, "floor": sample["floor"],
        "category": sample["sample_class"], "status": sample["classification_status"],
        "size": size, "rooms": len(clinical), "objects_n": len(nodes), "u_px": round(unit, 6),
        "area_sum": round(sum(r.get("area_ratio", 0) for r in raw), 7),
        "unknown": sum(r["known"] == "unknown" for r in nodes),
        "gates": len(entries), "patient": len(patient), "lobby": len(lobby), "waiting": len(waiting),
        "main_share": dims["main_share"], "hull_fill": dims["hull_fill"],
        "clusters": len(groups), "wall_proxy": len(walls),
        "main_axis": len(flow["axis"]["path"]), "branches": flow["branches"],
        "cycles": flow["independent_cycles"], "courts": sum(g["type"] == "courtyard" for g in gardens),
        "public_area": round(sum(shapes[k].area for k in sorted(public)) / sum(g.area for g in polys), 6),
        "access_n": graph.size(), "service_n": len(pairs["service"]), "shared_wall_n": len(pairs["shared_wall"]),
    }
    return {**baseline, "objects": nodes, "entrances": entries, "edges": pairs, "pairs": physical,
            "raw_edges": Counter(r["type"] for r in relations),
            "kinds": sorted({types[k] for k in confirmed}),
            "geometry": morphology, "flow": flow, "patches": groups, "patch_links": links,
            "wall_candidates": walls}
