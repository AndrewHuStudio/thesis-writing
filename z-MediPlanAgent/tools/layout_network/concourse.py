"""Public concourse and service islands using the real core faces and fan terminals."""

from shapely import box, union_all
from .program import cut, only, Unsupported, snap, main_piece


def island(p):
    landing = p.bounds(p.landing)
    wall = landing[0] - 2 * p.d
    first, near, far = sorted(
        [k for k in p.front_cores - {p.lift} if p.bounds(k)[0] < wall], key=lambda k: p.bounds(k)[1]
    )
    a, b, c, t = p.bounds(first)
    z, y, r, v = p.bounds(near)
    start = c + p.d * 2
    base = p.bounds(far)[3]
    annex = only(p.leaves(p.foyer), "lobby shop")
    cap = main_piece(p.free & box(wall, p.curb, p.right, p.base))
    hall = cut(cap, 1, p.A[p.foyer] + p.A[annex])
    edge = hall.bounds[3]
    depth = p.A[annex] ** 0.5
    tip = box(wall, edge - depth, wall + depth, edge)
    p.put(annex, tip)
    p.put(p.foyer, snap(hall - snap(tip)))
    support = p.leaves(p.support)
    services = {e["source"] for e in p.edges if e["type"] == "service" and e["target"] == p.street}
    corner = only(
        (e["source"] for e in p.edges if e["type"] == "service" and e["target"] == p.foyer), "corner service"
    )
    other = only(services - {corner}, "street service")
    upper = only(p.near(corner, support), "corner supply")
    lower = only(p.near(other, support), "street supply")
    end = y + (p.weight(upper) + p.weight(lower) + p.A[near]) / (wall - start)
    mid = start + p.weight(lower) / (end - y)
    bottom = y + p.A[corner] / (wall - r)
    p.rect(corner, r, y, wall, bottom)
    p.put(upper, box(mid, y, wall, end) - union_all([p.cells[near], p.cells[corner]]))
    # Offshoots face their own supply room, and only the counter needs to face the street.
    siblings = p.packs[lower] - {lower}
    h = p.cost(siblings) / (mid - start)
    p.strip(p.seq(siblings), start, y, y + h)
    p.rect(lower, start, y + h, mid, end)
    foot = end + p.A[p.support] / (wall - start)
    p.rect(p.support, start, end, wall, foot)
    rest = support - {lower, upper}
    x0, f, x1, _ = p.bounds(far)
    need = sum(p.weight(k) for k in rest)
    limit = foot + (need + p.A[far]) / (wall - start)
    if limit > base or foot >= f:
        raise Unsupported("service shelf clearance")
    shelves(p, rest, [(start, x0, base), (x0, x1, f), (x1, wall, base)], foot)
    p.log.append(dict(role="island", wall=wall, street_turn=c, clear_y=base, bottom=limit))
    return wall, c, start, y, base


def shelves(p, keys, spans, front):
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    keys = p.seq(keys)
    count = {k: p.G[k][p.support]["count"] for k in keys}
    match = {}
    for k in keys:
        match[k] = [model.new_bool_var("span") for _ in spans]
        model.add_exactly_one(match[k])
    losses = []
    for i, (x, u, b) in enumerate(spans):
        for_cost = []
        for k in keys:
            width = max(p.weight(k) / (b - front), p.d * (1 if count[k] == 1 else 3.1) + 1)
            for_cost.append(int(width * 100 + 0.99) * match[k][i])
            losses.append(int(width * 100) * match[k][i])
        model.add(sum(for_cost) <= int((u - x) * 100))
    model.minimize(sum(losses))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 2029
    solver.parameters.max_deterministic_time = 0.5
    if solver.solve(model) not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        raise Unsupported("service shelf assignment")
    for i, (x, u, b) in enumerate(spans):
        line = [k for k in keys if solver.value(match[k][i])]
        widths = [max(p.weight(k) / (b - front), p.d * (1 if count[k] == 1 else 3.1) + 1) for k in line]
        for k, w in zip(line, widths):
            w += (u - spans[i][0] - sum(widths)) / len(line)
            p.pendant(k, box(x, front, x + w, front + p.weight(k) / w), 1, True)
            x += w


def concourse(p):
    wall, c, start, y, base = island(p)
    l = p.left
    reach = p.bounds(p.landing)[2]
    keys = p.leaves(p.street)
    # The rear of the counter bank meets the public floor along its north side.
    row = c + 2 * p.d
    depth = sum(p.weight(k) for k in keys) / (reach - row)
    p.chain(keys, row, reach, p.curb - depth, p.curb, True)
    # Preserve all transverse passages. Reduce excess only on the free edge.
    front = max(t.bounds[3] for t in p.voids)
    lower = p.bounds(p.lift)
    anchor = p.anchors[p.links][0]
    turns = [x for x, z in p.shell.exterior.coords if base <= z <= p.base and x > anchor]
    start_x = max(x for x in turns if x <= c)
    head = union_all(
        [
            box(l, front, p.right, p.curb),
            box(c, p.curb, wall, y),
            box(c, y, start, base),
            box(start_x, base, wall, p.base),
        ]
    )
    floor = main_piece(snap(head & p.spare()))
    beyond = max(p.bounds(j)[2] for j in p.front_cores) + 2 * p.d
    reserve = box(beyond, front, p.right, p.curb) & floor
    diff = floor.area - p.A[p.street]
    if diff > 0:
        # Leave at least a circulation width beyond the last court.
        bottom = box(lower[2], base, wall, p.base)
        amount = min(diff, bottom.area - (wall - lower[2]) * 2 * p.d)
        if amount > 0:
            floor = snap(floor - cut(bottom, 1, amount, True))
            diff = floor.area - p.A[p.street]
        if diff > 0:
            floor = snap(floor - cut(reserve, 1, diff, True))
    p.put(p.street, floor)
    p.log.append(dict(role="street", area=floor.area, limit_x=start_x))
