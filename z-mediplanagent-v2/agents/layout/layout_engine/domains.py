"""Finite whole-site partitions. A choice is a connected set, not a room template."""
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from math import ceil, floor, isqrt

from services.geometry.fabric import metres
from services.geometry.geometry import box_test, corners
from services.geometry.regions import Region

# Additional work units for materializing a grid cell or growing a set. Search guards,
# not dimensions, room limits or claims about actual byte counts.
CELL_WORK = 256
GROWTH_WORK = 32


@dataclass(frozen=True)
class Choice:
    cells: frozenset
    fringe: frozenset
    region: Region


def neighbors(cell):
    x, y = cell
    return (x-1, y), (x+1, y), (x, y-1), (x, y+1)


def perimeter(cells, box):
    """Cancel reverse edges. Reject point pinches and multiple rings including internal holes."""
    edges = set()
    for cell in cells:
        vertices = corners(box(cell))
        for a, b in zip(vertices, (*vertices[1:], vertices[0])):
            if (b, a) in edges:
                edges.remove((b, a))
            else:
                edges.add((a, b))
    forward = dict(edges)
    if len(forward) != len(edges):
        return None
    start = p = min(forward)
    ring = []
    while p in forward:
        ring.append(p)
        p = forward.pop(p)
    if p != start or forward:
        return None
    vertices = []
    for i, a in enumerate(ring):
        prev, nxt = ring[i-1], ring[(i+1) % len(ring)]
        if prev[0] != nxt[0] and prev[1] != nxt[1]:
            vertices.append(metres(a))
    return vertices


def pitches_for(problem):
    """Derive trial spacings from this schedule and span. A trial never changes an area band."""
    sides = {r.min_side for r in problem.rooms.values() if r.min_side}
    sides.update(isqrt(ceil(r.minimum)) for r in problem.rooms.values())
    sides.update(isqrt(int(r.maximum)) for r in problem.rooms.values())
    if problem.max_span:
        sides.add(problem.max_span)
    values = sorted(v for v in sides if v > 0)
    for x in values:
        yield x, x
    for x, y in product(values, repeat=2):
        if x != y:
            yield x, y


def grid(problem, pitch, charge):
    """Center each trial tessellation on the surveyed buildable extent, including the redline apron."""
    axes, origins = [], []
    for k, step in enumerate(pitch):
        survey = [p[k] for p in problem.buildable]
        land = [p[k] for p in problem.redline]
        # Allow perimeter columns their half-width. No surveyed coordinate is rounded outwards.
        span = max(survey) - min(survey)
        n = max(1, floor((span - problem.column_size) / step))
        origin = floor((max(survey) + min(survey) - n * step) / 2)
        origins.append(origin)
        axes.append(range(ceil(Fraction(min(land)-origin, step)), floor(Fraction(max(land)-origin, step))))

    def box(cell):
        x, y = (p + i * step for p, i, step in zip(origins, cell, pitch))
        return x, y, x+pitch[0], y+pitch[1]

    # Account for the cell sets before constructing the Cartesian product.
    charge(len(axes[0]) * len(axes[1]) * (CELL_WORK + len(problem.buildable) + len(problem.redline)))
    covers = box_test(problem.redline)
    outside = {p for p in product(*axes) if covers(box(p))}
    inside = {p for p in outside if problem.covers_box(box(p))}
    return box, inside, outside


def variables(problem):
    return [*problem.rooms, *((i, j) for i, s in enumerate(problem.outdoor) for j in range(s["count"]))]


def domains(problem, pitch, depth, charge, trial):
    """Grow all edge-connected subsets up to this iteration's size, sharing repeated room domains."""
    box, inside, outside = grid(problem, pitch, charge)
    trial["indoor_cells"] = len(inside)
    extent = outside if any(s["kind"] != "courtyard" for s in problem.outdoor) else inside
    area = pitch[0] * pitch[1]
    minimum = sum(ceil(r.minimum / area) for r in problem.rooms.values())
    n_outdoor = sum(s["count"] for s in problem.outdoor)
    n_courts = sum(s["count"] for s in problem.outdoor if s["kind"] == "courtyard")
    if minimum + n_outdoor > len(extent) or minimum + n_courts > len(inside):
        return {}, 0
    court_limit = len(inside) - minimum - n_courts + 1
    exterior_limit = len(extent) - minimum - n_outdoor + 1
    largest = max(int(r.maximum // area) for r in problem.rooms.values())
    if n_outdoor:
        largest = max(largest, exterior_limit if n_outdoor > n_courts else court_limit)
    limit = min(len(extent), largest)
    by_room = {r: [] for r in problem.rooms.values()}
    exterior, courts = [], []
    frontier = {frozenset((p,)) for p in extent}
    for n in range(1, min(limit, depth)+1):
        if not frontier:
            break
        following = set()
        interested = [r for r in by_room if r.minimum <= area*n <= r.maximum]
        for cells in sorted(frontier, key=lambda c: sorted(c)):
            charge((4*n)**2 + CELL_WORK)
            fringe = frozenset(p for cell in cells for p in neighbors(cell) if p not in cells)
            if n < min(depth, limit):
                charge((n+GROWTH_WORK) * len(fringe))
                following.update(cells | {p} for p in fringe & extent)
            indoor = cells <= inside
            allow_court = n_courts and n <= court_limit and indoor and fringe <= inside
            allow_exterior = n_outdoor > n_courts and n <= exterior_limit
            if not (indoor and interested or allow_court or allow_exterior):
                continue
            vertices = perimeter(cells, box)
            if not vertices:
                continue
            region = Region.parse(vertices)
            choice = Choice(cells, fringe, region)
            if indoor:
                for room in interested:
                    if region.width >= room.min_side:
                        by_room[room].append(choice)
                if allow_court:
                    courts.append(choice)
            if allow_exterior:
                exterior.append(choice)
        frontier = following
    result = {rid: by_room[r] for rid, r in problem.rooms.items()}
    for i, s in enumerate(problem.outdoor):
        choices = courts if s["kind"] == "courtyard" else exterior
        for j in range(s["count"]):
            result[i, j] = choices
    return result, limit
