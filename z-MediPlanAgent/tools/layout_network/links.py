"""Construct constrained crossbars before assigning rooms to the free frontages."""

from math import sqrt
from shapely import box, union_all
from .program import only, Unsupported


def spine(p):
    west, east = p.west, p.east
    lt, ll = p.trunks[west]
    rt, rl = p.trunks[east]
    x, y, r, b = p.head["bounds"]
    top = min(p.ab(k)[1] for k in p.ends(p.cross) - set(p.head["cores"]))
    w = p.A[p.cross] / (top - b)
    u = (x + r - w) / 2
    p.rect(p.cross, u, b, u + w, top)
    p.rect(rt, u + w, b, u + w + p.A[rt] / (top - b), top)
    a, h, z, t = p.tail["bounds"]
    back = min(a, min(p.ab(k)[0] for k in p.ends(p.cross) if p.ab(k)[1] == top))
    p.rect(west, back - p.A[west] / (h - top), top, back, h)
    p.rect(east, z, top, z + p.A[east] / (h - top), h)
    rail = h - p.A[p.bridge] / (z - back)
    p.rect(p.bridge, back, rail, z, h)
    inside = sorted(p.tail["cores"], key=lambda k: p.ab(k)[0])
    left, right = p.ab(inside[0])[2], p.ab(inside[-1])[0]
    m = h + p.A[p.rest] / (right - left)
    p.rect(p.rest, left, h, right, m)
    lower = only(p.ends(rl), "lower core")
    tx, _, _, base = p.ab(lower)
    p.rect(rl, tx - p.A[rl] / (base - h), h, tx, base)
    p.rect(ll, a - p.A[ll] / (base - h), h, a, base)
    # Edge-supported links below the outer cores.
    side = p.adj(p.deck) - {ll, rl, p.rest}
    short = only([k for k in side if p.ends(k)], "underside spur")
    spur = only(
        [
            k
            for k in side
            if not p.ends(k) and len(p.adj(k)) == 2 and any(p.ends(j) for j in p.adj(k) - {p.deck})
        ],
        "cross spur",
    )
    saddle = only(p.ends(short), "spur core")
    lo, _, end, v = p.ab(saddle)
    start = max(x for x, y in p.shell.exterior.coords if x < end and v < y <= v + p.step)
    p.rect(short, start, v, end, v + p.A[short] / (end - start))
    p.bank(p.leaf(short), start, end, p.ab(short)[3], 1, compact=p.job["compact"])
    arm = only(p.adj(spur) - {p.deck}, "end corridor")
    elbow = max((u for u in p.K if p.ab(u)[0] == tx and p.ab(u)[1] >= base), key=lambda k: p.A[k])
    ex, ey, er, eb = p.ab(elbow)
    p.rect(spur, tx, base, er, base + p.A[spur] / (er - tx))
    lip = base + (p.A[p.deck] - (base - m) * (right - left)) / (tx - end)
    p.put(p.deck, union_all([box(end, base, tx, lip), box(left, m, right, base)]))
    p.neck = only(side - {short, spur}, "lobby link")
    p.ped = (arm, elbow)
    # Use recessed core faces for small support rooms.
    bottom = max(p.ab(k)[3] for k in p.ends(p.cross))
    left_match = min(p.leaf(west), key=p.A.get)
    right_match = min(p.leaf(east), key=p.A.get)
    for k, edge, sign in [(left_match, back, 1), (right_match, z, -1)]:
        floor = max(p.ab(j)[3] for j in p.ends(p.cross) if p.ab(j)[0] <= edge + sign * p.step <= p.ab(j)[2])
        p.strip([k], floor, bottom, edge if sign == 1 else edge - p.A[k] / (bottom - floor))
    bundle = p.reach(east) - {right_match}
    end = z - p.total(bundle) / (rail - bottom)
    p.strip(p.order(bundle), end, z, bottom, 1)
    interior = (p.adj(p.bridge) - {west, east, p.rest}) | p.leaf(p.bridge)
    p.bank(interior, a, end, rail, -1)
    p.log.append(dict(role="central links", height=base - h, bridge=p.bridge, interfaces=[ll, rl, lt, rt]))


def head(p):
    center = p.lobby
    gate = only(p.leaf(center) & p.pins, "main gate")
    gx, roof = p.anchors[gate]
    x, y, r, b = p.head["bounds"]
    left, right = sorted(p.services[center], key=lambda k: -len(p.G[k]))
    edge = max(q for q, h in p.shell.exterior.coords if h == roof and q < gx)
    p.strip([left], roof, y, edge)
    a = p.ab(left)[2]
    z = a + (p.A[center] + p.A[gate]) / (y - roof)
    p.strip([right], roof, y, z)
    length = min(z - a, sqrt(p.A[gate] * 3))
    p.rect(gate, gx - length / 2, roof, gx + length / 2, roof + p.A[gate] / length)
    p.put(center, box(a, roof, z, y) - p.cells[gate])
    feed, link = p.trunks[p.west][0], p.trunks[p.east][0]
    shoulder = only(p.adj(center) - {feed}, "opposite shoulder")
    p.strip([shoulder], y, b, r)
    lobby = only(p.adj(feed) - {center, p.cross, p.west}, "lateral gate hall")
    door = only(p.leaf(lobby) & p.pins, "side gate")
    at, top = p.anchors[door]
    width = (p.A[door] + p.A[lobby]) / (b - top)
    seam = p.ab(only(p.ends(feed), "outer pin"))[0]
    start = max(seam, at - width / 2)
    stop = start + width
    p.strip([door, lobby], start, stop, top, 1)
    u, _, _, v = p.ab(p.cross)
    # Solve the L turn from the required rail area and the lateral gate overlap.
    inner = start + width * 0.50
    rise = (p.A[feed] - (u - inner) * (v - b)) / (b - y)
    if rise < p.step:
        raise Unsupported("insufficient riser")
    p.put(feed, union_all([box(inner, b, u, v), box(x - rise, y, x, b)]))
    bundle = p.reach(feed) - {left}
    back = p.leaf(left) & bundle
    main = only(back & p.leaf(feed), "front support")
    rear = only(back - {main}, "rear support")
    w = p.A[main] / (b - y)
    at = p.strip([rear], y, b, edge)
    p.rect(main, at, y, at + w, b)
    root = bundle - back
    p.bank(root, stop, p.ab(rear)[0], b, -1)
    p.log.append(dict(role="facade service", hub=center, feed=feed, span=[a, z]))
