"""Return corridors between a recessed facade and a core, plus nested branch rooms."""

from shapely import box, union_all
from .rails import main_piece, cut, subset


def return_bank(p):
    xfer = p.one(p.near(p.diag) - {p.support, p.hall})
    bend = p.one(p.near(xfer) - {p.diag})
    staff, public = sorted(p.near(bend) - {xfer}, key=lambda k: len(p.near(k)))
    cross = p.one(k for k in p.near(public) - {bend} if not p.near(k) - {public})
    foyer = p.one(p.near(public) - {bend, cross})
    p.foyer = foyer
    p.welcome = p.one(p.near(foyer) - {public})
    low, high = sorted(p.near(xfer, p.K), key=lambda k: -p.bounds(k)[1])
    a, y, r, v = p.bounds(low)
    b, _, _, t = p.bounds(high)
    west = p.west
    bottom = p.base
    left = p.bounds(p.one(p.near(staff, p.K)))[3]
    notch = max(x for x, z in p.shell.exterior.coords if x < r and z == bottom)
    p.divide = r
    w = notch - west
    l = a - (p.A[xfer] - (r - a) * (y - t)) / (v - y + p.d)
    p.put(xfer, union_all([box(a, t, r, y), box(l, y - p.d, a, v)]))
    # A point contact needs a return, not a diagonal shortcut.
    corner = p.one(p.leaves(foyer) & p.near(high, set(p.area)))
    h = t + p.A[corner] / (a - b)
    p.rect(corner, b, t, a, h)
    deep = p.leaves(xfer)
    components = [set(g) for g in p.local(xfer)]
    outer = a - sum(p.cost(c) for c in components) / (y - h - p.d)
    start = h
    for c in sorted(components, key=lambda z: (bool(z & p.leaves(cross)), p.cost(z))):
        end = start + p.cost(c) / (a - outer)
        root = p.one(deep & c)
        if len(c) == 1:
            p.rect(root, outer, start, a, end)
        else:
            split = a - p.A[root] / (end - start)
            p.rect(root, split, start, a, end)
            p.strip(p.seq(c - {root}), start, outer, split, True)
        start = end
    leaves = p.leaves(bend)
    foot = bottom - p.cost(leaves) / w
    p.strip(p.seq(leaves), west, foot, bottom)
    z = (foot * w + (l - outer) * (v - y) - (notch - outer) * v - p.A[bend]) / (outer - west)
    lower = p.one(p.leaves(cross) & p.leaves(public))
    step = p.d
    for _ in range(10):
        q = outer - p.A[lower] / (z - y - step)
        z = (foot * w + (l - outer) * (v - y) - (notch - outer) * v - p.A[bend] + (outer - q) * step) / (
            outer - west
        )
    p.put(
        bend,
        union_all(
            [
                box(west, z, notch, foot),
                box(outer, y, notch, z),
                box(notch, y, l, v),
                box(q, z - step, outer, z),
            ]
        ),
    )
    s = west + p.A[staff] / (z - left)
    p.rect(staff, west, left, s, z)
    p.rect(lower, q, y, outer, z - step)
    top = max(h, y - (y - h) * 0.94)
    c = outer - p.A[cross] / (y - top)
    p.rect(cross, c, top, outer, y)
    mid = p.leaves(cross) - {lower} - set(p.cells)
    # A shallow horizontal connection at the head lets the two rails meet.
    joint = y - p.cost(mid) / (c - q)
    p.strip(p.seq(mid), joint, q, c, True)
    inner = q - (p.A[public] - (c - q) * (joint - top)) / (z - top)
    p.put(public, union_all([box(inner, top, q, z), box(q, top, c, joint)]))
    # Keep the public rail within the branch face when its endpoint is shallow.
    keys = p.leaves(staff) | (p.leaves(public) - {lower})
    start = z - sum(p.weight(k) for k in keys) / (inner - s)
    for k in p.seq(keys):
        end = start + p.weight(k) / (inner - s)
        pack = p.packs[k] - {k}
        if pack:
            split = inner - p.A[k] / (end - start)
            floor = start + (end - start) / 2
            p.rect(k, split, start, inner, end)
            first, last = p.seq(pack)
            # Shift the partition at its back for two unequal toilet branches.
            from shapely import Polygon

            corner = start + 2 * p.A[first] / (split - s) - (floor - start)
            p.put(first, Polygon([(s, start), (split, start), (split, floor), (s, corner)]))
            p.put(last, Polygon([(s, corner), (split, floor), (split, end), (s, end)]))
        else:
            p.rect(k, s, start, inner, end)
        start = end
    service = p.leaves(foyer) - set(p.cells)
    mask = main_piece(p.spare() & box(west, p.shell.bounds[1], r, z))
    depth = p.cost(service) / (inner - s)
    p.strip(p.seq(service), s, mask.bounds[3] - depth, mask.bounds[3])
    mask = main_piece(mask - union_all([p.cells[k] for k in service]))
    p.put(foyer, cut(mask, 1, p.A[foyer], True, True))
    p.log.append(dict(type="recess", limits=[s, inner, q, c, outer, a], return_y=z, transfer=xfer))


def dispensary(p):
    spine = p.diag
    x, u = p.divide, p.inner_left
    z = p.bottom_core[1]
    y = max(p.bounds(p.support)[3], p.base - min(p.weight(k) for k in p.leaves(spine)) / (1.08 * p.d))
    neck = 2 * p.d
    reach = p.bounds(p.one(k for k in p.near(spine) if k in p.cells and k != p.support))[3]
    recess = p.bottom_core[2] - neck
    turn = min(v.bounds[1] for v in p.cores.values() if v.bounds[3] == reach) - neck * 0.78
    top = (y * (u - x) + neck * (z - y - turn) - p.A[spine]) / (u - x - neck)
    p.put(
        spine, union_all([box(x, top, u, y), box(x, turn, x + neck, top), box(recess, y, recess + neck, z)])
    )
    large = max(p.leaves(spine), key=p.A.get)
    remaining = p.leaves(spine) - {large}
    # Split the service strip at the fixed vertical core using real pendant costs.
    weights = {k: p.weight(k) for k in remaining}
    small = {k for k in remaining if weights[k] < p.d * 15 * p.d}
    far = subset(p, small, (p.bottom_core[0] - x) * (p.base - y) - len(small), weights)
    p.chain(far, x, p.bottom_core[0], y, p.base, True)
    rest = remaining - far
    near = subset(p, rest, (recess - p.bottom_core[0]) * (z - y) - len(rest), weights)
    p.chain(near, p.bottom_core[0], u, y, z, True)
    rest -= near
    depth = top - turn
    edge = p.chain(rest, x + neck, u, top - depth, top)
    t = turn - p.A[large] / (edge - x)
    p.rect(large, x, t, edge, turn)
    p.linker = p.one(p.near(p.hall) - {p.trunk, p.crown, p.diag} - set(p.cells))
    client = p.one(p.leaves(p.linker))
    start = p.link[1]
    neighbors = p.leaves(p.hall)
    wall = x + (p.A[client] + p.cost(neighbors)) / (min(t, turn) - start)
    end = start + p.A[client] / (wall - x)
    p.rect(client, x, start, wall, end)
    p.strip(p.seq(neighbors), end, x, wall, True)
    p.log.append(dict(type="service rail", clients=[client, large], limit=wall, available=u))
