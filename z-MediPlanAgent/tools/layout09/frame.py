"""Opposed frontages and optional transverse departments, all pinned to one public space."""

import shapely as sh
from tools.layout08.cells import Block
from .services import arrival
from .integrity import envelope


def bank(local, service, rng):
    out = list(local)
    out.insert(rng.randint(0, len(out)), service)
    return out


def span(items):
    return sum(p.width for p in items)


def aperture(child):
    return max(
        (
            (x, c)
            for k, (x, y, c, d) in child.parts
            if y == 0 and k in (child.host, "brief:" + child.host + ":1")
        ),
        key=lambda v: v[1] - v[0],
    )


def turn(block, p, left, width, depth, offset):
    a, b = aperture(p)
    x1, x2 = (a, b) if left else (p.width - b, p.width - a)
    # A return must meet the public space directly. Slide within that constraint.
    y = max(2100 - x2, min(offset, depth - 2100 - x1))
    if min(y + x2, depth) - max(y + x1, 0) < 2000:
        return False
    block.place(p, -p.height if left else width, y, 1 if left else 3)
    return True


def partition(z, pools, rear, rng, round_number):
    n = len(pools)
    k = rng.choice([0, 1, 2, 2] if n == 2 else [0, 0, 1, 1, 2])
    k = min(k, n)
    order = rng.sample(range(n), n)
    cap = order[:k]
    regular = order[k:]
    protected = rng.choice(rear)
    # Reserve the actual usable width of the counter frontage, then share the available
    # area across the two sides. A department can switch both its side and its dimensions.
    split = min(
        range(len(regular) + 1),
        key=lambda j: abs(
            protected.width
            - 19700
            + sum(z.pods[t].area ** 0.5 * 1100 * (1 if i < j else -1) for i, t in enumerate(regular))
        ),
    )
    if rng.random() < 0.15:
        split = rng.randrange(len(regular) + 1)
    selected = {}
    for i in order:
        target = protected.height if i in regular[:split] else 18300
        # Control of frontage and depth is reversible. Choose a fresh realization after
        # examining the adjacent rear wall, not the first frozen local optimum.
        opts = rng.sample(pools[i], min(4, len(pools[i])))
        selected[i] = min(
            opts, key=lambda p: abs(p.height - target) + rng.random() * 8500 + 260 * p.note["score"]
        )
    north = bank([selected[t] for t in regular[:split]], protected, rng)
    low = [selected[t] for t in regular[split:]]
    target = span(north) - span(low)
    if k == 2 and not 15700 <= target <= 23500:
        return
    front = arrival(z, target, rng.random() < 0.5)
    if not front:
        return
    south = bank(low, front, rng)
    diff = span(north) - span(south)
    if k == 2 and diff:
        return
    if abs(diff) > 14200:
        return
    end = k == 1 and rng.random() < 0.5
    w = max(span(north), span(south))
    depth = rng.choice([3200, 3400, 3600])
    block = Block(w, depth, "foyer", names={"foyer": "门诊大厅"})
    # Centre the stagger where possible. If an end is occupied, that end must be flush.
    fraction = (1 if end else 0) if k else rng.choice([0, 0.5, 1])
    offsets = [round((w - span(row)) * fraction) for row in (north, south)]
    block.put("foyer", 0, 0, w, depth)
    for j, row in enumerate((north, south)):
        x = offsets[j]
        for p in row:
            if p is front:
                for key, (a, b, c, d) in p.parts:
                    block.put(key, a + x, b - p.height, c - a, d - b)
                block.links.extend(p.links)
                block.names.update(p.names)
                block.outside.update(
                    {key: [(x + u, v - p.height) for u, v in line] for key, line in p.outside.items()}
                )
            else:
                block.place(p, x, depth if j == 0 else -p.height, j * 2)
            x += p.width
    for j, index in enumerate(cap):
        left = j == 0 and not end
        p = selected[index]
        preferred = [
            (depth - p.width) // 2,
            depth + north[0 if left else -1].height - p.width,
            -south[0 if left else -1].height,
        ]
        if not turn(block, p, left, w, depth, rng.choice(preferred)):
            return
    block.outside = {
        a["id"]: block.outside[a["id"]]
        for a in [z.roles["patient"]] + [r for k, r in z.roles.items() if k != "patient"]
    }
    block.note = dict(
        north=[v.host for v in north],
        south=[v.host for v in south],
        offsets=offsets,
        turn_in=cap,
        span=w,
        depth=depth,
        front_width=front.width,
        asked=target,
        back=protected.note,
        cells={p.host: p.note for p in selected.values()},
        cycle=round_number,
    )
    return block


