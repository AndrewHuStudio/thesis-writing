"""Metrics for a stated schematic design scale, never a recovered survey."""

from math import sqrt
from itertools import product
from shapely import box, union_all, Point, LineString
from check import shapes
from redistribute import faces


def assumptions(brief):
    hub, hall, team, other = faces(brief)
    return dict(
        metres_per_unit=0.50,
        post=0.40,
        wall=0.20,
        clear_goal=1.80,
        public_clear=2.10,
        room_clear=1.00,
        service_clear=0.95,
        primary_passages=[hub, other],
    )


def access_size(brief, source, mode, design, nominal, step):
    # Illustrative simultaneous arrival at all public destinations plus
    # a service position. This is a design intent, not a code width.
    if mode == "main":
        concurrent = sum(a == source and kind == "public" for a, b, kind in brief["links"])
        load = concurrent * design["public_clear"]
        if any(brief["interfaces"][k] == "counter" for k in brief["graph"][source]):
            load += design["room_clear"]
        return max(nominal, 2 * round(load / step / 2))
    s = {
        "public": design["public_clear"],
        "patient": design["room_clear"],
        "staff": design["service_clear"],
        "service": design["service_clear"],
        "controlled": design["room_clear"],
    }
    return max(nominal, round(s.get(mode, 0) / step))


def net_spaces(plan, design):
    unit = design["metres_per_unit"]
    half = design["post"] / unit / 2
    inset = design["wall"] / unit / 2
    posts = union_all([box(x - half, y - half, x + half, y + half) for x, y in product(*plan["grid"])])
    return {k: g.buffer(-inset, join_style="mitre").difference(posts) for k, g in shapes(plan).items()}


def sections(rect, net, design):
    """Cross cuts at all critical wall and column faces along a leg.

    Skip the short wall return at a blind end. Where pieces meet, the
    complete floor polygon determines the clear cross section.
    """
    from shapely import get_coordinates, get_parts

    unit = design["metres_per_unit"]
    j = int(rect[3] - rect[1] > rect[2] - rect[0])
    t = 1 - j
    trim = design["post"] / unit / 2
    low, high = rect[j] + trim, rect[j + 2] - trim

    cuts = sorted({low, high} | {round(x[j], 7) for x in get_coordinates(net) if low < x[j] < high})
    for left, right in zip(cuts, cuts[1:]):
        if right - left < 1e-5:
            continue
        tick = (left + right) / 2

        def pt(v):
            return (v, tick) if j else (tick, v)

        section = net.intersection(LineString([pt(net.bounds[t] - 1), pt(net.bounds[t + 2] + 1)]))
        # In open halls a central post divides the span in two. Never add
        # their widths together; measure the wider clear alternative.
        seg = max(
            (
                z
                for z in get_parts(section)
                if z.length > 1e-7 and z.bounds[t + 2] > rect[t] and z.bounds[t] < rect[t + 2]
            ),
            key=lambda z: z.length,
            default=None,
        )
        if not seg:
            yield (0, None)
        else:
            yield round(seg.length * unit, 3), list(seg.coords)


def clear_width(rect, net, design):
    return min(sections(rect, net, design), key=lambda x: x[0])


def walks(net, doors, design):
    """Shortest indoor centre paths around columns and wall returns.

    Cross each door at its centre and account for the wall thickness.
    The measurement is a path length; clearance is reviewed separately.
    """
    import networkx as nx
    from shapely import get_coordinates, prepare

    unit = design["metres_per_unit"]
    inset = design["wall"] / unit / 2
    g = nx.Graph()

    def landing(d):
        x, y = d["point"]
        j = d["axis"]
        s = [x, y]
        for sign in (-1, 1):
            s[j] = d["point"][j] + sign * (inset + 1e-5)
            if net.covers(Point(s)):
                return tuple(s)
        raise AssertionError("door centre obstructed")

    points = [landing(d) for d in doors]
    corners = [tuple(v) for v in get_coordinates(net)]
    vertices = list(dict.fromkeys(points + corners))
    prepare(net)
    for i, a in enumerate(vertices):
        for b in vertices[i + 1 :]:
            e = LineString([a, b])
            if net.covers(e):
                g.add_edge(a, b, weight=e.length)
    lengths = nx.single_source_dijkstra_path_length(g, points[0])
    return [round((lengths[z] + 2 * inset) * unit, 3) for z in points[1:]]


