"""Public service territories, opposed wings, a courtyard, a gallery and a transverse wing."""

from itertools import product
from math import ceil

from tools.layout12.compose import passage, placed, transform

from .lateral import lateral
from .wards import inventory, snap, ward

FORMS = ("forum", "street", "ring", "court", "elbow", "twin")


def move(rows, pins, dx=0, dy=0, turn=0, flip=False):
    result = transform(rows, dx, dy, turn, flip)
    for r in result:
        if "axis" not in r:
            continue
        a = r["axis"]
        r["axis"] = (a + turn) % 2
        r["sign"] *= (-1 if flip and a else 1) * (-1 if (a + turn) % 4 >= 2 else 1)
    points = []
    for x, y in pins:
        if flip:
            y = -y
        for _ in range(turn):
            x, y = -y, x
        points.append((round(x + dx, 6), round(y + dy, 6)))
    return result, points


def frontage(g, frame, via, primary=False, med=False):
    w, f, step = frame["width"], frame["front"], frame["step"]
    dep = 5.4
    if med:
        rooms = g["imaging"] + g["laboratory"]
        edges = [0, f, w][: len(rooms) + 1]
        xs = edges
    elif primary:
        rooms = [
            g["vertical_core"][0],
            g["registration"][0],
            None,
            g["pharmacy_counter"][0],
            g["pharmacy"][0],
            g["vertical_core"][1],
        ]
        edges = [0, max(4.38, f - 3.9), f, w, w + 3.75, 2 * w - 4.8, 2 * w]
        xs = [0, f, w, w + f, 2 * w]
    else:
        rooms = [g["registration"][0], g["pharmacy_counter"][0], g["vertical_core"][0]]
        edges = [0, snap(f / 2, step), f, w]

        xs = [0, f, w]
    pins = list(product(xs, [-dep, 0])) if step else []
    rows = []
    for r, x, u in zip(rooms, edges, edges[1:]):
        box = (x, -dep, u, 0)
        if r is None:
            rows.append(dict(passage("windlock", "入口门斗", box, "vestibule"), axis=1, sign=-1))
        else:
            rows.append(placed(r, box, via=via, zone="service"))
    return rows, pins


def blocks(case, form, inner=False):
    if form not in FORMS:
        raise ValueError("Unknown form")
    n = len(case["departments"])
    k = len(case["centres"])
    m = k + 2
    # Select public-bearing slots and facing clinics as a single allocation.
    wing = int(form == "elbow")
    garden = int(form == "court")
    top = max(m, n - wing + garden if form == "street" else ceil((n + m + garden - wing) / 2))

    north = min(n - wing, top - garden)
    south = n - wing - north
    start = (top - 2) // 2
    slots = {start: "lobby", start + 1: "entrance"}
    free = [i for i in range(top) if i not in slots]
    for j in range(1, k):
        available = free
        if inner:
            dedicated = [
                a["point"][0] for a in case["project"]["layout_site"]["entrance_anchors"] if a.get("groups")
            ]
            avoid = {0 if value > 0 else top - 1 for value in dedicated}
            available = [i for i in free if i not in avoid] or free
        i = max(available, key=lambda i: (min(abs(i - q) for q in slots), i))
        free.remove(i)
        slots[i] = f"hub{j}"
    tech = min(free, key=lambda i: abs(i - (start + 0.5)))
    slots[tech] = "tech"
    free.remove(tech)
    directions = []
    indices = sorted(range(top), key=lambda i: abs(i - (start + 0.5)))
    gap = top // 2 if garden else None
    for i in indices:
        if i != gap and north:
            directions.append((i, "N"))
            north -= 1
        if i in free and south:
            directions.append((i, "S"))
            south -= 1
    if wing:
        directions.append((top, "E"))
    # Prioritise a named access group at the appropriate end of the street.
    groups = list(case["departments"])
    anchors = case["project"]["layout_site"]["entrance_anchors"]
    alloc = {}
    for a in anchors:
        for g in a.get("groups", []):
            if g not in groups:
                continue
            pair = (max if a["point"][0] > 0 else min)(directions)
            alloc[pair] = g
            directions.remove(pair)
            groups.remove(g)
    for z in case["centres"]:
        loc = next(i for i, v in slots.items() if v == z["id"])
        for g in z["groups"]:
            if g not in groups:
                continue
            pair = min(directions, key=lambda t: abs(t[0] - loc))
            alloc[pair] = g
            directions.remove(pair)
            groups.remove(g)
    return top, slots, gap, alloc


