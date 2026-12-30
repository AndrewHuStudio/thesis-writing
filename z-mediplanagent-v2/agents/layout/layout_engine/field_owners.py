"""Place named groups and circulation by graph growth, exchanging shared cell boundaries."""
from collections import defaultdict
from itertools import pairwise
from .domains import neighbors, perimeter
from .field_mesh import connected, distances, fringe


def pin_contacts(problem, indoor, fixed, priority):
    """Extend entry anchors for explicitly required doors. Other links are checked at replay."""
    for row in problem.links:
        if row["kind"] == "indirect":
            continue
        a,b = row["a"],row["b"]
        if a in fixed and b in fixed:
            continue
        if b in fixed:
            a,b = b,a
        free = indoor - set(fixed.values())
        choices = [fixed[a]] if a in fixed else sorted(free,key=priority)
        for cell in choices:
            options = set(neighbors(cell)) & free
            if options:
                fixed[a] = cell
                fixed[b] = max(options,key=lambda p:(len(set(neighbors(p)) & free),priority(p)))
                break
        else:
            raise ValueError("required_contact")


def network(indoor, fixed, carriers, priority):
    """Connect nominated arrivals and expand until every remaining cell has a service face."""
    blocked = {p for k,p in fixed.items() if k not in carriers}
    usable = indoor-blocked
    if not connected(usable):
        raise ValueError("reserved_cut")
    seeds = {p for k,p in fixed.items() if k in carriers}
    focus = max(seeds or usable,key=lambda p:(len(set(neighbors(p))&usable),priority(p)))
    core = {focus}
    while seeds-core:
        away = distances(usable,core)
        tail = min(seeds-core,key=lambda p:(away[p],priority(p)))
        while tail not in core:
            core.add(tail)
            tail = min(set(neighbors(tail))&usable,key=lambda p:(away[p],priority(p)))
    while True:
        unseen = indoor - core - fringe(core)
        if not unseen and len(core) >= len(carriers):
            break
        fringe_cells = fringe(core) & usable
        if not fringe_cells:
            raise ValueError("service_coverage")
        toward = distances(usable|unseen,unseen) if unseen else {}
        def gain(p):
            return (len(set(neighbors(p)) & unseen),-toward.get(p,0),priority(p))
        core.add(max(fringe_cells,key=gain))
    return core


def districts(problem, core, fixed, carriers, boxes, priority):
    """Grow distinct connected territories. A stalled claim can be taken by another owner."""
    starts = {k:fixed[k] for k in carriers if k in fixed}
    groups = dict(problem.membership)
    for key in carriers:
        if key in starts:
            continue
        relative = [p for k,p in fixed.items() if groups[k]==groups[key]]
        spread = distances(core,starts.values()) if starts else {}
        def rank(p):
            gap = min((abs(x-p[0])+abs(y-p[1]) for x,y in relative),default=0)
            return (spread.get(p,0)-gap,priority(p))
        starts[key] = max(core-set(starts.values()),key=rank)
    regions = {k:{p} for k,p in starts.items()}
    remaining = core-set(starts.values())
    while remaining:
        changed = False
        for key, patch in sorted(regions.items(),key=lambda item:len(item[1])):
            for cell in sorted(fringe(patch)&remaining,key=priority):
                proposed = patch|{cell}
                if sum(cell_area(p,boxes) for p in proposed) > problem.rooms[key].maximum:
                    continue
                if perimeter(proposed,boxes.__getitem__):
                    patch.add(cell)
                    remaining.remove(cell)
                    changed = True
                    break
        if not changed:
            raise ValueError("group_boundary")
    return regions


def cell_area(p,boxes):
    x,y,r,t = boxes[p]
    return (r-x)*(t-y)


