"""Reusable frontage operations for pendant components and projecting clinical wings."""

from math import ceil, floor, sqrt
from itertools import pairwise
import networkx as nx
from ortools.sat.python import cp_model
from shapely import box, union_all
from .program import only, Unsupported


def apportion(p, groups, bays):
    """Minimise worst percentage load and then prefer the nearer bay for multi-interface blocks."""
    groups = sorted(groups, key=lambda g: (-sum(p.area[k] for k in g), g))
    weights = [ceil(sum(p.area[k] for k in g)) for g in groups]
    return balance_components(groups, weights, bays, p.log)


def balance_components(groups, weights, bays, log):
    """Assign whole groups to bays. Loads and capacities must use the same units."""
    caps = [floor(w * h) for w, h in bays]
    model = cp_model.CpModel()
    x = {(i, j): model.new_bool_var(f"b{i}_{j}") for i in range(len(groups)) for j in range(len(caps))}
    peak = model.new_int_var(0, 1000, "peak")
    for i in range(len(groups)):
        model.add_exactly_one(x[i, j] for j in range(len(caps)))
    for j, limit in enumerate(caps):
        model.add(1000 * sum(w * x[i, j] for i, w in enumerate(weights)) <= limit * peak)
    model.minimize(peak)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 2029
    solver.parameters.max_deterministic_time = 0.5
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise Unsupported("no assignment within frontage budget: " + solver.status_name(status))
    log.append(
        dict(
            operation="whole-component allocation",
            peak=solver.value(peak),
            slots=bays,
            capacities=caps,
            status=solver.status_name(status),
        )
    )
    return [[g for i, g in enumerate(groups) if solver.value(x[i, j])] for j in range(len(caps))]


def block(p, hub, group, face, outside, start):
    """A complete connected component occupies one bay. Direct siblings must touch the public face."""
    width = abs(outside - face)
    height = sum(p.area[k] for k in group) / width
    direct = p.adjacent(hub, group)
    if len(direct) == len(group):
        sub = p.graph.subgraph(group)
        first = p.sort(k for k in group if sub.degree(k) <= 1)[0]
        order = list(nx.dfs_preorder_nodes(sub, source=first, sort_neighbors=sorted))
        end = start
        for k in order:
            y = end + p.area[k] / width
            p.put(k, box(face, end, outside, y))
            end = y
    else:
        root = only(direct, "pendant access")
        inner = face + (outside - face) * p.area[root] / (width * height)
        p.put(root, box(face, start, inner, start + height))
        end = start
        for j in p.sort(set(group) - {root}):
            y = end + p.area[j] / abs(outside - inner)
            p.put(j, box(inner, end, outside, y))
            end = y
    return start + height


def stack(p, hub, groups, face, outside, lower, upper, job):
    def reach(g):
        # A narrow leaf (or the smallest nested leaf) must still receive a full frontage.
        net = sum(p.area[k] for k in g)
        direct = p.adjacent(hub, g)
        children = [p.area[k] for k in g if k not in direct]
        width = min(
            abs(face - outside),
            (
                min(p.area[k] for k in direct) * p.mm / 1300
                if not children
                else net * min(children) * p.mm / (1300 * sum(children))
            ),
        )
        return width

    length = sum(sum(p.area[k] for k in g) / reach(g) for g in groups)
    if length > upper - lower + 0.001:
        raise Unsupported("end clearance")
    # Redistribute spare length towards narrow rooms. The fit is computed on component
    # sections only. No extra whole-floor construction or change of programme is involved.
    net = [sum(p.area[k] for k in g) for g in groups]
    sizes = [a / reach(g) for a, g in zip(net, groups)]
    spare = upper - lower - sum(sizes)
    # Fund single-room consultation clearances first if the unmodified target permits it.
    for i, g in enumerate(groups):
        if len(g) == 1 and p.spaces[g[0]]["type"] == "consultation" and p.spaces[g[0]]["level"] == "room":
            width = 3400 / p.mm
            if net[i] / width >= 4200 / p.mm and 0 < width - sizes[i] <= spare:
                spare -= width - sizes[i]
                sizes[i] = width
    for _ in range(100):
        if spare < 0.005:
            break
        ratios = [n / max(v * v, 0.0001) for n, v in zip(net, sizes)]
        index = ratios.index(max(ratios))
        if ratios[index] < 1.1:
            break
        extra = min((upper - lower - length) / 90, spare)
        sizes[index] += extra
        spare -= extra
    spans = {tuple(g): v for g, v in zip(groups, sizes)}
    cursor = lower if job["mode"] == "frontage" else upper - sum(sizes)
    ordered = sorted(groups, key=lambda g: (-len(g), -sum(p.area[k] for k in g), g), reverse=job["flip"])
    for g in ordered:
        side = face + sum(p.area[j] for j in g) / spans[tuple(g)] * (1 if outside > face else -1)
        cursor = block(p, hub, g, face, side, cursor)