def assemble(case, frame, form, stitched):
    if form == "twin":
        from .twin import twin

        return twin(case, frame, stitched)
    top, slots, gap, alloc = blocks(case, form, frame.get("inner", False))
    w = frame["width"]
    step = frame["step"]
    stores = inventory(case)
    rows, pins = [], []

    def attach(block, *args, **kwargs):
        q, r = move(*block, *args, **kwargs)
        rows.extend(q)
        pins.extend(r)

    def way(key, name, box, kind="corridor"):
        rows.append(dict(passage(key, name, box, kind), axis=1, sign=1))

    h = max(6.9, ceil((case["project"]["lobby_min"] / (2 * w - 0.16) + 0.2) / 0.15) * 0.15)
    h = round(h, 6)
    # End vestibules reserve street entrances without cutting a service counter.
    extra = any(
        a["role"] in ("patient", "specialty") and not a.get("primary")
        for a in case["project"]["layout_site"]["entrance_anchors"]
    )
    if extra:
        way("street:west", "西入口厅", (-3.6, -h, 0, 0))
    limit = top * w
    if (
        top - 1 not in [i for i, t in alloc if t == "N"]
        and slots.get(top - 1) == "tech"
        and not stores["共享医技"]["laboratory"]
        and form != "elbow"
    ):
        limit -= w - frame["front"]
    if form != "elbow" and extra:
        way("street:east", "东入口厅", (limit, -h, limit + 3.6, 0))
    for i in range(top):
        v = slots.get(i, "")
        if v == "entrance":
            continue
        x = i * w
        if v == "lobby":
            way(v, "门诊大厅", (x, -h, x + 2 * w, 0), "lobby")
            attach(frontage(stores["综合服务"], frame, v, primary=True), x, -h)
        elif v.startswith("hub"):
            way(v, "区域服务厅" + v[3:], (x, -h, x + w, 0), "lobby")
            attach(frontage(stores["区域" + v[3:]], frame, v), x, -h)
        else:
            key = f"street{i}"
            way(key, "共享医技厅" if v == "tech" else "公共联系廊", (x, -h, min(x + w, limit), 0))
            if v == "tech":
                attach(frontage(stores["共享医技"], frame, key, med=True), x, -h)
        if step:
            pins.extend(product([x, x + frame["front"], min(x + w, limit)], [0, -h]))
            if v == "lobby":
                pins.append((x + w + frame["front"], 0))
    if gap is not None:
        x = gap * w
        side = 2.4
        neighbor = alloc.get((gap - 1, "N")) or alloc[gap + 1, "N"]
        odd = case["departments"][neighbor] % 2
        length = frame["consultation"] * 2 + (6.75 + frame["consultation"] if odd else 8.7)
        way("courtW", "内庭西廊", (x, 0, x + side, length))
        way("courtE", "内庭东廊", (x + w - side, 0, x + w, length))
        way("garden:gallery", "庭院连廊", (x, length, x + w, length + 3.6))
        if step:
            pins.extend(product([x, x + frame["front"], x + w], [0, length]))
    for j, ((i, direction), g) in enumerate(sorted(alloc.items())):
        style = {"ring": "ring", "forum": "front", "street": "middle", "court": "middle", "elbow": "core"}[
            form
        ]
        if form == "court" and direction == "S":
            style = "lateral"
        if form == "forum" and direction == "S":
            style = "lateral"
        if form == "ring" and direction == "S":
            style = "lateral"
        if form == "forum" and frame.get("lounge"):
            style = "lateral"
        block = (
            lateral(stores[g], frame, j, stitched)
            if style == "lateral" and case["departments"][g] >= 6
            else ward(stores[g], frame, j, style, stitched)
        )
        if direction == "E":
            attach(block, i * w, frame["depth"] + frame["aisle"] / 2 - h / 2, turn=3)
        else:
            attach(block, i * w, -h if direction == "S" else 0, flip=direction == "S")
    # Continue the short service facade line through opposed clinical units at the same datum.
    if step:
        for i, direction in alloc:
            if direction == "S":
                pins.extend((i * w + v, -h - 5.4) for v in [0, frame["front"], w])
    if form == "elbow" and step:
        # Share the concourse end supports across the transfer rather than doubling the piers.
        interface = top * w
        levels = sorted({round(y, 6) for x, y in pins if abs(x - interface) < 1e-5})
        keep = []
        for y in sorted(levels, key=lambda q: (q not in [0, -h, -h - 5.4], q)):
            if not any(abs(y - t) < 3 for t in keep):
                keep.append(y)
        pins = [(x, y) for x, y in pins if abs(x - interface) > 1e-5 or round(y, 6) in keep]
    return rows, sorted({(round(x, 6), round(y, 6)) for x, y in pins})
