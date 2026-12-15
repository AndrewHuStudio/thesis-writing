"""Fit a continuous concourse between polygonal garden edges, cores and transverse banks."""

from shapely import box, union_all
from .rails import main_piece, cut


def split_fan(p, root, g, back=False):
    x, y, u, v = g.bounds
    leaves = p.packs[root] - {root}
    h = p.A[root] / (u - x)
    at = v - h if back else y + h
    p.rect(root, x, at if back else y, u, v if back else at)
    p.strip(p.seq(leaves), x, y if back else at, at if back else v)


def street(p):
    # Street ends are located by the fixed cores of the service hall and the largest public hub.
    service = p.one(p.near(p.linker) - {p.hall, p.welcome})
    a, y, b, v = p.bounds(p.one(p.near(service, p.K)))
    x = p.divide
    l = p.link[1]
    u = x + p.A[p.linker] / (l - v)
    p.rect(p.linker, x, v, u, l)
    p.rect(service, x, v - p.A[service] / (a - x), a, v)
    p.central = p.bounds(p.one(p.near(p.hall, p.K)))
    c, d, e, f = p.central
    green = max(p.fixed, key=lambda g: g.centroid.x)
    above = max((g for g in p.fixed if g.bounds[3] < d), key=lambda g: g.centroid.x)
    h = above.bounds[3]
    shop = p.one(p.leaves(p.crown) & p.leaves(p.trunk))
    at = h + (d - h) / 2
    p.rect(shop, e, at, green.bounds[0], at + p.A[shop] / (green.bounds[0] - e))
    exit_core = p.one(p.near(p.trunk, p.K) - p.near(p.bridge, p.K))
    i, j, _, _ = p.bounds(exit_core)
    fan = p.one(p.leaves(p.trunk) - {shop})
    split_fan(p, fan, box(i - p.weight(fan) / (p.edge_start - j), j, i, p.edge_start))
    domain = box(e, h, p.wall, p.edge_start)
    patch = main_piece(p.spare() & domain)
    # Keep a passage at each end of the garden and return the unassigned pocket to the site.
    spare = patch.area - p.A[p.trunk]
    bottom = j - 2 * p.d
    patch = patch - box(p.wall - spare / (bottom - d), d, p.wall, bottom)
    p.put(p.trunk, patch)
    landings = sorted(p.leaves(p.crown) - {shop})
    p.stairs = []
    for k in landings:
        core = p.one(p.near(k, p.K))
        X, Y, U, V = p.bounds(core)
        p.stairs.append((X, Y, U, V))
        width = p.A[k] / (p.d * 1.7)
        p.rect(k, X, V, X + width, V + 1.7 * p.d)
    p.stairs.sort()
    pins = sorted(p.bounds(k) for k in p.near(p.crown, p.K))
    p.terrace = pins
    # Reserve the two clear arms between the cores, allowing the transverse strip to vary in depth.
    L, R = p.stairs
    bend = min(L[1], R[1]) - p.d
    space = union_all(
        [
            box(x, L[3], e, f),
            box(L[2], bend, pins[0][0], L[3]),
            box(pins[-1][2], bend, R[0], R[3]),
            box(e, R[3], R[2], h),
        ]
    )
    patch = main_piece(p.spare() & space)
    p.put(p.crown, cut(patch, 1, p.A[p.crown]))
    p.height = bend
    # Anchor the largest hall at the junction with the through traffic.
    domain = box(u, p.bounds(p.crown)[3], e, p.bottom_core[1])
    patch = main_piece(p.spare() & domain)
    first = p.bounds(p.bridge)[3] + 3 * p.d
    last = min(p.bounds(k)[3] for k in p.leaves(p.hall) if k in p.cells) + p.d
    pocket = (patch.area - p.A[p.hall]) / (last - first)
    p.put(p.hall, patch - box(p.inner_left - pocket, first, p.inner_left, last))
    p.log.append(
        dict(type="street", junction=[e, h], stairs=landings, available_slack=patch.area - p.A[p.hall])
    )
