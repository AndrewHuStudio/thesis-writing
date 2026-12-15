"""Area sweeps on core faces. Preserve diagonal edges and holes in the public-space network."""

from math import sqrt


from shapely import box, union_all
from .program import only, cut, main_piece, pieces, snap, Unsupported
from .banks import terminate, returning


def gateway(p, k):
    return only(p.roles["entrance_peers"][k], "single external anchor")


def gate_box(p, k, normal, ratio):
    x, y = p.anchors[k]
    width = sqrt(p.area[k]) * ratio
    return box(x - width / 2, y, x + width / 2, y + normal * p.area[k] / width)


def gate_hall(p, hub, core, landing, right, job):
    """A gate between a diagonal core and a returning wing, with pendant rooms on its straight face."""
    h = gateway(p, hub)
    top = p.anchors[h][1]
    bottom = landing.bounds[1]
    branch = [j for group in p.local(hub) for j in group if j != h]
    need = sum(p.area[j] for j in [hub, h, *branch])
    tip = min(core.exterior.coords, key=lambda pt: pt[1])[0]
    pool = p.free & box(tip, top, right, bottom)
    selected = cut(pool, 0, need, reverse=True)
    p.put(h, gate_box(p, h, 1, 1.45 * job["aspect"]))
    run = top
    spare = right - p.cells[h].bounds[2]
    for k in branch:
        depth = min(spare, sqrt(p.area[k]) * job["aspect"])
        p.put(k, box(right - depth, run, right, run + p.area[k] / depth))
        run += p.area[k] / depth
    p.put(hub, selected - union_all([p.cells[k] for k in [h, *branch]]))
    return selected.bounds[0]


def dock_hall(p, hub, transfer, dock, job):
    """Attach a transfer and two-sided service counter to an entrance hall on the next facade."""
    gate = gateway(p, hub)
    x0, y0, x1, y1 = dock.bounds
    right = p.shell.bounds[2]
    bottom = p.anchors[gate][1]
    side = [j for group in p.local(transfer) for j in group]
    service = {r["target"] for r in p.edges if r["source"] == hub and r["type"] == "service"}
    side.sort(key=lambda k: (k in service, p.area[k]))
    height = (sum(p.area[k] for k in side) + p.area[transfer]) / (right - x1)
    u = x1 + p.area[transfer] / height
    p.put(transfer, box(x1, y0, u, y0 + height))
    start = y0
    for k in side:
        end = start + p.area[k] / (right - u)
        p.put(k, box(u, start, right, end))
        start = end
    groups = p.local(hub)
    remote = only((g for g in groups if len(g) > 1), "deep branch")
    near = p.sort(k for g in groups if g != remote for k in g if k != gate)
    need = sum(p.area[k] for k in [hub, gate, *near])
    pool = union_all([box(x0, y1, x1, bottom), box(x1, start, right, bottom)])
    shell = cut(pool, 0, need)
    edge = shell.bounds[2]
    p.put(gate, gate_box(p, gate, -1, 1.27 * job["aspect"]))
    thick = min(edge - p.cells[gate].bounds[2], sqrt(sum(p.area[k] for k in near)) * 0.65)
    if thick * (bottom - start - 1600 / p.mm) < sum(p.area[k] for k in near):
        # The gate can also sit below the bank.
        thick = sum(p.area[k] for k in near) / (p.cells[gate].bounds[1] - start - 1600 / p.mm)
    cursor = start + 1600 / p.mm
    for k in near if job["flip"] else reversed(near):
        end = cursor + p.area[k] / thick
        p.put(k, box(edge - thick, cursor, edge, end))
        cursor = end
    p.put(hub, shell - union_all([p.cells[k] for k in [gate, *near]]))
    return remote


def lower_bridge(p, key, core, dock, remote, job):
    """Connect two halls across a core. Put the pendant service either across or along the facade."""
    x, dock_top, _, _ = dock.bounds
    bottom = p.shell.bounds[3]
    top = max(
        p.cores[k].bounds[3]
        for k in p.adjacent(p.roles["centre"], p.cores)
        if p.cores[k].centroid.y < core.centroid.y
    )
    reach = core.bounds[2]
    # The deep branch needs an independent service wall and a room-to-counter link.
    root = max(remote, key=p.area.get)
    end = only(set(remote) - {root}, "counter")
    if job["mode"] == "radial":
        # Follow the south facade, returning up the free side of the core.
        line = min(a for a, b in p.shell.exterior.coords if b == bottom)
        deck = cut(p.free & box(line, top, x, bottom), 1, p.area[root] + p.area[end], True, True)
        depth = min(sqrt(p.area[end]), bottom - core.bounds[3])
        p.put(end, box(line, bottom - depth, line + p.area[end] / depth, bottom))
        p.put(root, deck - p.cells[end])
    else:
        depth = (p.area[root] + p.area[end]) / (x - reach)
        edge = sqrt(p.area[end])
        p.put(end, box(reach, bottom - depth, reach + edge, bottom - depth + edge))
        p.put(root, box(reach, bottom - depth, x, bottom) - p.cells[end])
    nearby = p.sort(j for g in p.local(key) for j in g)
    pool = (p.free & box(core.bounds[0], top, x, bottom)) - union_all([p.cells[k] for k in remote])
    # Do not count detached areas under the core as part of the connection.
    lower = min(p.cells[root].bounds[1], (core.bounds[1] + core.bounds[3]) / 2)
    pool = pool & box(core.bounds[0], top, x, lower)
    pool = main_piece(pool)
    piece = cut(pool, 0, p.area[key] + sum(p.area[j] for j in nearby), True, True)
    cursor = x
    depth = min(dock.bounds[3] - top, sum(p.area[j] for j in nearby) / (x - reach))
    for k in nearby:
        p.put(k, box(cursor - p.area[k] / depth, top, cursor, top + depth))
        cursor -= p.area[k] / depth
    p.put(key, piece - union_all([p.cells[j] for j in nearby]))
    return piece


