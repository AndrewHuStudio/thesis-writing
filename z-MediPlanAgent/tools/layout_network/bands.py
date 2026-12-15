"""Two-sided clinical and auxiliary frontage allocation between anchored circulation rails."""

from math import sqrt
from shapely import box, union_all
from .program import only, Unsupported


def terminal(p):
    # Bridge a terminal bank to a paired core through a second, elbow-shaped public arm.
    lead, base = p.trunks[p.west]
    upper = only(p.ends(lead), "lateral core")
    outer = only(p.adj(base) - {p.deck, p.west}, "terminal rail")
    end = min(p.ends(outer), key=lambda k: p.ab(k)[0])
    x, _, _, top = p.ab(upper)
    stop, bottom, _, ceiling = p.ab(end)
    right = p.ab(base)[0]
    finish = bottom - p.A[outer] / (right - x)
    p.rect(outer, x, finish, right, bottom)
    rail = max(p.adj(outer) - {base}, key=lambda k: len(p.G[k]))
    out = only(p.leaf(rail) & p.pins, "side entrance")
    side = only(p.ends(out), "entry stair")
    boundary, y = p.anchors[out]
    cap = p.head["bounds"][3]
    inner = x - p.A[rail] / (bottom - cap)
    p.rect(rail, inner, cap, x, bottom)
    upper_end = bottom - p.A[out] / (inner - boundary)
    p.rect(out, boundary, upper_end, inner, bottom)
    if not upper_end + p.step / 2 <= y <= bottom - p.step / 2:
        raise Unsupported("entry not contained by terminal landing")
    free = p.leaf(rail) - {out}
    head = max(free, key=p.A.get)
    p.strip([head], boundary, x, cap - p.A[head] / (x - boundary), 1)
    # The outside face is interrupted by the door. Reserve a longer span for double doors.
    loose = free - {head}
    selected = p.select(loose, (inner - boundary) * (upper_end - cap))
    p.bank(selected, cap, upper_end, inner, -1, 1)
    inside = loose - selected
    fan = p.leaf(outer) | (p.adj(outer) - {base, rail})
    lower = p.divide(fan, stop - x, right - x, ceiling - bottom, (finish - top) * 0.16)
    p.bank(lower, x, stop, bottom, 1)
    height = p.total(fan - lower) / (right - x)
    span = right - x
    if p.job["compact"] and any(p.spaces[k]["type"] == "consultation" for k in fan - lower):
        # Shorten the occupied bank where the face has more width than the brief needs.
        depth = max(height, 4201 / p.mm)
        if depth < (finish - top) * 0.2:
            height = depth
            span = p.total(fan - lower) / height
    p.bank(fan - lower, x, x + span, finish, -1)
    foot = finish - height
    elbow = only(p.adj(rail) - {outer}, "inner elbow")
    extra = only(p.adj(p.west) - {lead, p.bridge, base}, "service interface")
    service = only(p.leaf(elbow) & set(p.services), "service branch")
    other = p.leaf(elbow) - {service}
    # Shared cross-section. Compute free surplus after the two deep blocks and the elbow.
    length = foot - top
    far = min(p.ab(base)[0], p.ab(p.west)[0])
    deep = p.A[service] + p.A[extra]
    room = far - x - deep / length
    allocation = p.total(inside | other)
    depth = min(room - p.step, allocation / (length - 2 * p.step) * p.job["shape"])
    thickness = p.A[elbow] / (depth + length)
    depth = min(depth, room - thickness)
    thickness = p.A[elbow] / (depth + length)
    if depth * (length - thickness) < allocation or thickness < p.step:
        raise Unsupported("elbow frontage insufficient")
    bend = x + depth
    p.put(elbow, union_all([box(x, top, bend, top + thickness), box(bend, top, bend + thickness, foot)]))
    p.bank(inside, top + thickness, foot, x, 1, 1)
    p.bank(other, top + thickness, foot, bend, -1, 1)
    edge = p.ab(p.west)[0]
    # Keep the counter and its public frontage in contact even when the trunk steps.
    height = deep / (edge - bend - thickness)
    turn = p.ab(base)[1]
    if top + height > turn:
        height = (deep - (turn - top) * (edge - far)) / (far - bend - thickness)
    rear = p.strip([service], top, top + height, bend + thickness)
    if top + height <= turn:
        p.rect(extra, rear, top, edge, top + height)
    else:
        p.put(extra, union_all([box(rear, top, edge, turn), box(rear, turn, far, top + height)]))
    p.log.append(dict(role="nested arm", carrier=rail, terminal=outer, depth=depth, stair=side))


