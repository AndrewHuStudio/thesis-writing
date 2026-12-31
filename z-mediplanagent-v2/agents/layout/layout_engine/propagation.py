"""Necessary conditions for finite placement domains. None proves a site infeasible."""
from services.geometry.fabric import DOOR_WIDTH, WINDOW_WIDTH
from services.geometry.inputs import DOORS
from .domains import neighbors


def contact_capacity(values, adjacent, courts):
    """Edges between one-cell regions alternate checkerboard colours on any orthogonal mesh.

    For each connected component try both colourings against its domains. Add the smaller
    demand per colour across independent components. Only a shortage is conclusive.
    Exterior space outside the building cannot contribute capacity to rooms or courts.
    """
    singles = {}
    for key, domain in values.items():
        if isinstance(key, tuple) and key not in courts:
            continue
        if domain and all(len(c.cells) == 1 for c in domain):
            singles[key] = {next(iter(c.cells)) for c in domain}
    if not singles:
        return None
    # Interior courts cannot overlap or serve as one another's enclosing walls.
    # A single cell excludes at most itself and its four side neighbours.
    narrow = [k for k in singles if k in courts and len(singles[k]) <= 5]
    for key in singles:
        if key not in courts:
            continue
        for other in narrow:
            if other != key:
                singles[key] = {p for p in singles[key] if singles[other] - {p, *neighbors(p)}}
    possible = {k: {(x+y) % 2 for x, y in cells} for k, cells in singles.items()}
    used = set()
    needed = [0, 0]
    scope = dict(scope="single_cell_mesh", variables=list(singles))
    for key in singles:
        if key in used:
            continue
        labels = {key: 0}
        stack = [key]
        while stack:
            u = stack.pop()
            for v in adjacent[u]:
                if v not in singles:
                    continue
                if v not in labels:
                    labels[v] = 1-labels[u]
                    stack.append(v)
                elif labels[v] == labels[u]:
                    return dict(**scope, code="odd_contact_cycle")
        used.update(labels)
        options = [flip for flip in (0, 1) if all((tag ^ flip) in possible[k] for k, tag in labels.items())]
        if not options:
            return dict(**scope, code="contact_colours")
        for colour in (0, 1):
            needed[colour] += min(sum((tag ^ flip) == colour for tag in labels.values()) for flip in options)

    cells = set().union(*singles.values())
    shortages = []
    for colour, count in enumerate(needed):
        available = sum((x+y) % 2 == colour for x, y in cells)
        if count > available:
            shortages.append(dict(colour=colour, required=count, available=available))
    if shortages:
        return dict(**scope, code="contact_capacity", shortages=shortages)


def proof_persists(problem, pitch, proof, indoor_capacity):
    """Larger exterior choices cannot change a proof on permanently single-cell variables."""
    area = pitch[0]*pitch[1]
    n_courts = sum(s["count"] for s in problem.outdoor if s["kind"] == "courtyard")
    for key in proof["variables"]:
        if isinstance(key, tuple):
            if indoor_capacity > len(problem.rooms) + n_courts:
                return False
        elif problem.rooms[key].maximum >= 2*area:
            return False
    return True