def review(brief, plan, design):
    from collections import Counter

    hub, hall, team, other = faces(brief)
    unit = design["metres_per_unit"]
    net = net_spaces(plan, design)
    assert all(v.geom_type == "Polygon" and not v.is_empty for v in net.values()), "net connectivity"
    lanes = {}
    for k in brief["graph"]:
        lanes[k] = [clear_width(r, net[k], design)[0] for r in plan["parts"][k]]
    doors = plan["doors"]
    for d in doors:
        # Test the complete opening against pillars on both sides.
        i = d["axis"]
        j = 1 - i
        p = d["point"]
        for post in product(*plan["grid"]):
            gap = design["post"] / 2
            assert (
                abs(post[i] - p[i]) * unit >= gap + design["wall"] / 2 - 1e-7
                or (abs(post[j] - p[j]) - d["width"] / 2) * unit >= gap - 1e-7
            ), "jamb obstruction"
    entry = next(d for d in doors if d["mode"] == "main")
    link = next(d for d in doors if d["a"] == hall and d["b"] == hub)
    dental = [d for d in doors if d["a"] == hub and d["b"] in brief["graph"][hub]]
    interior = walks(net[hub], [link] + dental, design)
    (approach,) = walks(net[hall], [entry, link], design)
    counts = Counter((d["axis"], d["point"][d["axis"]]) for d in dental)
    grid = plan["grid"]
    x, y = entry["point"]
    bay = next((a, b) for a, b in zip(grid[0], grid[0][1:]) if a < x < b)
    landing = next(r for r in plan["parts"][hall] if r[0] < x < r[2] and r[1] == y)
    left = max(landing[0] + design["wall"] / unit / 2, bay[0] + design["post"] / unit / 2)
    right = min(landing[2] - design["wall"] / unit / 2, bay[1] - design["post"] / unit / 2)
    depth = min(grid[1][1], landing[3]) - design["post"] / unit / 2
    assert x - entry["width"] / 2 >= left - 1e-6 and x + entry["width"] / 2 <= right + 1e-6
    assert net[hall].buffer(1e-6).covers(box(left, y + design["wall"] / unit / 2, right, depth))
    return dict(
        widths=lanes,
        worst=max(counts.values()),
        serve_faces=len(counts),
        main=round(entry["width"] * unit, 3),
        apron=[left, y + design["wall"] / unit / 2, right, depth],
        approach=approach,
        inside=interior,
        walk_max=round(approach + max(interior), 2),
        walk_mean=round(approach + sum(interior) / len(interior), 2),
        max_bay=round(max(b - a for q in grid for a, b in zip(q, q[1:])) * unit, 2),
    )


def approach_doors(brief, plan, design):
    """Slide interior openings on their selected contacts to reduce walking.

    Preserve width, access, membership, the fixed geometry and post clearance.
    Recheck the result against the full graph outside this function.
    """
    from copy import deepcopy
    from statistics import mean

    hub, hall, team, other = faces(brief)
    unit = design["metres_per_unit"]
    inset = design["wall"] / unit / 2
    p = deepcopy(plan)
    doors = p["doors"]
    net = net_spaces(p, design)
    posts = list(product(*plan["grid"]))
    centre = next(d for d in doors if d["mode"] == "main")
    link = next(d for d in doors if d["a"] == hall and d["b"] == hub)
    dental = [d for d in doors if d["a"] == hub and d["b"] in brief["graph"][hub]]

    def samples(d):
        j = d["axis"]
        t = 1 - j
        x = d["point"]
        half = d["width"] / 2
        rr = [p["parts"][k][i] for k, i in d["pair"]]
        lo = max(z[t] for z in rr) + half + 0.4
        hi = min(z[t + 2] for z in rr) - half - 0.4
        trial = [lo + (hi - lo) * i / 6 for i in range(7)] if hi > lo else []
        for tick in sorted({x[t], *(round(z, 1) for z in trial)}):
            if any(abs(q[j] - x[j]) < 1.65 and abs(q[t] - tick) < half + 0.65 for q in posts):
                continue
            point = x.copy()
            point[t] = tick
            if all(net[k].distance(Point(point)) <= inset + 1e-6 for k, i in d["pair"]):
                yield d | dict(point=point)

    starts = list(samples(link)) or [link]
    choices = [list(samples(d)) or [d] for d in dental]
    join = walks(net[hall], [centre] + starts, design)
    best = None
    for start, initial in zip(starts, join):
        dist = walks(net[hub], [start] + [d for group in choices for d in group], design)
        paths = []
        selected = []
        for group in choices:
            pairs = list(zip(dist[: len(group)], group))
            length, opening = min(pairs, key=lambda a: a[0])
            paths.append(length)
            selected.append(opening)
            dist = dist[len(group) :]
        score = initial + 0.6 * mean(paths) + 0.4 * max(paths)
        if not best or score < best[0]:
            best = score, start, selected
    _, start, selected = best
    link.update(start)
    for d, v in zip(dental, selected):
        d.update(v)
    return p
