"""Place changeable circulation seeds and route a provisional skeleton on the actual bay cuts."""
from .domains import neighbors
from .field_mesh import distances, fringe


def skeleton(indoor, anchors, carriers, preference, key_order):
    """Spatially distribute starts and join the closest reachable branches on this site.

    Only exterior arrivals are immutable. The result is a preference during subdivision,
    so a constrained clinical room can displace a branch or its provisional centre.
    """
    seeds = {k: p for k, p in anchors.items() if k in carriers}
    missing = [r for r in carriers if r not in seeds]
    inner = {p for p in indoor if all(q in indoor for q in neighbors(p))}
    while missing:
        k = max(missing, key=lambda r: sum(preference[r].get(t, 0) for t in anchors))
        missing.remove(k)
        spread = distances(indoor, seeds.values()) if seeds else {}
        free = indoor - set(anchors.values()) - set(seeds.values())
        if not free:
            raise ValueError("circulation_seeds")
        links = [(p, w) for t, w in preference[k].items() if (p := anchors.get(t)) is not None]
        def priority(p):
            cost = sum((abs(p[0]-q[0])+abs(p[1]-q[1]))*w for q, w in links)
            return spread.get(p, 0) - cost/(1 + sum(w for _, w in links)), p in inner, key_order(p)
        seeds[k] = max(free, key=priority)

    tree = {next(iter(seeds.values()))}
    terminals = set(seeds.values()) | set(anchors.values())
    while terminals - tree:
        depth = distances(indoor, tree)
        point = min(terminals - tree, key=lambda p: (depth[p], key_order(p)))
        direction = None
        while point not in tree:
            tree.add(point)
            options = [q for q in neighbors(point) if depth.get(q) == depth[point] - 1]
            def continuation(q):
                return (q[0]-point[0], q[1]-point[1]) == direction, q in inner, key_order(q)
            nxt = max(options, key=continuation)
            direction = nxt[0]-point[0], nxt[1]-point[1]
            point = nxt
    return seeds, tree


def placement_cost(plan, k, seeds, anchors, owners, free, route, scale):
    """Measure prospective service faces, including the entry-to-waiting leg."""
    targets = []
    for peer, weight in plan.affinities[k].items():
        if peer in owners:
            points = owners[peer]
        elif peer in anchors or peer in seeds:
            points = {anchors[peer] if peer in anchors else seeds[peer]}
        else:
            continue
        pair = frozenset((peer, k))
        exact = pair in plan.movements or pair in plan.service
        targets.append((points, weight, exact))
    # Reach through still-free cells, never across a court or an already assigned room.
    distances_to = []
    for points, weight, exact in targets:
        starts = (points & free) or (fringe(points) & free)
        if starts:
            distances_to.append((distances(free, starts), weight, exact, points))

    def cost(patch, boundary):
        value = len(route & patch) / len(patch)
        alternative = None
        for steps, weight, exact, points in distances_to:
            distance = min(steps.get(q, len(free)) for q in patch)
            if exact:
                # A room can also share the route in front of a clinical station.
                common_face = points & boundary or (fringe(points) & boundary & free)
                value += weight * (distance / scale + int(not common_face))
            else:
                # Competing corridors are alternatives. Summing all equal logits
                # would attract a room to their centre, far from any usable face.
                penalty = -weight / (1 + distance)
                alternative = penalty if alternative is None else min(alternative, penalty)
        if alternative is not None:
            value += alternative
        return value
    return cost


def relocate(seeds, anchors, free, key_order):
    starts = {k: p for k, p in seeds.items() if p in free}
    for k, p in seeds.items():
        if k in starts:
            continue
        if k in anchors:
            raise ValueError("lost_arrival")
        options = free - set(starts.values())
        starts[k] = min(options, key=lambda q: (abs(q[0]-p[0])+abs(q[1]-p[1]), key_order(q)))
    return starts


def route_claims(problem, free, owners, seeds, key_order):
    """Trace station-to-station corridors before territorial growth.

    A claim discourages a carrier that excludes this traveller from occupying
    the trace. If geometry defeats the preference, actual route replay decides.
    """
    from collections import defaultdict
    from itertools import pairwise

    faces = {k: fringe(patch) & free for k, patch in owners.items()}
    faces.update({k: {p} for k, p in seeds.items()})
    claims = defaultdict(set)

    def trace(a, b, actor, avoid):
        banned = {k for k in seeds if actor not in problem.rooms[k].access or k in avoid}
        if not banned or not faces[a] or not faces[b]:
            return
        if a in owners and b in owners and fringe(owners[a]) & owners[b] and (
                b in problem.waiting_services.get(a, ()) or actor not in ("patient", "staff")):
            return
        depth = distances(free, faces[a])
        p = min(faces[b], key=lambda q: (depth[q], key_order(q)))
        while True:
            claims[p].update(banned)
            if p in faces[a]:
                break
            p = min((q for q in neighbors(p) if depth.get(q) == depth[p]-1), key=key_order)

    for jid, trip in problem.journeys.items():
        rule = problem.journey_routes.get(jid, {})
        stops = trip["stops"]
        if rule.get("entrance"):
            arrival = next(e["room"] for e in problem.entries if e["id"] == rule["entrance"])
            stops = [arrival, *rule["via"], *stops]
        for a, b in pairwise(stops):
            if a != b:
                trace(a, b, trip["actor"], rule.get("avoid", ()))
    for hall, targets in problem.waiting_services.items():
        for target in targets:
            trace(hall, target, "patient", ())
    # Cover the rest of the schedule too. A listed trip may represent one of
    # many identical clinics. Staff-only branches must not cut off the others.
    restricted = {k for k in seeds if "patient" not in problem.rooms[k].access}
    origins = set().union(*(faces[e["room"]] for e in problem.entries
                            if e["role"] != "exit" and "patient" in e["actors"]))
    if restricted and origins:
        depth = distances(free, origins)
        for k, choices in faces.items():
            if not choices or "patient" not in problem.rooms[k].access:
                continue
            p = min(choices, key=lambda q: (depth[q], key_order(q)))
            while not restricted <= claims.get(p, set()):
                claims[p].update(restricted)
                if not depth[p]:
                    break
                p = min((q for q in neighbors(p) if depth.get(q) == depth[p]-1), key=key_order)
    return claims


def rebalance(problem, patches, boxes, fixed, claims, key_order):
    """Repair local area deficits by transferring removable neighbouring cells."""
    from .domains import perimeter
    from .field_owners import cell_area

    owner = {p: k for k, patch in patches.items() for p in patch}
    areas = {k: sum(cell_area(p,boxes) for p in patch) for k,patch in patches.items()}
    for k, patch in patches.items():
        while areas[k] < problem.rooms[k].minimum:
            offers = []
            for p in fringe(patch) & owner.keys():
                donor = owner[p]
                size = cell_area(p, boxes)
                if fixed.get(donor) == p or areas[k] + size > problem.rooms[k].maximum:
                    continue
                slack = areas[donor] - size - problem.rooms[donor].minimum
                if slack < 0 or not perimeter(patches[donor] - {p}, boxes.__getitem__):
                    continue
                if not perimeter(patch | {p}, boxes.__getitem__):
                    continue
                offers.append((k in claims.get(p, ()), -slack, key_order(p), p, donor, size))
            if not offers:
                break
            _, _, _, p, donor, size = min(offers)
            patch.add(p)
            patches[donor].remove(p)
            owner[p] = k
            areas[k] += size
            areas[donor] -= size