def opening_lengths(problem):
    """A continuous opening must fit between the protected endpoints of a real common wall."""
    spans = {}
    margin = 2 * ((problem.column_size+1)//2 + 1)
    for link in problem.links:
        kind = link["kind"]
        if kind in DOORS or kind == "window":
            pair = frozenset((link["a"], link["b"]))
            width = DOOR_WIDTH if kind in DOORS else WINDOW_WIDTH
            spans[pair] = max(spans.get(pair, 0), width+margin)
    return spans


def unsupported_court(choices, courts, pending, charge):
    """Every exterior cell incident to a court must still admit an indoor owner."""
    if not courts.intersection(choices):
        return None
    covered = set()
    for key, value in choices.items():
        if isinstance(key, str):
            covered.update(value.cells)
    missing = set().union(*(choices[k].fringe for k in courts if k in choices)) - covered
    if not missing:
        return None
    for key, (domain, _) in pending.items():
        if isinstance(key, str):
            charge(len(domain))
            for choice in domain:
                missing.difference_update(choice.cells)
                if not missing:
                    return None
    return len(missing)



def wall_capacity(problem):
    """A transversal through a room has at least min_side per interior interval.

    Each interval contributes two endpoints to the integral of wall lengths. So each
    orientation contributes at most twice the maximum area divided by the short side.
    A contact has protected posts at both ends. Count just the largest aperture on each
    distinct face pair, so splitting apertures over different walls cannot invalidate the bound.
    """
    spans = opening_lengths(problem)
    for index, (rid, room) in enumerate(problem.rooms.items()):
        if not room.min_side:
            continue
        lengths = [width for pair, width in spans.items() if rid in pair]
        upper = int(4 * room.maximum // room.min_side)
        if sum(lengths) > upper:
            return dict(code="wall_capacity", scope="prototype_openings", room_index=index,
                        interface_count=len(lengths), required_mm=sum(lengths), upper_mm=upper)
    return None


def square_capacity(problem):
    """Mesh-independent packing bound for the orthogonal verifier's two transverse widths.

    If every nonempty horizontal and vertical section is at least d, area is at least
    d times each projected extent. Area <= d² then forces a square of side d.
    Two lower left corners in one half-open d-by-d bin imply overlapping interiors.
    No assumption about the coordinates of actual walls is needed.
    """
    required = [(rid, room.min_side) for rid, room in problem.rooms.items()
                if room.min_side and room.maximum == room.min_side**2]
    xs, ys = zip(*problem.buildable)
    for d in sorted({side for _,side in required}, reverse=True):
        ids = [rid for rid, side in required if side >= d]
        upper = int((max(xs)-min(xs))//d) * int((max(ys)-min(ys))//d)
        if len(ids) > upper:
            return dict(code="square_capacity", scope="orthogonal_short_side", rooms=ids,
                        required=len(ids), available=upper, side_mm=d)
    return None

def unsupported_void(choices, courts, remaining, charge):
    """Flood the current cell complement. Later choices cannot reopen an enclosed gap.

    All cuts in this trial form one Cartesian arrangement, even with unequal bay widths.
    Only an indoor room or a declared inner court can claim enclosed cells.
    """
    taken = set()
    for key, choice in choices.items():
        if isinstance(key, str) or key in courts:
            taken.update(choice.cells)
    if not taken:
        return 0
    xs, ys = zip(*taken)
    left, right = min(xs), max(xs)
    bottom, top = min(ys), max(ys)
    if right-left < 2 or top-bottom < 2:
        return 0
    charge((right-left+1)*(top-bottom+1))
    missing = {(x,y) for x in range(left,right+1) for y in range(bottom,top+1)} - taken
    queue = [(x,y) for x,y in missing if x in (left,right) or y in (bottom,top)]
    missing.difference_update(queue)
    while queue and missing:
        for cell in neighbors(queue.pop()):
            if cell in missing:
                missing.remove(cell)
                queue.append(cell)
    if not missing:
        return 0
    for key, (domain, _) in remaining.items():
        if isinstance(key, str) or key in courts:
            charge(len(domain))
            for choice in domain:
                missing.difference_update(choice.cells)
                if not missing:
                    return 0
    return len(missing)


def capacity_shortage(remaining, charge=None):
    """A union of live cells must cover the minimum cardinality of its owners.

    Prefixes of increasingly broad domains give necessary conditions, not a
    packing proof. Counts use atomic cells on this mesh, even with unequal widths.
    """
    pools = {}
    for key, (domain, _) in remaining.items():
        if isinstance(key, str):
            pools.setdefault(id(domain), (domain, []))[1].append(key)
    covered, owners, demand = set(), [], 0
    for values, keys in sorted(pools.values(), key=lambda item: len(item[0])):
        if charge:
            charge(len(values))
        demand += min(len(v.cells) for v in values)*len(keys)
        owners.extend(keys)
        for value in values:
            covered.update(value.cells)
        if len(covered) < demand:
            return owners
    return []
