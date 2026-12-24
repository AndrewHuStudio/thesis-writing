"""Dimension an authored network of clinical ranges. Coordinates in local decimetres."""

from itertools import pairwise
from math import ceil
from collections import Counter
from ortools.sat.python import cp_model as cp
from shapely import Polygon, box, union_all
from .site import approach_face, domain, anchors
from .packing import Conflict, distribute
from .parcel import Parcel
from .wings import bank, split_landing
from .packing import rotate, widths
from .openings import join_with_clearance
from .openings import common, prepare, resolve_exterior
from .portals import arrivals
from .structure import network


def parse(p, rows, seams, rays):
    """An ordered cut through the graph lists units and the nodes that interrupt them."""
    if len(seams) != len(rows) - 1:
        raise Conflict("need one seam per adjacent pair")
    sections, seen, interfaces = [], [], []
    for i, row in enumerate(rows):
        parts, nodes = [], []
        for token in row["order"].split():
            if token.startswith("@"):
                if token in nodes:
                    raise Conflict("repeated node within range", token)
                parts.append(token)
                nodes.append(token)
            else:
                if not parts or isinstance(parts[-1], str):
                    parts.append([])
                parts[-1].append(token)
                seen.append(token)
        if not nodes or not any(isinstance(g, list) for g in parts):
            raise Conflict("each range needs a node and services", i + 1)
        sections.append(dict(parts=parts, load=row["load"]))
        interfaces.append(nodes)
    if interfaces[0].count("@main") != 1 or any("@main" in g for g in interfaces[1:]):
        raise Conflict("@main once in first range")
    links = []
    for i, (a, b) in enumerate(pairwise(interfaces)):
        nodes = [k for k in a if k in b]
        if not nodes or nodes != [k for k in b if k in a]:
            raise Conflict("adjacent ranges need common nodes in same order", i + 1, a, b)
        seam = seams[i]
        if seam["gap"] == 0 and seam["garden"]:
            raise Conflict("no enclosed courts at zero interval", i + 1)
        if len(seam["garden"]) != (len(nodes) - 1 if seam["gap"] else 0):
            raise Conflict("one named garden between each successive pair of bridges", i + 1, nodes)
        links.append(dict(**seam, nodes=nodes))
    used = set()
    for ray in rays:
        i = 0 if ray["edge"] == "front" else len(rows) - 1
        k = ray["at"]
        if k not in interfaces[i] or (i, k) in used or k == "@main":
            raise Conflict("invalid projecting wing root", k)
        used.add((i, k))
        seen.extend(ray["units"])
    target = Counter(list(p["services"]))
    if Counter(seen) != target:
        raise Conflict(
            "each service exactly once; missing / excess",
            list((target - Counter(seen)).elements()),
            list((Counter(seen) - target).elements()),
        )
    return sections, links


def section(p, row, depth, branch, street, scale):
    """Size all fronts before placement. A single-sided range may face either edge."""
    single = row["load"] != "both"
    sides = depth if isinstance(depth, tuple) else (depth, depth)
    span = (sides[0] if single else sum(sides)) + branch
    parts = []
    for g in row["parts"]:
        if isinstance(g, str):
            if g == "@main":
                w = max(street, ceil((p["brief"]["lobby"] * 1.008 + 0.45) * 100 / (span - 2)) + 2)
            elif g.startswith("@hall"):
                w = max(street, round(scale * 10))
            elif g.startswith("@sky"):
                w = max(street, round(scale * 14))
            else:
                w = street
            parts.append((g, w, w, None))
        elif "care" in p:
            from .units import faces

            parts.append((g, *faces(p, g, row, sides)))
        elif single:
            keys = [k for s in g for k, r in p["rooms"].items() if r["service"] == s]
            sizes = {k: widths(p["rooms"][k], depth) for k in keys}
            if not all(sizes.values()):
                raise Conflict("single bank depth", g)
            lo, hi = [sum(v[j] for v in sizes.values()) for j in range(2)]
            bands = (keys, []) if row["load"] == "front" else ([], keys)
            parts.append((g, lo, hi, (bands, sizes)))
        else:
            _, lo, hi, bands, sizes = bank(p, g, depth, True)
            parts.append((g, lo, hi, (bands, sizes)))
    return depth, span, parts


def options(p, row, c):
    depth, branch, street = [round(10 * c[k]) for k in ("depth", "branch", "street")]
    variants = []
    if "care" in p:
        from .units import depth_pairs

        failures = []
        for pair in depth_pairs(row, depth, c.get("balance", "fit")):
            try:
                variants.append(section(p, row, pair, branch, street, c["hub"]))
            except Conflict as exc:
                failures.append(str(exc))
        if not variants:
            raise Conflict("unit depth or interface conflict", row["parts"], failures[:2])
        return variants
    for step in (0, 3, -3, 6, -6, 10, -10, 14, -14, 18, -18):
        d = depth + step
        if not 36 <= d <= 86:
            continue
        try:
            variants.append(section(p, row, d, branch, street, c["hub"]))
        except Conflict:
            continue
    if not variants:
        raise Conflict("change depth, merge short groups or load one side", row["parts"])
    return variants


