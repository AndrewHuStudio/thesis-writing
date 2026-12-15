"""Area-preserving frontages and junctions along the faceted scan envelope."""

from shapely import box, union_all, Polygon
from .rails import cut, main_piece, snap
from .street import split_fan


def shafts(p, hub):
    return {
        k
        for k in p.G
        if not p.G[k]
        and p.spaces[k]["scope"] == p.spaces[hub]["scope"]
        and p.spaces[k]["type"] == "building_services"
    }


def tangent(p):
    gate = p.one(set(p.anchors) & set.union(*(p.near(k) for k in p.short["ends"])))
    wings = p.near(gate) - set(p.short["ends"])
    offices = max(wings, key=lambda k: len(p.leaves(k)))
    lobby = p.one(wings - {offices})
    link = p.one((p.near(lobby) & p.near(offices)) - {gate})
    tail = p.one(p.near(lobby) - {gate, link})
    x, y, u, _ = p.bounds(p.one(p.near(gate, p.K)))
    L, R = p.terrace
    north = p.shell.bounds[1]
    service = p.one(p.leaves(gate))
    h = 2.7 * p.d
    at = u + 2 * p.d
    p.rect(service, at, p.tip - h, at + p.A[service] / h, p.tip)
    pins = shafts(p, gate)
    p.strip(p.seq(pins), x, y - h, y)
    mask = main_piece(p.spare() & box(R[2], north, at, y))
    p.put(gate, cut(mask, 0, p.A[gate], True))
    side = p.bounds(gate)[0]
    # Use a constant-depth work bay above the public cross-connection.
    base = p.stairs[-1][1]
    wall = x - p.A[lobby] / (base - y)
    p.rect(lobby, wall, y, x, base)
    leaves = p.leaves(lobby) | {tail}
    depth = base - y - 2 * p.d
    p.strip(p.seq(leaves), y + 2 * p.d, wall - p.cost(leaves) / depth, wall, True)
    height = min(y - max(t[1] for t in p.shell.exterior.coords if R[0] < t[0] < side) - p.d, 13 * p.d)
    p.rect(offices, side - p.A[offices] / height, y - height, side, y)
    p.strip(
        p.seq(p.leaves(offices)),
        y - height,
        side - (p.A[offices] + p.cost(p.leaves(offices))) / height,
        side - p.A[offices] / height,
        True,
    )
    desk = p.one(p.leaves(link))
    split = R[1] - 10 * p.d
    w = p.d * 3
    p.rect(
        desk,
        p.bounds(offices)[0] - p.cost(p.leaves(offices)) / height - w,
        split,
        p.bounds(offices)[0] - p.cost(p.leaves(offices)) / height,
        split + p.A[desk] / w,
    )
    mask = main_piece(p.spare() & box(L[2], L[1] - 13.5 * p.d, x, p.height))
    p.put(link, cut(mask, 0, p.A[link], True, True))
    p.log.append(dict(type="short curved frontage", gate=gate, link=link, branch=offices))


def receiving(p):
    branch = p.one(p.near(p.welcome) - {p.linker, p.foyer})
    p.clinic = branch
    fan = p.one(k for k in p.leaves(p.welcome) if not p.packs[k] & p.leaves(branch))
    west = min(p.cores.values(), key=lambda g: g.bounds[0])
    x = p.west
    y = west.bounds[1]
    w = west.bounds[2] - x
    split_fan(p, fan, box(x, y - p.weight(fan) / w, x + w, y))
    cap = p.bounds(p.foyer)[1]
    mask = main_piece(p.spare() & box(x, p.bounds(p.crown)[1], p.divide, cap))
    p.put(p.welcome, cut(mask, 1, p.A[p.welcome], True, True))
    p.limit = p.bounds(p.welcome)[1]


def landing(p, core, k, gate):
    from itertools import pairwise
    from shapely import LineString, Point

    # Extend a real sloping core face. Require both a usable landing and a reachable entry.
    shape = p.cells[core]
    mask = p.spare()
    aim = Point(p.anchors[gate])
    options = []
    for a, b in pairwise(shape.exterior.coords):
        edge = LineString([a, b])
        if not p.d < edge.length < p.A[k] / p.d:
            continue
        for sign in [-1, 1]:
            scale = sign * p.A[k] / edge.length**2
            dx, dy = scale * (a[1] - b[1]), scale * (b[0] - a[0])
            pad = Polygon([a, b, (b[0] + dx, b[1] + dy), (a[0] + dx, a[1] + dy)])
            if (pad - mask).area < 1e-6:
                options.append((pad.centroid.x, pad.distance(aim), pad))
    p.put(k, max(options, key=lambda t: t[0])[2])


def curved_entry(p):
    gate = p.one(p.near(p.clinic) & set(p.anchors))
    vestibule = p.one(k for k in p.leaves(gate) if p.near(k, p.K))
    core = p.one(p.near(vestibule, p.K))
    landing(p, core, vestibule, gate)
    x, y, u, _ = p.stairs[0]
    pins = shafts(p, gate)
    step = p.cost(pins) / (u - x)
    p.strip(p.seq(pins), x, y - step, y)
    desk = p.one(
        k for k in p.leaves(gate) if any(e["source"] == k and e["type"] == "service" for e in p.edges)
    )
    bays = p.leaves(gate) - {desk, vestibule}
    p.strip(p.seq(bays), x, y - step - p.cost(bays) / (u - x), y - step)
    north = p.shell.bounds[1]
    left, _, right, _ = p.bounds(core)
    top = p.bounds(core)[1]
    # Keep the complete external edge containing the anchor, including its two vertices.
    from itertools import pairwise
    from shapely import LineString, Point

    contact = next(
        a
        for a, b in pairwise(p.shell.exterior.coords)
        if LineString([a, b]).distance(Point(p.anchors[gate])) < 1e-6
    )
    reach = p.terrace[0][2]
    cover = union_all([box(right, north, reach, y), box(contact[0], north, reach, top)])
    w = 3 * p.d
    p.rect(desk, u, top, u + w, top + p.A[desk] / w)
    mask = main_piece(p.spare() & cover)
    p.put(gate, cut(mask, 0, p.A[gate]))
    p.end = right
    p.log.append(dict(type="long curved frontage", gate=gate, vestibule=vestibule))