def wing(p):
    inlet, lower = p.trunks[p.east]
    chain = p.adj(p.east) - {p.bridge, inlet, lower}
    feed = only(chain, "feeder")
    core = only(p.ends(feed), "outermost stair")
    x, y, face, b = p.ab(core)
    horizontal = only(p.adj(lower) - {p.deck, p.east}, "return link")
    carrier = only(p.adj(feed) & p.adj(horizontal), "side carrier")
    topbar = only((k for k in p.adj(carrier) if p.leaf(k) & p.pins), "entry bar")
    door = only(p.leaf(topbar) & p.pins, "flank door")
    facade, dy = p.anchors[door]
    branch = p.reach(topbar) - p.leaf(topbar)
    pin = only(branch & p.pins, "branch gate")
    elbow = only(p.leaf(topbar) & p.leaf(pin), "entrance lobby")
    px, roof = p.anchors[pin]
    k = only(p.ends(carrier), "terminal landing")
    toe, base, _, end = p.ab(k)
    # Span the projected arm between two orthogonal entrances.
    width = sqrt(p.A[door])
    lip = dy - width / 2
    left = px - (p.A[pin] + p.A[elbow]) / (lip - roof) / 2
    p.strip([pin, elbow], left, 2 * px - left, roof, 1)
    right = facade - width
    edge = lip + p.A[topbar] / (right - left)
    p.rect(door, right, lip, facade, lip + width)
    p.rect(topbar, left, lip, right, edge)
    family = p.leaf(topbar) - {door, elbow}
    if p.job["compact"]:
        # Compare a second facade below the rail against the available depth above.
        first = p.divide(family, right - 2 * px + left, face - left, lip - roof, y - edge)
        p.bank(first, 2 * px - left, right, lip, -1)
        near = family - first
        # Limit excessive elongation at the lower edge. Stop before the pinned stair.
        length = min(face - left, p.total(near) / (y - edge))
        p.bank(near, left, left + length, edge, 1)
    else:
        p.bank(family, 2 * px - left, right, lip, -1)
    # Return around the fixed core at the far end.
    outside = face + (p.A[carrier] - (end - base) * (toe - face)) / (base - edge)
    p.put(carrier, union_all([box(face, edge, outside, base), box(face, base, toe, end)]))
    portal = only(p.leaf(carrier) & p.pins, "second facade door")
    station = p.anchors[portal][1]
    deep = facade - outside
    a = station - p.A[portal] / (2 * deep)
    c = station + p.A[portal] / (2 * deep)
    p.rect(portal, outside, a, facade, c)
    joint = only(p.leaf(horizontal) & p.leaf(carrier), "shared side room")
    free = p.leaf(carrier) - {portal, joint}
    early = p.select(free, (a - edge) * deep, p.total(free) - (base - c) * deep)
    p.bank(early, edge, a, outside, 1, 1)
    p.bank(free - early, c, base, outside, 1, 1)
    start = p.ab(lower)[2]
    line = base - p.A[horizontal] / (face - start)
    p.rect(horizontal, start, line, face, base)
    span = sqrt(p.A[joint])
    p.rect(joint, face - span, line - span, face, line)
    incident = p.leaf(horizontal) - {joint}
    far = face - span
    if p.job["compact"]:
        far = min(far, start + p.total(incident) / max(3200 / p.mm, span * 0.72))
    p.bank(incident, start, far, line, -1)
    left = p.ab(p.east)[2]
    p.rect(feed, left, b, face, b + p.A[feed] / (face - left))
    return feed, carrier