def solve(p, o, c):
    area = domain(p)
    turn = (approach_face(p, "main") - 1) % 4
    parcel = Parcel(area)
    m = cp.CpModel()
    cost = []
    terms, centres = {}, {}

    def add(name, expr):
        cost.append(expr)
        terms.setdefault(name, []).append(expr)

    def var(name="offset", low=-100000, high=100000):
        return m.new_int_var(low, high, name)

    def deviation(expr, w, name="network"):
        e = var("deviation", 0)
        m.add_abs_equality(e, expr)
        add(name, w * e)

    def contain(r):
        parcel.contain(m, rotate(r, turn))

    rows = []
    branch, street = [round(c[k] * 10) for k in ("branch", "street")]
    # A row's width and depth remain coupled to the feasible room frontages.
    for i, row in enumerate(o["sections"]):
        vs = options(p, row, c)
        choice = var("section", 0, len(vs) - 1)

        def take(values):
            t = var("dimension", min(values), max(values))
            m.add_element(choice, values, t)
            return t

        height = take([v[1] for v in vs])
        if "care" in p:
            d = take([sum(v[0]) // 2 for v in vs])
            penalty = take([sum(z[3][2] for z in v[2] if z[3]) for v in vs])
            add("rooms", penalty * (3 if c.get("balance") == "fit" else 2))
            deviation(d - round(c["depth"] * 10), 3, "depth")
            if p["care"].get("align", "free") != "free":
                pitch = round(c["pitch"] * 10)
                grid = take([min(abs(v[1] - n * pitch) for n in range(1, 5)) for v in vs])
                add("grid", grid * 2)
        else:
            d = take([v[0] for v in vs])
            deviation(d - round(c["depth"] * 10), 4)
        x, y = var(), var()
        start = x
        nodes = {}
        ends = []
        for j, g in enumerate(row["parts"]):
            lo = take([v[2][j][1] for v in vs])
            hi = take([v[2][j][2] for v in vs])
            w = var("front", 1)
            m.add(w >= lo)
            m.add(w <= hi)
            extra = 4 if "care" in p and p["care"]["version"] < 4 else 10
            add("extra_front", extra * (w - lo))
            if not isinstance(g, str):
                for service in g:
                    centres[service] = (2 * x + w, 2 * y + height)
            if isinstance(g, str):
                nodes[g] = (x, x + w)
                if g == "@main":
                    gate = rotate([*anchors(p)["main"]] * 2, (-turn) % 4)
                    deviation(2 * x + w - round(gate[0] * 20), 2)
                    deviation(y - round(gate[1] * 10), 1)
            ends.append(x + w)
            x = x + w
        for alias, centre in row.get("aliases", {}).items():
            nodes[alias] = nodes[centre]
        contain([start, y, x, y + height])
        add("length", x - start)
        rows.append((start, y, x, y + height, nodes, choice, vs, ends))
    care = p.get("care", {})
    for link in care.get("links", []):
        if care.get("version", 0) >= 5 or link["mode"] != "near":
            continue
        a, b = (p["rooms"][link[k]]["service"] for k in ("a", "b"))
        if a != b and a in centres and b in centres:
            for u, v in zip(centres[a], centres[b]):
                deviation(u - v, 2 if care["priority"] == "flow" else 1, "proximity")
    bridges = []
    for i, link in enumerate(o["joins"]):
        a, b = rows[i : i + 2]
        gap = round(link["gap"] * 10 * c["spacing"])
        if gap:
            gap = max(gap, street + 50)
        m.add(b[1] == a[3] + gap)
        if not gap:
            for face, idx in (("left", 0), ("right", 2)):
                if care.get("align") in ("both", face):
                    # A deep intentional setback is not an infinite alignment penalty.
                    delta, capped = var("seam", 0), var("step", 0, 40)
                    m.add_abs_equality(delta, a[idx] - b[idx])
                    m.add_min_equality(capped, [delta, 40])
                    add("wall", capped * 5)
        pair = []
        for name in link["nodes"]:
            sides = []
            for r in (a, b):
                x, u = r[4][name]
                pos = var("link")
                m.add(pos >= x)
                m.add(pos + street <= u)
                sides.append(pos)
            l, r = sides
            if not gap:
                m.add(l - r <= street - 20)
                m.add(r - l <= street - 20)
                deviation(l - r, 3)
            else:
                deviation(l - r, 5)
                for start in sides:
                    contain([start, a[3], start + street, b[1]])
                if pair:
                    for t in pair[-1]:
                        for s in sides:
                            m.add(s >= t + street + 60)
            pair.append(sides)
        bridges.append((gap, pair))
    wings = []
    for ray in o["rays"]:
        i = 0 if ray["edge"] == "front" else len(rows) - 1
        base = rows[i]
        a, b = base[4][ray["at"]]
        if "care" in p:
            candidates = options(p, dict(load="both", parts=[ray["units"]]), c)
            d, _, detail = min(candidates, key=lambda v: v[2][0][1] + 2 * v[2][0][3][2])
            _, w, _, data = detail[0]
            front, back = data[4] if len(data) > 4 else d
        else:
            d, w, _, bands, sizes = bank(p, ray["units"], round(c["depth"] * 10))
            front = back = d
            data = (bands, sizes)
        x = var("wing")
        m.add(x + front >= a)
        m.add(x + front + branch <= b)
        y = base[1] - w if ray["edge"] == "front" else base[3]
        u = x + front + back + branch
        contain([x, y, u, y + w])
        for prev, edge in zip(wings, o["rays"]):
            if edge["edge"] == ray["edge"]:
                if list(base[4]).index(ray["at"]) > list(base[4]).index(edge["at"]):
                    m.add(x >= prev[2] + 60)
                else:
                    m.add(u + 60 <= prev[0])
        wings.append((x, y, u, d, w, data, i))
    m.minimize(sum(cost))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = c.get("deterministic_budget", 1.2 if care else 0.45)
    status = solver.solve(m)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        raise Conflict(
            solver.status_name(status)
            + " rework offsets, node alignment or intervals; minimum individual spans m",
            [round(min(sum(z[1] for z in v[2]) for v in r[6]) / 10, 1) for r in rows],
            "minimum total depth excluding rays",
            (sum(min(v[1] for v in r[6]) for r in rows) + sum(g for g, _ in bridges)) / 10,
        )
    plan = build(p, o, c, turn, rows, bridges, wings, solver.value)
    if "care" in p:
        plan["solver"] = dict(
            status=solver.status_name(status),
            objective=solver.objective_value,
            bound=solver.best_objective_bound,
            seconds=round(solver.wall_time, 3),
            terms={k: sum(solver.value(x) for x in v) for k, v in terms.items()},
            deterministic_budget=solver.parameters.max_deterministic_time,
        )
        plan["edges"] = [[solver.value(r[j]) / 10 for j in (0, 2)] for r in rows]
    return plan


def build(p, o, c, turn, rows, bridges, wings, val):
    plan = dict(
        boxes={},
        kinds={},
        groups={},
        access={},
        names={},
        parts=[],
        campus=True,
        courts=[],
        links=[],
        nodes={},
    )
    branch, street = [round(c[k] * 10) for k in ("branch", "street")]

    def coords(r):
        return [t / 10 for t in rotate(r, turn)]

    def put(k, r, kind, name, group="public"):
        plan["boxes"][k] = coords(r)
        plan["names"][k] = name
        plan["kinds"][k] = kind
        plan["groups"][k] = group
        return k

    def rooms(
        key, x, y, w, d, load, bands, sizes, penalty=None, pockets=None, actual=None, *, vertical=False
    ):
        def rect(a, b, u, v):
            return [b, a, v, u] if vertical else [a, b, u, v]

        depths = actual or (d if isinstance(d, tuple) else (d, d))
        bottom = y + (0 if load == "back" else depths[0])
        units = list(dict.fromkeys(p["rooms"][k]["service"] for band in bands for k in band))
        put(
            key,
            rect(x, bottom, x + w, bottom + branch),
            "corridor",
            "·".join(p["services"][s]["name"] for s in units) + "廊",
            key,
        )
        for side, band in enumerate(bands):
            if not band:
                continue
            t = bottom + branch if side else y
            left = x
            for k, width in zip(band, distribute(w, [sizes[k] for k in band]), strict=True):
                room = p["rooms"][k]
                if pockets and k in pockets:
                    other, cut, spur, _ = pockets[k]
                    bay = "$bay:" + k
                    put(bay, rect(left, t, left + spur, t + depths[side]), "corridor", "单元短廊", key)
                    plan["links"].append([key, bay])
                    plan.setdefault("returns", {})[bay] = key
                    for rid, low, high in ((k, t, t + cut), (other, t + cut, t + depths[side])):
                        r = p["rooms"][rid]
                        put(rid, rect(left + spur, low, left + width, high), "room", r["name"], r["service"])
                        plan["access"][rid] = bay
                else:
                    put(
                        k,
                        rect(left, t, left + width, t + depths[side]),
                        "room",
                        room["name"],
                        room["service"],
                    )
                    plan["access"][k] = key
                left += width

    nodes = {}
    for i, (start, y, _, v, _, choice, vs, ends) in enumerate(rows):
        x, y, v = map(val, (start, y, v))
        d, _, parts = vs[val(choice)]
        path = []
        for j, ((g, _, _, detail), end) in enumerate(zip(parts, ends, strict=True)):
            u = val(end)
            if isinstance(g, str):
                key = "$hall" if g == "@main" else f"$node{i}_{j}"
                label = (
                    "入口大厅"
                    if g == "@main"
                    else (
                        "共享中庭" if g.startswith("@sky") else "次厅" if g.startswith("@hall") else "联系廊"
                    )
                )
                put(key, [x, y, u, v], "corridor" if label == "联系廊" else "hall", label)
                nodes[i, g] = key
                plan["nodes"][key] = g
            else:
                key = f"$run{i}_{j}"
                rooms(key, x, y, u - x, d, o["sections"][i]["load"], *detail)
            path.append(key)
            x = u
        plan["links"].extend(map(list, pairwise(path)))
        for alias, centre in o["sections"][i].get("aliases", {}).items():
            nodes[i, alias] = nodes[i, centre]
    for j, ((x, y, _, d, w, data, i), ray) in enumerate(zip(wings, o["rays"], strict=True)):
        key = f"$ray{j}"
        rooms(key, val(y), val(x), w, d, "both", *data, vertical=True)
        plan["links"].append([nodes[i, ray["at"]], key])
    for i, (gap, pair) in enumerate(bridges):
        y = val(rows[i][3])
        top = y + gap
        previous = None
        for j, ((l, r), name) in enumerate(zip(pair, o["joins"][i]["nodes"], strict=True)):
            a, b = val(l), val(r)
            lines = []
            if gap and a != b:
                low = y + (gap - street) // 2
                high = low + street
                lines = [
                    [a, y, a + street, low],
                    [min(a, b), low, max(a, b) + street, high],
                    [b, high, b + street, top],
                ]
            elif gap:
                lines = [[a, y, a + street, top]]
            path = [nodes[i, name]]
            for z, rect in enumerate(lines):
                path.append(put(f"$link{i}_{j}_{z}", rect, "corridor", "连廊"))
            path.append(nodes[i + 1, name])
            plan["links"].extend(map(list, pairwise(path)))
            if gap:
                # Reserve the full strip between the two designed bridge profiles.
                # This calculation has no access to the building outline or residual holes.
                profile = union_all([box(*line) for line in lines])
                if previous is not None:
                    span = box(previous.bounds[0], y, profile.bounds[2], top)
                    spaces = span.difference(union_all([previous, profile]))
                    middle = next(
                        g
                        for g in getattr(spaces, "geoms", [spaces])
                        if g.covers(box(previous.bounds[2] + 1, y + 1, profile.bounds[0] - 1, top - 1))
                    )
                    plan["courts"].append(
                        dict(
                            name=o["joins"][i]["garden"][j - 1],
                            outline=[coords([x, y, x, y])[:2] for x, y in middle.exterior.coords],
                        )
                    )
                previous = profile
    return plan


def detail(p, o, c):
    if "care" in o:
        care = o["care"]
        if care["version"] >= 5:
            care = care | dict(variable=c.get("balance") == "split")
        elif care["version"] >= 2:
            visits = Counter(k for t in p["trips"] for k in t["stops"] if k != "@")
            for link in care["links"]:
                if link["mode"] == "near":
                    visits.update([link["a"], link["b"]])
            care = care | dict(
                visits=visits,
                flow=c.get("balance") == "flow" or care["priority"] == "flow",
                variable=c.get("balance") == "split",
            )
        p = p | {"care": care}
    plan = solve(p, o, c)
    targets = {
        role: next(h for k, h in plan["access"].items() if plan["groups"][k] == s)
        for role, s in o["to"].items()
    }
    split_landing(p, plan, targets)
    footprint, fit, join = prepare(p, o, plan, c["pitch"], None)
    for a, b in plan["links"]:
        wall = common(plan["boxes"][a], plan["boxes"][b])
        if not wall:
            raise Conflict("broken network", a, b)
        join_with_clearance(join, a, b, "open", min(c["street"], wall[3] - wall[2] - 0.4))
    if "care" in o:
        from .clinical_access import connect

        connect(p, o["care"], plan, fit, join)
    else:
        for k, h in plan["access"].items():
            room = p["rooms"][k]
            staff = room["zone"] in ("Z11", "Z12", "Z13")
            join_with_clearance(
                join, k, h, "staff" if staff else "public", 1.45 if room["area"] >= 45 else 1.1
            )
    for k in sorted(set(targets.values())):
        if k.startswith("$landing"):
            join_with_clearance(join, k, plan["groups"][k], "open", 1.6)
    arrivals(p, o | dict(targets=targets), plan, footprint, fit, network(plan))
    resolve_exterior(p, plan)
    return plan
