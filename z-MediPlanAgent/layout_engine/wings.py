"""Scale by solving room banks locally and coordinating their variable edges on the parcel.
All sizing and placement are in decimetres. There are no site identifiers here.
"""

from itertools import pairwise
from math import ceil, sqrt

from ortools.sat.python import cp_model as cp
from shapely import box

from .packing import Conflict, distribute, split, widths, rotate
from .parcel import Parcel
from .site import anchors, approach_face, domain
from .openings import prepare, resolve_exterior, common, join_with_clearance
from .portals import arrivals
from .structure import network


def bank(p, services, depth, tie=False):
    rooms = p["rooms"]
    keys = [k for s in services for k in rooms if rooms[k]["service"] == s]
    if len(keys) < 2:
        raise Conflict("combine a single-room service with another department", services)
    best = None
    for shift in (0, -3, 3, -7, 7, -11, 11, -15, 15, -19, 19):
        if tie and shift:
            continue
        d = depth + shift
        sizes = {k: widths(rooms[k], d) for k in keys}
        if not all(sizes.values()):
            continue
        choice = split([[k] for k in keys], [sizes, sizes], 10000, 0, 10000, False)
        if not choice:
            continue
        width, cap, bands = choice
        area = sum(rooms[k]["area"] for k in keys)
        aspect = sum(max(0, sizes[k][0] / d - 2.5) ** 2 for k in keys)
        cost = (width * 2 * d / 100 / area - 1) * 10 + abs(shift) / 24 + aspect * 0.12
        item = (cost, d, width, cap, bands, sizes)
        if best is None or item[0] < best[0]:
            best = item
        if shift == 0 and best[0] < 2.5:
            break
    if not best:
        raise Conflict("no balanced bank at this depth; regroup or revise depth", services, depth / 10)
    return best[1:]