def assign(problem, indoor, boxes, fixed, carriers, phase, preferred):
    def priority(p):
        x,y = p[phase%2],p[1-phase%2]
        return (-x if phase&2 else x,-y if phase&4 else y)

    pin_contacts(problem,indoor,fixed,priority)
    core = network(indoor,fixed,carriers,priority)
    seats = indoor-core
    need = len(problem.rooms)-len(carriers)
    if len(seats)<need:
        raise ValueError("remaining_capacity")
    # Keep surplus area usable. Grow shared space without consuming a reserved room.
    while len(seats)>need:
        options = fringe(core)&seats-set(fixed.values())
        if not options:
            raise ValueError("reserved_capacity")
        cell = max(options,key=lambda p:(len(set(neighbors(p))&core),priority(p)))
        core.add(cell)
        seats.remove(cell)

    owners = districts(problem,core,fixed,carriers,boxes,priority)
    by_group = defaultdict(set)
    groups = dict(problem.membership)
    for k,p in fixed.items():
        if k not in carriers:
            owners[k] = {p}
            seats.remove(p)
    for key,patch in owners.items():
        by_group[groups[key]].update(patch)

    def accepts(key,p):
        r = problem.rooms[key]
        x,y,a,b = boxes[p]
        return r.minimum <= (a-x)*(b-y) <= r.maximum and min(a-x,b-y)>=r.min_side

    pending = [k for k in problem.rooms if k not in owners]
    # Cell size and entry membership are constraints. Department proximity is a tie breaker.
    demand = {k:{p for p in seats if accepts(k,p)} for k in pending}
    while pending:
        key = min(pending,key=lambda k:(len(demand[k]&seats),not by_group[groups[k]]))
        options = demand[key]&seats
        if not options:
            raise ValueError("room_domain")
        prior = by_group[groups[key]]
        def affinity(p):
            return (len(set(neighbors(p))&prior),
                    -min((abs(p[0]-x)+abs(p[1]-y) for x,y in prior),default=0),priority(p))
        cell = max(options,key=affinity)
        owners[key] = {cell}
        prior.add(cell)
        seats.remove(cell)
        pending.remove(key)
    exchange(problem, owners, carriers, fixed, accepts)
    grow_service_spaces(problem, owners, carriers, fixed, boxes, preferred, priority)
    return owners


def exchange(problem, owners, carriers, fixed, accepts):
    """Reallocate peripheral seats along declared trips without moving any service anchor."""
    graph = {key:set() for key in owners}
    for trip in problem.journeys.values():
        for a,b in pairwise(trip["stops"]):
            graph[a].add(b)
            graph[b].add(a)
    leaves = [k for k in owners if k not in carriers and k not in fixed]
    spine = set().union(*(owners[k] for k in carriers))
    def cost(cell, targets):
        travel = distances(spine | {cell}, [cell])
        return sum(min(travel[p] for p in fringe(owners[t]) & spine) for t in targets)
    for key in leaves:
        if not graph[key]:
            continue
        p, = owners[key]
        best = 0
        swap = None
        for other in leaves:
            if other == key or other in graph[key]:
                continue
            q, = owners[other]
            if not (accepts(key,q) and accepts(other,p)):
                continue
            gain = (cost(p,graph[key]) + cost(q,graph[other])
                    - cost(q,graph[key]) - cost(p,graph[other]))
            if gain > best:
                best,swap = gain,other
        if swap:
            owners[key],owners[swap] = owners[swap],owners[key]


def grow_service_spaces(problem, owners, carriers, fixed, boxes, preferred, priority):
    """Use removable cells for requested larger rooms while protecting all service faces."""
    spine = set().union(*(owners[k] for k in carriers))
    leaves = [k for k in owners if k not in carriers]
    for key in sorted(preferred,key=preferred.get,reverse=True):
        if key not in leaves:
            continue
        room = owners[key]
        def area(patch):
            return sum(cell_area(p,boxes) for p in patch)
        while area(room)<preferred[key]*1_000_000:
            choices = (fringe(room)&spine)-set(fixed.values())
            for cell in sorted(choices,key=priority):
                owner = next(k for k in carriers if cell in owners[k])
                left = owners[owner]-{cell}
                if not connected(left) or not connected(spine-{cell}):
                    continue
                if area(left) < problem.rooms[owner].minimum or area(room|{cell}) > problem.rooms[key].maximum:
                    continue
                if not all(fringe(owners[k]) & (spine-{cell}) for k in leaves):
                    continue
                if not perimeter(left,boxes.__getitem__) or not perimeter(room|{cell},boxes.__getitem__):
                    continue
                room.add(cell)
                spine.remove(cell)
                owners[owner]=left
                break
            else:
                break
