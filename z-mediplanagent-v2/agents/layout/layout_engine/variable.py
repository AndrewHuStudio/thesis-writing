"""Nonuniform strip intersections from exact area intervals and structural clearances.

A strip is a coordinate interval, never a functional row. Choices can bridge consecutive
strips and change depth at their common edge. Both axis orientations are searched.
"""
from fractions import Fraction
from itertools import product
from math import ceil, floor

from services.geometry.fabric import opening_lengths
from services.geometry.geometry import box_test
from services.geometry.regions import Region
from .domains import Choice, CELL_WORK, neighbors, perimeter


def lengths(room, depth, extent):
    """For a given depth the full closed interval is valid for area and short side."""
    if depth < room.min_side:
        return ()
    low = max(1, room.min_side, ceil(room.minimum / depth))
    high = min(extent, floor(room.maximum / depth))
    if low > high:
        return ()
    return tuple(dict.fromkeys((low, high, (low+high)//2)))


def stations(lo, hi, widths, clearances, charge):
    """Project from both setbacks and slide by the space needed for a real opening."""
    cuts = {lo, hi}
    for width in widths:
        count = (hi-lo)//width
        charge((count+1)*CELL_WORK)
        for i in range(count+1):
            cuts.update((lo+i*width, hi-i*width))
    # Contact changes at wall ends, and when an endpoint just clears an aperture.
    for length in clearances:
        charge(len(cuts))
        cuts.update(v+d for v in tuple(cuts) for d in (-length, length) if lo < v+d < hi)
    # The next wall can follow a *different* bay. Include cumulative junctions
    # from every phase, retaining the single-width and aperture events above.
    sizes = sorted(widths)
    if len(sizes) > 1:
        for phase in range(len(sizes)):
            offset, i = 0, phase
            while offset <= hi-lo:
                charge(2)
                cuts.update((lo+offset, hi-offset))
                offset += sizes[i]
                i = (i+1) % len(sizes)
    return sorted(cuts)


def variable_domains(problem, axis, pitch, charge, trial):
    c = 1-axis
    pad = (problem.column_size+1)//2
    (left, right), (bottom, top) = [
        (ceil(min(p[k] for p in problem.buildable))+pad,
         floor(max(p[k] for p in problem.buildable))-pad) for k in (axis,c)]
    count = (top-bottom)//pitch
    if count <= 0 or left >= right:
        return {}
    by_room = {r: [] for r in problem.rooms.values()}
    charge(count*(CELL_WORK + len(by_room)))
    widths = {w for r in by_room for n in range(1, count+1)
              for w in lengths(r, n*pitch, right-left)}
    if not widths:
        return {}
    cuts = stations(left, right, widths, sorted(set(opening_lengths(problem).values())), charge)
    origin = (bottom + top - count*pitch)//2
    # Continue the exterior domain into the redline apron, independently of setbacks.
    first = ceil(Fraction(min(p[c] for p in problem.redline)-origin, pitch))
    end = floor(Fraction(max(p[c] for p in problem.redline)-origin, pitch))
    if any(s["kind"] != "courtyard" for s in problem.outdoor):
        land = [p[axis] for p in problem.redline]
        cuts = sorted({*cuts, ceil(min(land)), floor(max(land))})
    else:
        first, end = 0, count
    trial.update(axis=axis, depth_mm=pitch, wall_stations=len(cuts), strips=count)

    def box(cell):
        i, j = cell
        x, y = cuts[i], origin+j*pitch
        return (x,y,cuts[i+1],y+pitch) if axis == 0 else (y,x,y+pitch,cuts[i+1])

    charge((len(cuts)-1)*(end-first)*CELL_WORK)
    covers = box_test(problem.redline)
    exterior = {p for p in product(range(len(cuts)-1),range(first,end)) if covers(box(p))}
    inside = {p for p in exterior if problem.covers_box(box(p))}
    courts, apron = [], []
    occupied = set()

    def add(cells, targets, *, outside=False):
        charge(len(cells)**2 + CELL_WORK)
        if not cells <= exterior:
            return
        indoor = cells <= inside
        if not indoor and not outside:
            return
        boundary = frozenset(q for p in cells for q in neighbors(p) if q not in cells)
        ring = perimeter(cells, box)
        if not ring:
            return
        area = Region.parse(ring)
        choice = Choice(cells, boundary, area)
        if indoor:
            for room in targets:
                if area.width >= room.min_side and room.minimum <= area.area <= room.maximum:
                    by_room[room].append(choice)
                    occupied.update(cells)
            if outside and boundary <= inside:
                courts.append(choice)
        if outside:
            apron.append(choice)

    # Each rectangle may cross intervening cuts. A shared cut is never an internal wall.
    runs = []
    narrowest = min(r.min_side for r in by_room)
    for i, start in enumerate(cuts):
        for j in range(i+1, len(cuts)):
            width = cuts[j]-start
            charge(count * len(by_room))
            if width >= narrowest:
                runs.append((i,j,width))
            for depth in range(1, count+1):
                target = [r for r in by_room if min(width, depth*pitch) >= r.min_side
                          and r.minimum <= width*depth*pitch <= r.maximum]
                if not target:
                    continue
                for row in range(count-depth+1):
                    add(frozenset(product(range(i,j),range(row,row+depth))), target)
    if problem.outdoor:
        # The outside function is declared before search. It competes for real area.
        # Use room-derived widths and spans between opposing candidate walls.
        edges = {i for i,y in occupied} | {i+1 for i,y in occupied}
        for i,j,w in runs:
            if w not in widths and not (i in edges and j in edges):
                continue
            for row in range(first,end):
                add(frozenset((x,row) for x in range(i,j)), (), outside=True)

    # Two overlapping runs can form a stepped space with a movable shared boundary.
    # No decomposition seam participates in door or column placement.
    if count >= 2 and runs:
        smallest = min(w for _,_,w in runs)
        flexible = [r for r in by_room if r.maximum >= 2*smallest*pitch and r.min_side <= pitch]
        if flexible:
            charge(len(runs)**2 * len(flexible))
            for (i,j,w),(a,b,v) in product(runs, repeat=2):
                if (i,j) == (a,b) or max(i,a) >= min(j,b):
                    continue
                target = [r for r in flexible if r.minimum <= (v+w)*pitch <= r.maximum]
                if target:
                    for row in range(count-1):
                        cells = {(x,row) for x in range(i,j)} | {(x,row+1) for x in range(a,b)}
                        add(frozenset(cells), target)

    result = {k: by_room[r] for k,r in problem.rooms.items()}
    for i, spec in enumerate(problem.outdoor):
        for j in range(spec["count"]):
            result[i,j] = courts if spec["kind"] == "courtyard" else apron
    return result