def fan(p, key, x, y, h, job):
    # Double bank around an area-bearing waiting node, without inventing another corridor.
    branches = p.local(key)
    total = sum(p.area[k] for g in branches for k in g)
    sections = apportion(p, branches, [(total / h, h)] * 2)
    a = x + sum(p.area[k] for g in sections[0] for k in g) / h
    b = a + p.area[key] / h
    end = b + sum(p.area[k] for g in sections[1] for k in g) / h
    p.put(key, box(a, y, b, y + h))
    for leaves, face, outside in [(sections[0], a, x), (sections[1], b, end)]:
        stack(p, key, leaves, face, outside, y, y + h, job)
    return end


def side_roots(p, hub):
    anchors = set(p.anchors) - p.relays
    groups = p.local(hub)
    doors = [g for g in groups if anchors & set(g)]
    return sorted(doors), sorted(g for g in groups if g not in doors)


def terminate(p, hub, job):
    """A projecting bar with a side door, terminal core and perpendicular collector."""
    x, r, top = p.cap(hub)
    collector = only(p.adjacent(hub, p.roles["collectors"]), "public collector")
    parent = only(p.adjacent(collector, [p.roles["centre"]]), "main connection")
    _, bottom = p.anchors[collector]
    core = only(p.adjacent(hub, p.cores), "side core")
    cx, cy, face, cy2 = p.cores[core].bounds
    links = {g[0]: k for g in p.local(hub) if len(g) == 1 for k in p.adjacent(g[0], p.cores)}
    head, tail = sorted(links, key=lambda k: p.cores[links[k]].centroid.y)
    head_core, tail_core = p.cores[links[head]], p.cores[links[tail]]
    # Use the outermost vertical jamb of the upper core for its landing.
    wall = min(head_core.bounds[0], r)
    gap = sum(abs(b - d) for (a, b), (c, d) in pairwise(head_core.exterior.coords) if a == c == wall)
    end = head_core.bounds[3]
    inner = wall - p.area[head] / gap
    p.put(head, box(inner, end - gap, wall, end))
    _, toe, reach, stop = tail_core.bounds
    last = reach + p.area[tail] / (stop - toe)
    p.put(tail, box(reach, toe, last, stop))
    next_to_core = p.adjacent(core, set(p.area) - p.relays)
    # Use the real first step of a notched core rather than its virtual bounding face.
    shelf = max(a for a, b in p.cores[core].exterior.coords if b == cy)
    inset = 0
    if next_to_core:
        k = only(next_to_core, "core side load")
        drop = min(b for a, b in p.cores[core].exterior.coords if b > cy) - cy
        p.put(k, box(shelf, cy, shelf + p.area[k] / drop, cy + drop))
        inset = (p.cells[k] & box(face, cy, inner, toe)).area
    outer = (inner * (toe - top) - face * (toe - cy) - inset - p.area[hub]) / (cy - top)
    if not face < outer < p.anchors[hub][0] < inner < r or last >= inner:
        raise Unsupported("entry not inside computed rail")
    rail = union_all([box(outer, top, inner, toe), box(face, cy, outer, toe)])
    p.put(hub, rail - union_all([p.cells[k] for k in next_to_core]))
    doors, free = side_roots(p, hub)
    side = only(doors, "side entrance")
    start = cy - sum(p.area[k] for k in side) / (outer - x)
    block(p, hub, side, outer, x, start)
    loose = [g for g in free if not set(g) & set(links)]
    # Fit the largest load beneath the core, and the other components along the facade.
    far = max(loose, key=lambda g: sum(p.area[k] for k in g))
    foot = block(p, hub, far, inner, r, end)
    stack(p, hub, [g for g in loose if g != far], outer, x, top, start, job)
    # Surveyed reentrant corner provides the second wing's start level.
    base = max(y for u, y in p.shell.exterior.coords if u == r)
    brace = min(
        (g for g in p.cores.values() if g.bounds[0] > r and g.bounds[1] >= base), key=lambda g: g.bounds[0]
    )
    right = brace.bounds[0]
    level = bottom - (p.area[collector] - (inner - last) * (bottom - toe)) / (right - inner)
    p.put(collector, union_all([box(inner, level, right, bottom), box(last, toe, inner, bottom)]))
    fans = p.adjacent(collector, p.roles["fans"])
    depth = level - max(foot, base)
    need = sum(p.area[k] + sum(p.area[j] for g in p.local(k) for j in g) for k in fans)
    depth = min(depth, sqrt(need / len(fans)) * job["aspect"])
    if depth * (right - inner) < need:
        raise Unsupported("fan depth")
    offset = inner + ((right - inner) - need / depth) * (1 if job["mode"] == "radial" else 0)
    for k in reversed(fans) if job["flip"] else fans:
        offset = fan(p, k, offset, level - depth, depth, job)
    p.log.append(
        dict(
            operation="terminal bar",
            hub=hub,
            collector=collector,
            main=parent,
            width=inner - outer,
            branch_depth=depth,
        )
    )
    return right, level


