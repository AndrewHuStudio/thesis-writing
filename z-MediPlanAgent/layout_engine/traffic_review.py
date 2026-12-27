"""Independent reconstruction from occupied rectangles and cut openings."""

from itertools import combinations
from math import dist
import networkx as nx
from shapely import union_all
from .metric_precision import same_axis, box
from .traffic import OPENINGS, ROLES
from .openings import common
from .boundaries import INTERIOR

FACES = "WSEN"


def touching(A, B, side=None, span=0):
    for a in A:
        for b in B:
            wall = common(a, b)
            if not wall or wall[3] - wall[2] < span - 1e-6:
                continue
            axis, c, _, _ = wall
            i = axis if same_axis(a[axis], c) else axis + 2
            if not side or FACES[i] == side:
                yield i, wall


def check_geometry(g, rooms, site, p, errors):
    size = site["size"]
    holes = site.get("holes", {})
    bounds = box(0, 0, *size)
    forbidden = union_all([box(*v) for v in holes.values()])
    rects = p["boxes"]
    if p.get("columns", []) != site.get("columns", []):
        errors.append("column drift")
    posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in site.get("columns", [])])
    areas = {}
    parts = {}
    assigned = []
    for k, s in rooms.items():
        ids = [k] + [f"{k}#{i}" for i in range(1, s.get("parts", 1))]
        assigned.extend(ids)
        if any(i not in rects for i in ids):
            errors.append("missing " + k)
            continue
        group = parts[k] = [rects[i] for i in ids]
        cells = [box(*r) for r in group]
        shape = union_all(cells)
        if not bounds.covers(shape) or shape.intersection(forbidden).area > 1e-6:
            errors.append("boundary " + k)
        if len(group) > 1:
            joined = nx.Graph()
            joined.add_nodes_from(ids)
            for a, b in combinations(ids, 2):
                if any(touching([rects[a]], [rects[b]], span=s["short"] + 0.19)):
                    joined.add_edge(a, b)
            if not nx.is_connected(joined):
                errors.append("disconnected " + k)
        net = shape.buffer(-INTERIOR, join_style="mitre").difference(posts)
        areas[k] = round(net.area, 4)
        if not s["area"] - 0.001 <= net.area <= s["cap"] + 0.001:
            errors.append(f"area {k} {areas[k]} outside {s['area']}..{s['cap']}")
        for l, b, r, t in group:
            dims = [r - l - 0.2, t - b - 0.2]
            if min(dims) < s["short"] - 1e-6 or max(dims) > min(dims) * s.get("aspect", 2.35) + 1e-6:
                errors.append("dimension " + k)
            if any(l < x < r and b < y < t for x, y in site.get("columns", [])):
                errors.append("free column " + k)
    if sorted(rects) != sorted(assigned):
        errors.append("unexpected or missing spaces")
    for a, b in combinations(rects, 2):
        if box(*rects[a]).intersection(box(*rects[b])).area > 1e-6:
            errors.append(f"overlap {a} {b}")
    from .boundaries import cavities

    shape = union_all([box(*v) for v in rects.values()])
    for gap in cavities(shape):
        if gap.difference(forbidden).area > 1e-6:
            errors.append("unassigned void " + str(gap.bounds))
    for k, r in holes.items():
        parts[k] = [r]
    return parts, areas


def contacts(e, parts, site):
    a, b = e["a"], e["b"]
    if a not in parts:
        return
    if b.startswith("@"):
        for r in parts[a]:
            for f in e.get("face", FACES):
                i = FACES.index(f)
                j = 1 - i % 2
                if not site.get("building") and not same_axis(r[i], site["size"][i - 2] if i >= 2 else 0):
                    continue
                limits = site.get("ports", {}).get(b)
                if limits is not None and f not in limits:
                    continue
                lo, hi = limits[f] if limits else (0, site["size"][j])
                yield i, (i % 2, r[i], max(r[j], lo), min(r[j + 2], hi))
    elif b in parts:
        yield from touching(parts[a], parts[b], e.get("face"))


def valid_cut(d, e, parts, site):
    if (d["a"], d["b"], d["kind"]) != (e["a"], e["b"], e["type"]) or sorted(d["roles"]) != sorted(
        e["roles"]
    ):
        return False
    width = d["width"]
    if not width >= e.get("width", 1.8 if d["kind"] == "open" else 1.1):
        return False
    p = d["point"]
    for i, (axis, c, l, h) in contacts(e, parts, site):
        if axis != d["axis"] or abs(p[axis] - c) > 1e-6:
            continue
        u = p[1 - axis]
        if min(u - l, h - u) < width / 2 + 0.23 - 1e-6:
            continue
        if any(
            abs(pt[axis] - c) < 0.65 and abs(pt[1 - axis] - u) < width / 2 + 0.26
            for pt in site.get("columns", [])
        ):
            continue
        return True
    return False


def distances(net, gate, transit):
    """Count edges only along permitted transit. Functional rooms are destinations."""
    ranks = nx.single_source_shortest_path_length(net.subgraph(transit | {gate}), gate)
    for k, length in list(ranks.items()):
        for neighbor in net[k]:
            ranks[neighbor] = min(ranks.get(neighbor, length + 1), length + 1)
    return ranks


