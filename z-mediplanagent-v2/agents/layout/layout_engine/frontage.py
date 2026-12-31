"""Function-sized rectangular domains on a frame, preserving a connected shared circulation remainder."""

from collections import defaultdict
from itertools import pairwise

from .bay_design import size_options, structural_nodes
from .field_mesh import connected, fringe, distances
from .field_owners import cell_area
from .domains import neighbors, perimeter
from .service_field import placement_cost, rebalance, relocate, route_claims, skeleton


def divide_core(problem, core, seeds, carriers, boxes, key_order, demand, claims=None):
    """Spread territories by walking the available circulation graph, respecting area bands."""
    starts = {k: seeds[k] for k in carriers if k in seeds}
    for key in carriers:
        if key in starts:
            continue
        distance = distances(core, starts.values()) if starts else {}
        starts[key] = max(core - set(starts.values()), key=lambda p: (distance.get(p, 0), key_order(p)))
    patches = {k: {p} for k, p in starts.items()}
    areas = {k: cell_area(p, boxes) for k, p in starts.items()}
    goals = {k: demand[k][0] * demand[k][1] for k in patches}
    vacant = core - set(starts.values())
    protect = bool(claims)
    while vacant:
        changed = False

        def priority(k):
            return (areas[k] >= problem.rooms[k].minimum, areas[k] / goals[k])

        for k in sorted(patches, key=priority):
            shape = patches[k]
            options = fringe(shape) & vacant
            if protect:
                options = {p for p in options if k not in claims.get(p, ())}

            def rank(p):
                return (len(set(neighbors(p)) & shape), key_order(p))

            for p in sorted(options, key=rank, reverse=True):
                growth = cell_area(p, boxes)
                if areas[k] + growth > problem.rooms[k].maximum:
                    continue
                if not perimeter(shape | {p}, boxes.__getitem__):
                    continue
                shape.add(p)
                areas[k] += growth
                vacant.remove(p)
                changed = True
                break
        if not changed:
            if protect:
                # An approximate trace can move. Actual actor restrictions are
                # still mandatory at Topology replay and again after fitting.
                protect = False
                continue
            raise ValueError("circulation_boundary")
    if claims is not None and any(areas[k] < problem.rooms[k].minimum for k in patches):
        fixed = {e["room"]: starts[e["room"]] for e in problem.entries if e["room"] in starts}
        rebalance(problem, patches, boxes, fixed, claims, key_order)
        areas = {k: sum(cell_area(p, boxes) for p in patch) for k, patch in patches.items()}
    for k in patches:
        if areas[k] < problem.rooms[k].minimum:
            raise ValueError("arrival_area")
    return patches


