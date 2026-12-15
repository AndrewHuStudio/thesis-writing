"""Compose sibling banks and concourses between pinned horizontal or vertical interfaces."""

from math import sqrt
from shapely import box, union_all
from .program import only, Unsupported


def clinics(p, feed, carrier):
    x, _, u, y = p.ab(feed)
    core = only(p.ends(feed), "stair")
    stop, top, _, bottom = p.ab(core)
    lateral = only(p.adj(feed) - {p.east, carrier}, "side leaf")
    branch = p.reach(lateral)
    root = only(p.leaf(lateral), "approach")
    w = p.total(branch) / (bottom - top)
    face = p.strip([lateral], top, bottom, x)
    cut = face + p.A[root] / (bottom - top)
    p.rect(root, face, top, cut, bottom)
    p.bank(branch - {root}, top, bottom, cut, 1, 1)
    if face + w > stop:
        raise Unsupported("side room crosses a stair")
    # Two public channels connected via a row of lab rooms. Preserve internal pair edges.
    local = p.local(feed)
    peers = set().union(*(p.adj(k) for k in p.leaf(feed))) - {feed}
    deep = only(peers, "second channel")
    pairs = p.reach(deep) & p.reach(feed)
    direct = p.leaf(feed) & pairs
    rear = p.reach(deep) - pairs
    stack = max(local, key=len)
    trunk = only(set(stack) & p.leaf(feed), "distribution root")
    singles = p.leaf(feed) - pairs - {trunk}
    lower = only(p.adj(p.trunks[p.east][1]) - {p.deck, p.east}, "lower bar")
    floor = min(p.ab(k)[1] for k in p.leaf(lower) if k not in p.leaf(carrier))
    limit = min(p.ab(k)[1] for k in p.leaf(lower))
    outer = p.ab(p.trunks[p.east][1])[2]
    # Fill the remaining opposite frontage before making a deep narrow room.
    back = p.select(singles, (stop - face - w) * (bottom - top))
    p.bank(back, face + w, stop, bottom, -1)
    singles -= back
    x = max(x, outer)
    space = u - x
    lower_width = p.total(stack) / (floor - y)
    upper_width = p.total(pairs | rear | {deep}) / (limit - y)
    slack = space - lower_width - upper_width - p.total(singles) / (floor - y)
    if slack < 0:
        raise Unsupported("insufficient deep branch capacity")
    depth = lower_width + slack * (0.16 if p.job["compact"] else 0.14)
    width = upper_width + slack * (0.21 if p.job["compact"] else 0.31)
    a, b = x + depth, u - width
    toe = y + p.A[trunk] / depth
    p.rect(trunk, x, y, a, toe)
    p.bank(set(stack) - {trunk}, x, a, toe, 1)
    # Each direct room is beside its sibling on the same internal passage.
    seq = []
    for k in p.order(direct):
        family = only((group for group in local if k in group), "pair")
        seq.extend([k, *p.order(set(family) - {k})])
    bottom = y + p.total(seq) / width
    p.strip(seq, y, bottom, b)
    edge = bottom + p.A[deep] / width
    p.rect(deep, b, bottom, u, edge)
    p.bank(rear, b, u, edge, 1)
    # A narrow strip with several shallow shops benefits from more frontage.
    p.bank(singles, a, b, y, 1)
    p.log.append(dict(role="parallel clinical channels", channels=[feed, deep], span=space, spare=slack))


def terminal_lobby(p, carrier):
    rail, core = p.ped
    foyer = only((k for k in p.adj(rail) - {carrier} if p.ends(k) and p.leaf(k) & p.pins), "terminal foyer")
    waiting = p.adj(foyer) - {rail}
    hinge = only(p.ends(rail), "end pin")
    start = p.ab(core)[2]
    pin = only(p.leaf(foyer) & p.pins, "terminal door")
    gate, bottom = p.anchors[pin]
    _, top, _, y = p.ab(hinge)
    end = p.ab(only(p.ends(carrier), "end stair"))[2]
    edge = y + p.A[rail] / (end - start)
    p.rect(rail, start, y, end, edge)
    boundary = start + (p.A[foyer] + p.A[pin]) / (bottom - edge)
    p.strip([foyer, pin], start, boundary, edge, 1)
    if not start + p.step / 2 < gate < boundary - p.step / 2:
        raise Unsupported("terminal entrance misses lobby")
    middle = p.strip(p.order(waiting), edge, bottom, boundary)
    # Place multi-level components together on the core side of the passage.
    gap = p.ab(hinge)[2]
    far = p.ab(carrier)[0]
    groups = p.local(rail)
    family = set(max(groups, key=len))
    head = only(family & p.leaf(rail), "nested support")
    free = p.leaf(rail) - {head}
    room = (y - top) * (far - gap) - p.total(family)
    if p.job["compact"]:
        room = min(room, max(0, p.total(free) - (end - middle) * sqrt(p.total(free) / len(free))))
    take = p.select(free, room, max(0, p.total(free) - (end - middle) * (bottom - edge)))
    keys = [*p.order(family - {head}), head, *p.order(take)]
    # A dependent rear room must not take the public-facing edge from its parent.
    span = far - gap
    if p.job["compact"]:
        span = min(span, max(p.total(keys) / (y - top), sqrt(p.total(keys) * 1.85)))
    w = span * p.total(family) / p.total(keys)
    height = p.total(keys) / span
    p.strip(keys[: len(family)], gap, gap + w, y - height, 1)
    p.bank(take, gap + w, gap + span, y, -1)
    p.bank(free - take, middle, end, edge, 1)


