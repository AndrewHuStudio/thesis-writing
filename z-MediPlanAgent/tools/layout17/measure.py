"""As-built comparison in metres. Ignore room labels, global turns and reflections."""

from collections import Counter

import networkx as nx
import shapely as sh
from shapely.affinity import rotate, scale, translate

from tools.layout10.location import domain
from tools.layout15.measure import schedule


def mass(plan):
    return sh.union_all([sh.box(*r["box"]) for r in plan["rooms"]])


def distance(a, b):
    def zero(t):
        return translate(t, -t.centroid.x, -t.centroid.y)

    a, b = zero(a), zero(b)
    overlap = max(
        (a & rotate(s, k, origin=(0, 0))).area
        for s in [b, scale(b, -1, 1, origin=(0, 0))]
        for k in [0, 90, 180, 270]
    )
    return round(1 - overlap / (a.area + b.area - overlap), 5)


def paths(plan):
    nodes = [
        r["id"]
        for r in plan["rooms"]
        if r["kind"] in ("lobby", "vestibule", "hall", "corridor") and r.get("zone") != "back"
    ]
    graph = nx.Graph()
    graph.add_nodes_from(nodes)
    for d in plan["doors"]:
        a, b = d["spaces"]
        if a in graph and b in graph and d["role"] in ("patient", "all") and d["kind"] != "window":
            graph.add_edge(a, b)
    return graph


def signature(graph):
    # Collapse corridor subdivisons. Preserve parallel links by counting the original cycles.
    g = graph.copy()
    for k in list(g):
        if g.degree(k) == 2:
            a, b = tuple(g[k])
            if not g.has_edge(a, b):
                g.remove_node(k)
                g.add_edge(a, b)
    return g


def distinct(a, b):
    return not nx.is_isomorphic(signature(paths(a)), signature(paths(b)))


def facts(r):
    plan = r["plan"]
    q = r["review"]
    m = q["metrics"]
    walk = paths(plan)
    body = mass(plan)
    land = domain(plan["project"])
    outer = body.buffer(plan["outset"], join_style="mitre")
    voids = [sh.Polygon(h) for h in body.interiors]
    courts = [h for h in voids if not h.buffer(-2.7).is_empty and h.area > 40]
    # Island and narrow fissure measures include exterior notches. They are not a compliance test.
    loss = body.buffer(1.24, join_style="mitre").buffer(-1.24, join_style="mitre") - body
    entries = r["clearance"]["entries"]
    trips = q["journeys"]
    info = schedule(plan)["rooms"]
    zone = Counter()
    for t in plan["rooms"]:
        zone[t.get("function_zone", "unclassified")] += info[t["id"]]["sqm"]
    links = set()
    owner = {r["id"]: r.get("part") for r in plan["rooms"]}
    for a, b in walk.edges():
        if owner[a] != owner[b]:
            links.add(tuple(sorted([owner[a], owner[b]])))
    main = next(k for k, v in entries.items() if v["primary"])
    cols = [sh.box(*x["box"]).centroid for x in plan["grid"]["columns"]]
    post_gap = max(min(a.distance(b) for b in cols if a != b) for a in cols)
    public = [d for k, d in walk.degree() if d > 2]
    stations = sum(t["kind"] == "hall" for t in plan["rooms"])
    plate = plan.get("growth", {})
    return {
        "area_m2": round(outer.area, 2),
        "fill": round(body.area / body.envelope.area, 4),
        "domain_m2": round(land.area, 2),
        "land_share": round(outer.area / land.area, 4),
        "corners": len(body.simplify(0.01).exterior.coords) - 1,
        "margin_m": round(land.boundary.distance(outer), 3),
        "outside_m2": round((outer - land).area, 6),
        "main_approach_m": round(sh.LineString(entries[main]["approach"]).length, 2),
        "circulation": round(zone["Z14"] / zone.total(), 5),
        "zones_m2": {k: round(v, 2) for k, v in zone.items()},
        "courts_m2": [round(x.area, 2) for x in courts],
        "residual_m2": round(sum(x.area for x in voids if x not in courts), 2),
        "fissure_m2": round(loss.area, 2),
        "degrees": sorted(public),
        "junctions": len(public),
        "cycles": len(nx.cycle_basis(walk)),
        "public_edges": sorted([sorted(e) for e in walk.edges()]),
        "centres": stations,
        "services_m": m["service_max_m"],
        "parts": sorted(links),
        "columns": len(cols),
        "max_nearest_post_m": round(post_gap, 2),
        "pitch": plan["grid"]["pitch"],
        "turns": plate.get("turns", 0),
        "walks_m": m["outpatient_m"],
        "staff_wait": m["staff_wait"],
        "waste_public": m["waste_public"],
        "staff_cross_m": trips["contacts"].get("patient-staff", {}).get("shared_m", 0),
        "clean_dirty": trips["contacts"].get("waste-logistics", {}),
        "straight_m": m["straight"]["m"],
        "proposed": len(r["organization"]["proposed"]),
        "joint_supports": plan["grid"]["mode"],
        "clinic_count": m["clinics"],
        "rooms": len(plan["rooms"]),
    }


def penalty(f, g):
    low, _med, high = g["prior"]["box_fill"]
    dirty = f["clean_dirty"]
    return round(
        f["walks_m"]
        + 0.35 * f["main_approach_m"]
        + 0.6 * f["services_m"]
        + 270 * f["circulation"]
        + 1.15 * max(0, f["straight_m"] - 41)
        + 4.6 * f["staff_wait"]
        + 120 * f["waste_public"]
        + 0.5 * f["staff_cross_m"]
        + dirty.get("pairs", 0) * 7
        + 2 * dirty.get("shared_m", 0)
        + f["residual_m2"]
        + 2 * f["fissure_m2"]
        + 65 * max(0, low - f["fill"], f["fill"] - high),
        3,
    )