def distribution_branches(net, waiting, transit, targets):
    if waiting not in net or waiting not in transit:
        return False
    options = {
        (v, target)
        for target in set(targets)
        for v in net[waiting]
        if v == target or v in transit and net.has_edge(v, target)
    }
    return any(a != c and b != d for (a, b), (c, d) in combinations(options, 2))


def review(g, rooms, site, p):
    errors = []
    relaxed = []
    parts, areas = check_geometry(g, rooms, site, p, errors)
    edges = {e["id"]: e for e in g["relations"]}
    graphs = {r: nx.Graph() for r in ROLES}
    ok = set()
    windows = set()
    # A duplicated ID or colliding opening cannot be a verified walkable cut.
    from collections import Counter
    invalid = {key for key, count in Counter(d["id"] for d in p["doors"]).items() if count > 1}
    for a, b in combinations(p["doors"], 2):
        if dist(a["point"], b["point"]) + 1e-6 < (a["width"] + b["width"]) / 2 + 0.10:
            errors.append(f"opening collision {a['id']} {b['id']}")
            invalid.update((a["id"], b["id"]))
    for d in p["doors"]:
        key = d["id"]
        e = edges.get(key)
        if not e or key in invalid or e["type"] not in OPENINGS or not valid_cut(d, e, parts, site):
            errors.append(f"invalid cut {key} {d['a']} {d['b']}")
            continue
        ok.add(key)
        if d["kind"] == "window":
            windows.update((role, d["a"], d["b"]) for role in d["roles"])
        else:
            for role in d["roles"]:
                graphs[role].add_edge(d["a"], d["b"])
    transit = {k for k, v in g["nodes"].items() if v.get("transit")}
    service = {}

    def check(e):
        a, b, t = e["a"], e["b"], e["type"]
        if a not in parts or (not b.startswith("@") and b not in parts):
            return False
        if t == "reachable" and "clinical_route" in e:
            from .clinical_routes import clinical_witness
            return bool(clinical_witness(g, e, ok))
        if t in OPENINGS:
            return e["id"] in ok
        if t in {"wall", "court", "exterior"}:
            return any(w[3] - w[2] >= e.get("width", 1.1) - 1e-6 for _, w in contacts(e, parts, site))
        if t == "no_wall":
            return not any(touching(parts[a], parts[b]))
        if t == "no_door":
            return not any(net.has_edge(a, b) for net in graphs.values())
        if t == "different_group":
            return g["nodes"][a]["group"] != g["nodes"][b]["group"]
        if t == "near":
            return all(
                max(abs(x[i] + x[i + 2] - y[i] - y[i + 2]) / 2 for i in (0, 1)) <= e["limit"] + 1e-6
                for x in parts[a]
                for y in parts[b]
            )
        for role in e["roles"]:
            net = graphs[role]
            if t == "different_path":
                if (
                    a not in net
                    or b not in net
                    or net.has_edge(a, b)
                    or set(net[a]) & set(net[b]) & transit
                    or (
                        "@main" in net
                        and role == "patient"
                        and not {a, b} <= distances(net, "@main", transit).keys()
                    )
                ):
                    return False
                continue
            if (role, a, b) in windows and t == "serves":
                continue
            allowed = net.subgraph(transit | {a, b})
            if a not in allowed or b not in allowed or not nx.has_path(allowed, a, b):
                return False
            if t == "serves" and not (
                net.has_edge(a, b)
                or a in transit
                and any(v in transit and net.has_edge(v, b) for v in net[a])
            ):
                return False
        return True

    for key, e in edges.items():
        if check(e):
            ok.add(key)
            if e["type"] == "serves":
                service.setdefault(e["a"], []).append(e["b"])
        else:
            msg = f"{key} {e['type']} {e['a']} {e['b']}"
            if e["level"] == "must":
                errors.append(msg)
            else:
                relaxed.append(
                    dict(id=key, reason="未在本次几何或角色图中落实 " + msg, source=e["source"])
                )
    patient = graphs["patient"]
    branches = {
        k: sorted(v for v in patient[k] if not v.startswith("@")) for k in transit if k in patient
    }
    for k, v in g["nodes"].items():
        if v.get("distribution") and not distribution_branches(patient, k, transit, service.get(k, [])):
            errors.append("distribution " + k)
    # Structural identity contains no lengths or compass directions. Boundary fit is separate.
    levels = {}
    for role, net in graphs.items():
        for gate in sorted(k for k in net if k.startswith("@")):
            levels[role + gate] = distances(net, gate, transit)
    faces = {}
    for d in p["doors"]:
        if d["id"] not in ok:
            continue
        for i, (axis, c, lo, hi) in contacts(edges[d["id"]], parts, site):
            if axis == d["axis"] and c == d["point"][axis] and lo <= d["point"][1 - axis] <= hi:
                faces[d["id"]] = FACES[i]
    return dict(
        errors=errors,
        areas=areas,
        verified=sorted(ok),
        relaxed=relaxed,
        service=service,
        levels=levels,
        faces=faces,
        branches=branches,
        access={role: sorted(map(sorted, net.edges)) for role, net in graphs.items()},
    )