def ticket_hall(p):
    # Identify left/right anchors on a hall graph with a service island.
    service = [k for k in p.H if k in p.services and p.services.degree(k) > 1 and k not in p.cells]
    middle = only(service, "public island")
    branches = set(p.services[middle])
    side = only(set.intersection(*(p.adj(k) for k in branches)), "shared service rail")
    pin = only(p.leaf(side) & p.pins, "fascia")
    second = only([k for k in p.adj(middle) if p.leaf(k) & p.pins], "opposite fascia")
    other = only(p.leaf(second) & p.pins, "return entrance")
    up, down = (p.adj(side) & p.adj(p.neck)), (p.adj(side) & p.adj(second))
    link = only(p.adj(p.neck) & p.adj(middle), "front island")
    first = only(up, "near rail")
    last = only(p.adj(p.neck) & p.adj(second), "far rail")
    rear = only((k for k in down if p.leaf(k) & p.pins), "exit link")
    lower = only(down - {rear}, "back island")
    end = only(p.adj(rear) - {side, second, lower}, "tail")
    back = only(p.leaf(rear) & p.pins, "exit")
    tail = only(p.leaf(end) & p.pins, "other exit")
    west = only(p.ends(back), "west exit core")
    east = only(p.ends(tail), "east exit core")
    wx, wy = p.anchors[pin]
    ex, ey = p.anchors[other]
    lip = p.ab(p.deck)[3]
    start = max(x for x, y in p.shell.exterior.coords if lip <= y < wy and x < ex)
    front = lip + p.A[p.neck] / (ex - start)
    p.rect(p.neck, start, lip, ex, front)
    cross = [first, link, last]
    rise = front + p.total(cross) / (ex - start)
    p.strip(cross, front, rise, start)
    ax = p.anchors[back][0]
    _, base, join, ledge = p.ab(west)
    stop, _, end_x, bay = p.ab(east)
    foot = base + p.A[rear] / (stop - join)
    p.rect(rear, join, base, stop, foot)
    p.strip([back], ax, join, ledge, 1)
    p.strip([tail], stop, end_x, bay, 1)
    low = min(x for x, y in p.shell.exterior.coords if y == p.shell.bounds[3])
    p.strip([end], low, stop, foot, 1)
    inside = start + p.A[side] / (base - rise)
    far = ex - (p.A[second] + p.A[other]) / (base - rise)
    h = p.A[pin] / (start - wx)
    p.rect(pin, wx, wy - h / 2, start, wy + h / 2)
    p.rect(side, start, rise, inside, base)
    h = min((base - rise) * 0.72, sqrt(p.A[other] * 7))
    p.rect(other, ex - p.A[other] / h, ey - h / 2, ex, ey + h / 2)
    p.put(second, box(far, rise, ex, base) - p.cells[other])
    foot = base - p.A[lower] / (far - inside)
    p.rect(lower, inside, foot, far, base)
    # Keep two-sided service access and leave one consolidated reserve, not thin channels.
    blocks = p.reach(side) - {pin}
    joint = rise + p.total(blocks | {middle}) / (far - inside)
    seam = far - p.A[middle] / (joint - rise)
    if joint > foot:
        raise Unsupported("island cannot fit")
    p.rect(middle, seam, rise, far, joint)
    y = rise
    for k in p.order(branches):
        group = only((grp for grp in p.local(side) if k in grp), "counter")
        h = p.total(group) / (seam - inside)
        # Recess a staff room in the corner furthest from the frontage.
        step = y + h
        children = set(group) - {k}
        cuts = []
        for child in p.order(children):
            w = sqrt(p.A[child])
            p.rect(child, inside, step - w, inside + w, step)
            cuts.append(p.cells[child])
        p.put(k, box(inside, y, seam, step) - union_all(cuts))
        y = step
    p.log.append(
        dict(
            role="multi-entry island",
            hub=middle,
            rails=[side, second],
            reserve=(foot - joint) * (far - inside),
        )
    )
