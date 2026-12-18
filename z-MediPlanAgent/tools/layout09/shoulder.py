"""Turn the protected service axis against a shared departmental boundary."""

from tools.layout08.cells import Block
from tools.layout08.assembly import pair
from .services import arrival
from .frame import aperture


def arm(raw, rng, k):
    if len(raw) == 1:
        return raw[0]
    # Subdivide a branch by two facing waiting entrances; the main street stops there.
    a, b = raw
    p = pair(a, b, "joint" + str(k), False, 3200)
    p.note = dict(arms=[a.host, b.host])
    return p


def orient(b, z):
    b.outside = {
        a["id"]: b.outside[a["id"]]
        for a in [z.roles["patient"]] + [v for k, v in z.roles.items() if k != "patient"]
    }


def overhead(z, pools, rear, rng, cycle):
    n = len(pools)
    if n < 3:
        return
    services = [p for p in rear if p.note["section"] in ("team", "flush") and p.note["lanes"] >= 2]
    if not services:
        return
    back = rng.choice(services)
    choices = [rng.choice(opts) for opts in pools]
    rng.shuffle(choices)
    # Reserve commissioned reception frontage and a real staff access.
    # Extra bays are apportioned to the two longitudinal and transverse directions.
    west, east = choices.pop(), choices.pop()
    W, E = [west], [east]
    if len(choices) % 2 == 0:
        rng.choice([W, E]).append(choices.pop())
    if len(choices) >= 3 and rng.random() < 0.55 and len(W) == len(E) == 1:
        W.append(choices.pop())
        E.append(choices.pop())
    arms = [arm(W, rng, 0), arm(E, rng, 1)]
    heads = choices[: len(choices) // 2 + 1]
    lower = choices[len(heads) :]
    side = rng.randrange(2)
    aisle = rng.choice([2400, 2500, 2600])
    width = sum(p.width for p in heads) + aisle
    target = width - sum(p.width for p in lower)
    front = arrival(z, target, rng.random() < 0.5)
    if not front or front.width != target:
        return
    gap = rng.choice([3200, 3400, 3600])
    arms_y = []
    for j, p in enumerate(arms):
        a, b = aperture(p)
        if j:
            a, b = p.width - b, p.width - a
        y = max(2200 - b, min(-front.height, gap - 2200 - a))
        if min(y + b, gap) - max(y + a, 0) < 2000:
            return
        arms_y.append(y)
    # Set the staff access at the true interface. No outstanding sleeve beyond a door.
    top = arms_y[side] + arms[side].width
    if top - gap < 2000:
        return
    connector = width - aisle if side else 0
    nearest = heads[-1 if side else 0]
    if top > gap + nearest.height:
        return
    b = Block(width, gap, "foyer", names={"foyer": "门诊大厅"})
    b.put(b.host, 0, 0, width, gap)
    x = 0 if side else aisle
    for p in heads:
        b.place(p, x, gap)
        x += p.width
    x = 0
    lower.insert(rng.randrange(len(lower) + 1), front)
    for p in lower:
        if p is front:
            b.place(p, x, -front.height)
            b.links.pop()
        else:
            b.place(p, x, -p.height, 2)
        x += p.width
    for j, p in enumerate(arms):
        b.place(p, width if j else -p.height, arms_y[j], 3 if j else 1)
    # Let the controlled side branch end at the inner corridor of the head.
    # If a support arm reaches across it, make the transverse seam contiguous.
    b.put("returnway", connector, gap, aisle, top - gap)
    b.place(back, width - aisle if side else aisle - back.width, top)
    b.note = dict(
        north=[v.host for v in heads],
        south=[v.host for v in lower],
        turn_in=[v.host for v in arms],
        span=width,
        depth=gap,
        front_width=front.width,
        back=back.note,
        controlled_side=side,
        cells={p.host: p.note for p in [*choices, *W, *E]},
        cycle=cycle,
    )
    orient(b, z)
    return b