def carve(problem, indoor, boxes, anchors, carriers, phase, frame, demand, trial, guidance=None):
    def key_order(p):
        a, b = p[phase % 2], p[1 - phase % 2]
        return (-a if phase & 2 else a, -b if phase & 4 else b)

    # Only exterior arrivals are fixed. An interior link needs a wall, not two prescribed cells.
    anchors = dict(anchors)
    if guidance is not None:
        seeds, route = skeleton(indoor, anchors, carriers, guidance.affinities, key_order)
        trial["planned_route_cells"] = len(route)
    by_id = dict(problem.membership)
    groups = defaultdict(set)
    for k, p in anchors.items():
        groups[by_id[k]].add(p)
    nodes = structural_nodes(frame, boxes)
    usable = {p: boxes[p] for p in indoor}
    owners = {}
    free = set(indoor)
    occupied = set(anchors.values())
    pending = [k for k in problem.rooms if k not in carriers]
    cache = {}
    pools = {}
    wanted = {}
    for k in pending:
        room = problem.rooms[k]
        signature = (room.minimum, room.maximum, room.min_side, tuple(demand[k]))
        if signature not in cache:
            cache[signature] = size_options(room, demand[k], usable, nodes)
        options = cache[signature]
        pools[k] = [
            (cost, patch)
            for cost, patch in options
            if (k not in anchors or anchors[k] in patch) and not ((occupied - {anchors.get(k)}) & patch)
        ]
        if not pools[k]:
            trial["empty"] = k
            raise ValueError("room_size")
        wanted[k] = min(len(patch) for _, patch in pools[k])
    access = {}
    physical = {k: set() for k in problem.rooms}
    for e in problem.links:
        if e["kind"] != "indirect":
            physical[e["a"]].add(e["b"])
            physical[e["b"]].add(e["a"])
    if guidance is not None:
        for k in physical:
            physical[k].update(guidance.constrained[k])
    trips = defaultdict(set)
    for journey in problem.journeys.values():
        for a, b in pairwise(journey["stops"]):
            trips[a].add(b)
            trips[b].add(a)

    minimum = sum(wanted.values())
    if minimum + len(carriers) > len(free):
        raise ValueError("capacity")
    trial["minimum_cells"] = minimum
    # Prioritise restricted domains. The room schedule fixes neither a row nor an orientation.
    pending.sort(
        key=lambda k: (
            k not in anchors,
            not physical[k],
            not trips[k] if guidance is not None else False,
            -wanted[k],
            len(pools[k]),
            -demand[k][0] * demand[k][1],
        )
    )
    while pending:
        k = next((r for r in pending if physical[r] & (owners.keys() | anchors.keys())), pending[0])
        pending.remove(k)
        trial["placed"] = len(owners)
        mandatory = physical[k] & owners.keys()
        related = trips[k] & owners.keys()
        focus = set().union(*(owners[r] for r in related)) or groups[by_id[k]]
        if focus:
            cx = sum(x for x, y in focus) / len(focus)
            cy = sum(y for x, y in focus) / len(focus)
        if guidance is not None:
            service_cost = placement_cost(guidance, k, seeds, anchors, owners, free, route, len(indoor)**0.5)
        minimum -= wanted[k]
        reserve = minimum + len(carriers)
        candidates = []
        for error, patch in pools[k]:
            if not patch <= free or len(free) - len(patch) < reserve:
                continue
            boundary = fringe(patch)
            if not all(boundary & owners[r] for r in mandatory):
                continue
            if any(anchors[r] not in boundary for r in physical[k] if r in carriers and r in anchors):
                continue
            p = min(patch)
            dist = abs(cx - p[0]) + abs(cy - p[1]) if focus else 0
            links = len(boundary - free)
            # Exposed sides reduce fragmentation. Association and size remain separate terms.
            score = error + len(boundary & free) / len(boundary) + dist / (len(indoor) ** 0.5)
            if guidance is not None:
                score += service_cost(patch, boundary) + int(not links)
            candidates.append((not links and guidance is None, score, key_order(p), patch, boundary))
        for _, _, _, patch, boundary in sorted(candidates, key=lambda row: row[:3]):
            if not (boundary & free) or any(not (face - patch) for face in access.values()):
                continue
            rest = free - patch
            if any(
                not any(next_patch <= rest and next_patch & boundary for _, next_patch in pools[peer])
                for peer in physical[k]
                if peer in pending
            ):
                continue
            if not connected(rest):
                continue
            free = rest
            owners[k] = patch
            groups[by_id[k]].update(patch)
            access = {r: face - patch for r, face in access.items()}
            access[k] = boundary & free
            break
        else:
            trial["blocked"] = k
            raise ValueError("service_frontage")
    claims = None
    if guidance is not None:
        trial["retained_route_cells"] = len(route & free)
        anchors = relocate(seeds, anchors, free, key_order)
        claims = route_claims(problem, free, owners, anchors, key_order)
        trial["protected_cells"] = len(claims)
        for k, p in list(anchors.items()):
            if k in claims.get(p, ()) and k not in {e["room"] for e in problem.entries}:
                options = {q for q in free - set(anchors.values()) if k not in claims.get(q, ())}
                if options:
                    anchors[k] = min(options, key=lambda q: (abs(p[0]-q[0])+abs(p[1]-q[1]), key_order(q)))
    owners.update(divide_core(problem, free, anchors, carriers, boxes, key_order, demand, claims))
    return owners
