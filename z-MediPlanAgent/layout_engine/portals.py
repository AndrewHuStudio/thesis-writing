"""Choose a buildable door using road direction and internal service access."""

from math import dist
import networkx as nx
from shapely import LineString
from .openings import point, outside
from .site import anchors, clinical_group, approach_face, redline
from .packing import Conflict


def actual(k):
    return "$hall" if k == "FOY" else k


def destinations(p, o, plan):
    yield "main", o["main"], "$hall", 2.2
    if p.get("campus"):
        for role, target in o["targets"].items():
            yield role, role, target, 1.8 if role in ("emergency", "inpatient") else 1.25
        return
    seen = {}
    for service, key in o["entries"].items():
        if key == o["main"]:
            continue
        g = clinical_group(p, plan["parts"], service)
        if g in seen:
            if seen[g] != key:
                raise Conflict("two approaches for one split group", g)
            continue
        seen[g] = key
        target = next(
            plan["access"][k]
            for k, r in p["rooms"].items()
            if r["kind"] == "consultation" and r["service"] == service and plan["groups"][k] == g
        )
        yield "split:" + g, key, target, 1.5
    for role in ("staff", "waste"):
        yield role, o[role], actual(o[role + "_at"]), 1.3


def arrival_span(o, role, target, a, b, axis, p):
    if p.get("campus") and role in o["targets"]:
        ends = anchors(p)
        sharing = sorted(
            (
                k
                for k, v in o["targets"].items()
                if v == target and approach_face(p, k) == approach_face(p, role)
            ),
            key=lambda k: ends[k][1 - axis],
        )
        if role in sharing and len(sharing) > 1 and b - a >= 1.71 * len(sharing):
            i = sharing.index(role)
            step = (b - a) / len(sharing)
            return a + i * step, a + (i + 1) * step
        return a, b
    """Leave usable space for both work arrivals even if only one face is exposed."""
    if (
        not o.get("programme")
        or role != "staff"
        or target != actual(o["staff_at"])
        or o["staff_at"] != o["waste_at"]
        or b - a < 3.6
    ):
        return a, b
    ends = anchors(p)
    mid = (a + b) / 2
    return (a, mid) if ends[o["staff"]][1 - axis] < ends[o["waste"]][1 - axis] else (mid, b)


def arrivals(p, o, plan, footprint, fit, graph):
    boxes = plan["boxes"]
    plan["entries"] = {}
    centres = {k: ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) for k, r in boxes.items()}
    structural = o.get("care", {}).get("version", 0) >= 5
    if not structural:
        for a, b in graph.edges:
            graph[a][b]["length"] = dist(centres[a], centres[b])
    for role, key, target, width in destinations(p, o, plan):
        anchor = anchors(p)[key]
        public = role not in ("staff", "waste")
        allowed = graph.subgraph(k for k in graph if not public or plan["kinds"][k] != "staff")
        if target not in allowed:
            raise Conflict("restricted arrival", target)
        if structural:
            costs = dict.fromkeys(sorted(nx.node_connected_component(allowed, target)), 0)
        else:
            costs = nx.single_source_dijkstra_path_length(allowed, target, weight="length")
        choices = []
        for k, inside in costs.items():
            if "units" in o and k != target and plan["groups"][k] != "public":
                continue
            if role == "main" and k != target:
                continue
            if role == "waste" and k in p["rooms"]:
                continue
            r = boxes[k]
            for dim in range(2):
                for val in r[dim::2]:
                    low, high = r[1 - dim :: 2]
                    side = LineString([point(dim, val, u) for u in (low, high)])
                    exposed = side.intersection(footprint.exterior)
                    for seg in getattr(exposed, "geoms", [exposed]):
                        if seg.length < width + 0.46:
                            continue
                        a, b = sorted(t[1 - dim] for t in (seg.coords[0], seg.coords[-1]))
                        first = arrival_span(o, role, k, a, b, dim, p)
                        for low, high in dict.fromkeys([first, (a, b)]):
                            try:
                                door = fit(k, "@" + role, (dim, val, low, high), "entry", width)
                                break
                            except Conflict:
                                pass
                        else:
                            continue
                        plan["doors"].pop()
                        face = approach_face(p, key)
                        faces_road = dim == face % 2 and val == r[face]
                        penalty = 0 if structural else inside * 1.35 + dist(door["point"], centres[k]) * 0.3
                        cost = (k != target, not faces_road, penalty)
                        if "units" in o:
                            cost = (k != target, k == "$hall" and role != "main", not faces_road)
                        elif p.get("campus"):
                            cost = (not faces_road, k != target, penalty)
                        choices.append((cost, door))
        for _, door in sorted(choices, key=lambda t: t[0]):
            try:
                path = outside(footprint, anchor, door["point"], redline(p))
            except Conflict:
                continue
            door.update(anchor=key, path=path)
            break
        else:
            raise Conflict("expose an arrival face", role, target)
        plan["doors"].append(door)
        plan["entries"][role] = dict(anchor=key, space=door["a"], target=target)


def realized(p, o, plan):
    errors = []
    opened = {frozenset([d["a"], d["b"]]) for d in plan["doors"] if d["kind"] == "open"}
    for a, b in [*o["links"], *o["attach"].items()]:
        if frozenset((actual(a), actual(b))) not in opened:
            errors.append(f"lost design link {a} {b}")
    for role, key, target, width in destinations(p, o, plan):
        gates = [d for d in plan["doors"] if d["b"] == "@" + role and d.get("anchor") == key]
        if len(gates) != 1 or role == "main" and gates[0]["a"] != target:
            errors.append("arrival mismatch " + role)
    if o["court_at"] and not plan.get("court"):
        errors.append("missing reserved court")
    return errors