def preliminary(block, z):
    # Low-cost first pass. Use area conservation as a check; compute exact exterior later.
    rooms = {r.id: r for r in z.rooms}
    a = b = 10**9
    c = d = -(10**9)
    area = 0
    halls = []
    clinics = []
    for key, (x, y, r, s) in block.parts:
        a = min(x, a)
        b = min(y, b)
        c = max(r, c)
        d = max(s, d)
        area += (r - x) * (s - y)
        if key in rooms:
            t = rooms[key]
            if t.kind == "hall":
                halls.append(((x + r) / 2, (y + s) / 2))
            if t.kind == "consultation":
                clinics.append((x, y, r, s))
    px, py = [sum(v) / 2 for v in zip(*next(iter(block.outside.values())))]
    walk = [(abs(px - x) + abs(py - y)) / 1000 for x, y in halls]
    fraction = area / ((c - a) * (d - b))
    exposed = sum(x == a or y == b or r == c or s == d for x, y, r, s in clinics)
    return (
        95 * (1 - fraction)
        + 0.016 * area / 1e6
        + max(walk)
        + sum(walk) / len(walk) * 0.53
        - 1.3 * exposed
    )


def geometry(block, z):
    geom = sh.box(*[list(v) for v in zip(*(t for _, t in block.parts))])
    mass = sh.union_all(geom).simplify(0)
    if (
        mass.geom_type != "Polygon"
        or (mass.interiors and "reserve" not in block.note)
        or abs(sh.area(geom).sum() - mass.area) > 1
    ):
        return
    from shapely.affinity import scale

    m = envelope(scale(mass, 0.001, 0.001, origin=(0, 0)))
    room = {r.id: r for r in z.rooms}
    frontage = 0
    occupied = 0
    near = []
    for (key, coords), g in zip(block.parts, geom):
        if key not in room:
            continue
        occupied += g.area
        if room[key].kind == "consultation" and mass.exterior.intersection(g).length >= 1800 - 1e-6:
            frontage += 1
        if room[key].kind == "hall":
            near.append((key, g.centroid.coords[0]))
    p, q = next(iter(block.outside.values()))
    walks = [abs((p[0] + q[0]) / 2 - x) / 1000 + abs((p[1] + q[1]) / 2 - y) / 1000 for k, (x, y) in near]
    access = [g for (k, _), g in zip(block.parts, geom) if k == "returnway"]
    edge = sh.union_all(access).boundary
    contacts = sum(
        edge.intersection(g).length >= 2000
        for (k, _), g in zip(block.parts, geom)
        if k.startswith("pod")
    )
    m.update(
        external=frontage,
        contacts=int(contacts),
        traffic=1 - occupied / mass.area,
        estimate=max(walks) + sum(walks) / len(walks) * 0.65,
    )
    return m


def loss(m):
    return (
        125 * m["setback_fraction"]
        + 52 * m["excess"]
        + m["slit8"] * 1.35
        + 4 * m["slit1"]
        + m["steps"] * 1.6
        + 180 * m["traffic"]
        - 1.55 * m["external"]
        + m["estimate"] * 0.86
        - 6 * m["contacts"]
    )