def solve(p, o, c):
    allowed = domain(p)
    turn = (approach_face(p, o["main"]) - 1) % 4
    parcel = Parcel(allowed)
    model = cp.CpModel()
    limits = [round(10 * v) for v in allowed.bounds]
    origin = [model.new_int_var(limits[i], limits[i + 2], "origin") for i in range(2)]
    score = []

    def absolute(expr):
        val = model.new_int_var(0, 1000000, "deviation")
        model.add_abs_equality(val, expr)
        return val

    # Align the main front with the public approach. Leave the specified setback clear.
    gate = anchors(p)[o["main"]]
    lateral = turn % 2
    score.append(5 * absolute(origin[lateral] - round(gate[lateral] * 10)))
    inward = 1 - lateral
    score.append(absolute(origin[inward] - round(gate[inward] * 10)))

    def admit(r):
        parcel.contain(model, rotate(r, turn), origin)

    branch = round(c["branch"] * 10)
    street = round(c["street"] * 10)
    depth = round(c["depth"] * 10)
    area = p["brief"]["lobby"]
    # The first pair shares the depth of the entrance node. Subsequent bars are independent.
    first = 2 * depth + branch
    hall_depth = min(first, ceil(sqrt(area) * 11) + 2)
    if depth < hall_depth < depth + branch:
        hall_depth = depth
    if first - hall_depth < 25:
        hall_depth = first
    hall = max(street, ceil((area * 1.005 + 0.35) * 100 / (hall_depth - 2)) + 2)
    segments = {0, hall_depth, first}
    runs = []
    for sign, wing in [(-1, o["left"]), (1, o["right"])]:
        y = 0
        previous = None
        for i, units in enumerate(wing):
            d, lo, hi, bands, sizes = bank(p, units, depth, i == 0)
            x = hall if i == 0 else street
            x = x - x // 2 if sign > 0 else x // 2
            length = model.new_int_var(lo, min(hi, ceil(lo * 1.08)), "frontage")
            end = x + length
            score.append(4 * (length - lo))
            if previous is not None:
                score.append(3 * absolute(previous - end))
            previous = end
            top = y + 2 * d + branch
            admit([x, y, end, top] if sign > 0 else [-end, y, -x, top])
            runs.append((sign, x, y, d, length, bands, sizes, units))
            y = top
            segments.add(y)
    last = max(segments)
    for y, v, size in [(0, first, hall), (first, last, street)]:
        if v > y:
            admit([-(size // 2), y, size - size // 2, v])
    model.minimize(sum(score))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 4
    solver.parameters.random_seed = 0
    if solver.solve(model) not in (cp.OPTIMAL, cp.FEASIBLE):
        raise Conflict(
            "no placement inside polygon; rebalance services or change depth",
            [round((r[1] + r[4].proto.domain[0]) / 10, 1) for r in runs],
            last / 10,
        )
    offset = list(map(solver.value, origin))
    plan = dict(boxes={}, kinds={}, groups={}, access={}, names={}, parts=[], campus=True)

    def put(k, r, kind, name, group):
        plan["boxes"][k] = [(v + offset[i % 2]) / 10 for i, v in enumerate(rotate(r, turn))]
        plan["kinds"][k] = kind
        plan["names"][k] = name
        plan["groups"][k] = group

    # Keep meaningful junctions as separate walk cells. Avoid thin slivers at staggered levels.
    cuts = [0, hall_depth]
    for v in sorted(segments):
        if v - cuts[-1] >= 40 and last - v >= 40 and v >= first:
            cuts.append(v)
    if last > cuts[-1]:
        cuts.append(last)
    if first != hall_depth and first != last and first not in cuts:
        cuts = sorted(set(cuts) | {first})
    for i, (y, top) in enumerate(pairwise(cuts)):
        width = hall if y < first else street
        put(
            "$hall" if not i else f"$sp{i}",
            [-(width // 2), y, width - width // 2, top],
            "hall" if not i else "corridor",
            "入口大厅" if not i else "公共联系",
            "public",
        )
    arrivals = {t["stops"][-2 if t["gate"] == "waste" else 1] for t in p["trips"] if t["gate"] != "main"}
    for i, (sign, x, y, d, length, bands, sizes, units) in enumerate(runs, 1):
        key = f"$arm{i}"

        def rect(a, b, u, v):
            return [a, b, u, v] if sign > 0 else [-u, b, -a, v]

        extent = solver.value(length)
        put(
            key,
            rect(x, y + d, x + extent, y + d + branch),
            "corridor",
            " · ".join(p["services"][s]["name"] for s in units) + "联系廊",
            key,
        )
        for b, band in enumerate(bands):
            # Place public first-contact rooms at the exposed end of the selected wing.
            band = sorted(band, key=lambda k: k in arrivals and p["rooms"][k]["service"] in o["to"].values())
            start = x
            bottom = y + b * (d + branch)
            for k, w in zip(band, distribute(extent, [sizes[k] for k in band])):
                room = p["rooms"][k]
                put(k, rect(start, bottom, start + w, bottom + d), "room", room["name"], room["service"])
                start += w
                plan["access"][k] = key
    return plan


def back_links(p, o, plan):
    """Give rear-facing service wings their own outdoor approach by extending an end landing."""
    face = (approach_face(p, o["main"]) + 2) % 4
    dim = face % 2
    boxes = plan["boxes"]
    target = {}
    for role, s in o["to"].items():
        hub = next(h for k, h in plan["access"].items() if plan["groups"][k] == s)
        target[role] = hub
        if approach_face(p, role) != face:
            continue
        # Only rear bars with a free edge can accept a landing.
        wall = [boxes[k][face] for k, h in plan["access"].items() if h == hub]
        y = (min if face < 2 else max)(wall)
        cross = 1 - dim
        for side in (cross, cross + 2):
            x = boxes[hub][side]
            if x in plan["boxes"]["$hall"][cross::2] or any(
                x in r[cross::2] for k, r in boxes.items() if k.startswith("$sp")
            ):
                continue
            width = 2.8
            u = round(x + (width if side >= 2 else -width), 1)
            lower, upper = sorted((x, u))
            start, stop = sorted((y, boxes[hub][(face + 2) % 4]))
            r = [start, lower, stop, upper] if dim == 0 else [lower, start, upper, stop]
            landing = box(*r)
            if any(landing.intersection(box(*other)).area > 1e-6 for other in boxes.values()):
                continue
            if not domain(p).covers(landing.buffer(0.19, join_style="mitre")):
                continue
            name = "$landing" + role
            boxes[name] = r
            plan["groups"][name] = hub
            plan["names"][name] = (
                next(a["label"] for a in p["layout_site"]["entrance_anchors"] if a["id"] == role) + "门厅"
            )
            plan["kinds"][name] = "corridor"
            target[role] = name
            break
    return target


def split_landing(p, plan, targets):
    """Two gates may reach one service branch. Reserve a wider landing only on exposed ends."""
    boxes = plan["boxes"]
    for hub in sorted(set(targets.values())):
        roles = [role for role, k in targets.items() if k == hub]
        if len(roles) < 2 or len({approach_face(p, k) for k in roles}) > 1:
            continue
        face = approach_face(p, roles[0])
        axis = face % 2
        r = boxes[hub]
        mid = (r[1 - axis] + r[3 - axis]) / 2
        x, y = sorted((r[face], round(r[face] + (3 if face >= 2 else -3), 1)))
        ext = 1.6 * len(roles)
        lo, hi = round(mid - ext, 2), round(mid + ext, 2)
        rect = [x, lo, y, hi] if axis == 0 else [lo, x, hi, y]
        shape = box(*rect)
        if any(shape.intersection(box(*other)).area > 1e-6 for other in boxes.values()):
            continue
        if not domain(p).covers(shape.buffer(0.19, join_style="mitre")):
            continue
        key = "$landing" + hub
        boxes[key] = rect
        plan["groups"][key] = hub
        plan["names"][key] = "保障交接厅"
        plan["kinds"][key] = "corridor"
        for role in roles:
            targets[role] = key


def detail(p, o, c):
    plan = solve(p, o, c)
    rects = plan["boxes"]
    targets = back_links(p, o, plan)
    split_landing(p, plan, targets)
    footprint, fit, join = prepare(p, o, plan, c["pitch"], None)
    spine = [k for k in rects if k.startswith("$sp") or k == "$hall"]
    for a, b in pairwise(spine):
        wall = common(rects[a], rects[b])
        join_with_clearance(join, a, b, "open", min(4.8, wall[3] - wall[2] - 0.4))
    for k in rects:
        if not k.startswith("$arm"):
            continue
        spans = []
        for s in spine:
            wall = common(rects[k], rects[s])
            if wall:
                spans.append((wall[3] - wall[2], s))
        if not spans:
            raise Conflict("no access to spine", k)
        width, s = max(spans)
        join_with_clearance(join, k, s, "open", min(3.2, width - 0.4))
    for k, hub in plan["access"].items():
        room = p["rooms"][k]
        work = room["zone"] in ("Z11", "Z12", "Z13")
        join_with_clearance(join, k, hub, "staff" if work else "public", 1.45 if room["area"] >= 45 else 1.1)
    for k in sorted(set(targets.values())):
        if k.startswith("$landing"):
            join_with_clearance(join, k, plan["groups"][k], "open", 1.6)
    arrivals(p, o | dict(targets=targets), plan, footprint, fit, network(plan))
    resolve_exterior(p, plan)
    return plan