def observation(p, root, y):
    start = p.west
    wall = start + p.weight(root) / (p.limit - y)
    reception = p.one(p.leaves(p.welcome) & p.packs[root])
    end = p.limit - p.A[reception] / (wall - start)
    side = wall - p.A[root] / (end - y)
    p.rect(reception, start, end, wall, p.limit)
    p.rect(root, side, y, wall, end)
    pack = p.packs[root] - {root, reception}
    couple = [k for k in pack if p.near(k, pack)]
    p.strip(p.seq(couple) + list(pack - set(couple)), y, start, side, True)
    return wall


def wedge(p):
    hub = p.clinic
    root = p.one(k for k in p.leaves(hub) if p.leaves(p.welcome) & p.packs[k])
    rest = p.leaves(hub) - {root}
    garden = min(p.fixed, key=lambda g: g.centroid.x)
    y = garden.bounds[1] - 0.4 * p.d
    x = observation(p, root, y)
    wall = garden.bounds[0] - p.d
    top = y - (p.A[hub] - (p.limit - y) * (wall - x)) / (p.end - p.west)
    p.put(hub, union_all([box(x, y, wall, p.limit), box(p.west, top, p.end, y)]))
    pocket = min(g.bounds[0] for g in p.fixed if g.bounds[1] > garden.bounds[3]) - wall
    # The lower return of the corridor can take a short shelf without occupying the garden.
    solo = {k for k in rest if len(p.packs[k]) == 1}
    from .rails import subset

    selected = subset(p, solo, pocket * (p.limit - garden.bounds[3]) - len(solo))
    p.strip(p.seq(selected), p.limit - p.cost(selected) / pocket, wall, wall + pocket, True)
    rest -= selected
    cap = main_piece(p.spare() & box(wall, y, p.end, garden.bounds[3] - 2 * p.d))
    small = {k for k in rest if len(p.packs[k]) == 1}
    target = cap.area - 2 * p.d**2
    lower = subset(p, small, target)
    unit = 1000 / p.mm
    front = 3.36 * unit

    def clinical(k):
        return p.spaces[k]["type"] == "consultation" and p.A[k] >= front * 4.21 * unit

    # Exchange one deep cell for a smaller neighbour before cutting the two banks.
    tight = p.job.get("fit", False)
    if tight:
        deep = p.sort(k for k in lower if not clinical(k))
        substitutes = p.sort(k for k in small - lower if not clinical(k) and p.A[k] < front * 4.21 * unit)
        if len(deep) > 1 and substitutes:
            lower.remove(deep[1])
            lower.add(substitutes[0])
    for k in p.sort(lower):
        if tight and clinical(k):
            at = cap.bounds[0]
            trial = box(at, y, at + front, y + p.A[k] / front)
            if cap.covers(snap(trial)):
                p.put(k, trial)
                cap = main_piece(cap - box(at - 1, y - 1, at + front, cap.bounds[3] + 1))
                continue
        shape = cut(cap, 0, p.A[k])
        p.put(k, shape)
        cap = main_piece(cap - shape)
    upper = rest - lower
    costs = {k: p.weight(k) for k in upper}
    face = main_piece(p.spare() & box(p.west, top - 11 * p.d, p.end, top))
    # Exclude remote fragments across the fixed core. Preserve frontage for each pack.
    p.log.append(
        dict(
            type="wedge",
            wall=wall,
            start=top,
            end=y,
            lower=sorted(lower),
            upper=sorted(upper),
            capacity=face.area,
            demand=sum(costs.values()),
        )
    )
    order = sorted(upper, key=lambda k: (len(p.packs[k]) > 1, p.weight(k), k))
    wide = [k for k in order if len(p.packs[k]) > 2]
    for k in wide:
        order.remove(k)
        order.insert(1, k)
    for k in order:
        if tight and clinical(k):
            at = face.bounds[0]
            trial = box(at, top - p.A[k] / front, at + front, top)
            lost = (face & box(at - 1, face.bounds[1], at + front, top)).area - p.A[k]
            if (
                face.buffer(1e-6).covers(trial)
                and lost < face.area - sum(costs[j] for j in order[order.index(k) :]) - p.d**2
            ):
                p.put(k, trial)
                face = main_piece(face - box(at - 1, face.bounds[1] - 1, at + front, top + 1))
                continue
        part = cut(face, 0, costs[k], False, True)
        children = p.packs[k] - {k}
        if len(children) == 2:
            # Corner vestibule shared by a shallow and a deep compartment.
            a, b, u, v = part.bounds
            big, little = p.sort(children)
            width = p.d * 2.2
            child = cut(part, 0, p.A[little])
            start = child.bounds[2]
            p.rect(k, start, v - p.A[k] / width, start + width, v)
            p.put(little, child)
            p.put(big, main_piece(part - child - p.cells[k]))
        elif children:
            entry = cut(part, 1, p.A[k], True)
            p.put(k, entry)
            back = main_piece(part - entry)
            for j in p.seq(children):
                if j == p.seq(children)[-1]:
                    p.put(j, back)
                else:
                    piece = cut(back, 0, p.A[j])
                    p.put(j, piece)
                    back = main_piece(back - piece)
        else:
            p.put(k, part)
        face = main_piece(face - part)