def distribute_support(p, key, brace, job):
    """Expose small rooms to the concourse along the core return."""
    attached = [j for group in p.local(key) for j in group if j not in p.anchors]
    vestibule = only([j for j in attached if p.adjacent(j, p.cores)], "core-connected support")
    core = p.cores[only(p.adjacent(vestibule, p.cores), "support landing")]
    x, y, u, v = core.bounds
    if x != brace:
        raise Unsupported("collector does not touch core return")
    limit = min(a for a, b in p.shell.exterior.coords if b == y and a > u)
    p.put(vestibule, box(x, v, u, v + p.area[vestibule] / (u - x)))
    leaves = p.sort(set(attached) - {vestibule})
    # Allocate a minimum opening frontage, then distribute remaining width by demand.
    minimum = 1300 / p.mm
    spare = limit - u - minimum * len(leaves)
    if spare <= 0:
        raise Unsupported("support frontage insufficient")
    load = sum(p.area[j] for j in leaves)
    cursor = u
    for k in leaves:
        width = minimum + spare * p.area[k] / load
        p.put(k, box(cursor, y, cursor + width, y + p.area[k] / width))
        cursor += width
    return limit


def concourse(p, brace, level, dock, job):
    key = p.roles["centre"]
    central = max((p.cores[j] for j in p.adjacent(key, p.cores)), key=lambda g: g.area)
    far = only((k for k in p.roles["gates"] if p.adjacent(k, p.roles["transfers"])), "return gateway")
    near = only(set(p.roles["gates"]) - {far}, "core gateway")
    landing = max((p.cores[j] for j in p.adjacent(near, p.cores)), key=lambda g: g.centroid.x)
    face = gate_hall(p, near, central, landing, dock.bounds[0], job)
    transfer = only(p.adjacent(far, p.roles["transfers"]), "service transfer")
    remote = dock_hall(p, far, transfer, dock, job)
    shared = only(p.adjacent(far, p.roles["bridges"]), "shared waiting bridge")
    core = p.cores[only(p.adjacent(shared, p.cores), "bridge core")]
    lower_bridge(p, shared, core, dock, remote, job)
    start = distribute_support(p, key, brace, job)
    north = only(set(p.roles["bridges"]) - {shared}, "radial lobby")
    top = p.shell.bounds[1]
    # Follow the diagonal face of the primary core; keep the wing cap outside the available pool.
    pocket = main_piece(p.free & box(start, top, face, central.centroid.y))
    p.put(north, cut(pocket, 1, p.area[north], connected=True))
    gate = gateway(p, key)
    p.put(gate, gate_box(p, gate, -1, 1.72 * job["aspect"]))
    mask = p.free - union_all([g for k, g in p.cells.items() if k not in p.cores])
    # Do not leak through unallocated seams into the arms.
    low = p.anchors[gate][1]
    toes = [u for u, v in p.shell.exterior.coords if v == low]
    wing = only(p.roles["collectors"], "collector")
    lip = p.cells[wing].bounds[3]
    central_zone = union_all([box(brace, top, dock.bounds[0], low), box(min(toes), lip, max(toes), low)])
    available = main_piece(snap(central_zone & mask))
    p.log.append(dict(operation="central free space", available=available.area, target=p.area[key]))
    if job["mode"] == "radial":
        # Keep a longer facade beside the door, with a stepped edge toward the open collector.
        margin = available.area - p.area[key]
        lo = min(toes)
        limit = p.cells[gate].bounds[0] - 1500 / p.mm
        retire = limit - lo
        if margin > 0 and retire * (low - lip) > margin:
            pocket = box(lo, lip, limit, lip + margin / retire)
            proposed = available - pocket
            if proposed.geom_type == "Polygon" and abs(proposed.area - p.area[key]) < 0.01:
                p.put(key, proposed)
                return
    p.put(key, cut(available, 0, p.area[key], reverse=True, connected=True))


def place_isolated(p):
    # No invented access. Give detached service nodes standalone footprints in residual regions.
    for k in p.sort(j for j in p.area if not p.graph.degree(j)):
        available = snap(p.free - union_all(list(p.cells.values())))
        choices = []
        for g in pieces(available):
            if g.area < p.area[k]:
                continue
            for ratio in [1.0, 1.5, 2.0, 3.0, 4.0, 6.0]:
                for w in [sqrt(p.area[k] * ratio), sqrt(p.area[k] / ratio)]:
                    h = p.area[k] / w
                    x, y, u, v = g.bounds
                    if u - x < w or v - y < h:
                        continue
                    for a, b in [
                        (x, y),
                        (x, v - h),
                        (u - w, y),
                        (u - w, v - h),
                        (g.representative_point().x - w / 2, g.representative_point().y - h / 2),
                    ]:
                        cell = box(a, b, a + w, b + h)
                        if g.buffer(1e-7).covers(cell):
                            choices.append((ratio, g.area, cell))
        if not choices:
            raise Unsupported("no free block for isolated " + k)
        p.put(k, min(choices, key=lambda q: q[:2])[2])


def build(p, job):
    p.classify()
    one = only((k for k in p.roles["spines"] if k in p.anchors), "through entrance")
    other = only(set(p.roles["spines"]) - {one}, "return entrance")
    brace, level = terminate(p, one, job)
    dock, link = returning(p, other, job)
    concourse(p, brace, level, dock, job)
    place_isolated(p)
    if set(p.cells) != set(p.area):
        raise Unsupported("unplaced graph component")