def returning(p, hub, job):
    """Spine with two flanks, core-facing crossbar and an end transfer."""
    left, right, top = p.cap(hub)
    gate = only(p.roles["entrance_peers"][hub], "cap gate")
    transfer = only(p.adjacent(hub, p.roles["transfers"]), "transfer interface")
    dock = p.cores[only(p.adjacent(transfer, p.cores), "return core")]
    inner_core = only(
        [p.cores[k] for k in p.adjacent(hub, p.cores) if p.cores[k].bounds[2] <= left], "crossbar landing"
    )
    outer_cores = [p.cores[k] for k in p.adjacent(hub, p.cores) if p.cores[k].bounds[0] > left]
    face = min(g.bounds[0] for g in outer_cores)
    cap = min(g.bounds[1] for g in outer_cores)
    toe = max(g.bounds[3] for g in outer_cores)
    stop = dock.bounds[1]
    across, landing = inner_core.bounds[2], inner_core.bounds[1]
    # The longitudinal rail and crossbar share a single area target.
    inside = (face * (stop - top) - across * (stop - landing) - p.area[gate] - p.area[hub]) / (landing - top)
    if not inside < p.anchors[gate][0] < face:
        raise Unsupported("cap off rail")
    start = top + p.area[gate] / (face - inside)
    cap_end = start
    p.put(gate, box(inside, top, face, start))
    p.put(hub, union_all([box(inside, start, face, stop), box(across, landing, inside, stop)]))
    doors, free = side_roots(p, hub)
    side = only([g for g in doors if gate not in g], "side vestibule")
    external = only(set(side) & set(p.anchors), "side anchor")
    centre = p.anchors[external][1]
    height = sum(p.area[k] for k in side) / (right - face)
    start = min(centre - height / 2, cap - height)
    block(p, hub, side, face, right, start)
    # Reserve two broad windows for directly connected shaft landings.
    bays = [(inside, left, cap_end, landing), (face, right, cap_end, start), (face, right, toe, stop)]
    slots = apportion(p, free, [(abs(a - b), v - y) for a, b, y, v in bays])
    for keys, (a, b, y, v) in zip(slots, bays):
        if not keys:
            continue
        minimum = sum(p.area[k] for g in keys for k in g) / (v - y)
        depth = minimum + (abs(b - a) - minimum) * (0.85 if job["mode"] == "frontage" else 0.15)
        stack(p, hub, keys, a, a + (depth if b > a else -depth), y, v, job)
    p.log.append(
        dict(
            operation="returning bar",
            hub=hub,
            rail_width=face - inside,
            crossbar=stop - landing,
            assignment=slots,
        )
    )
    return dock, transfer
