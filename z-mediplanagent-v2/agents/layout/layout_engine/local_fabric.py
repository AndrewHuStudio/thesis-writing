"""Branch-local corner, aperture and approach witnesses for unsubdivided walls.

Only necessary checks are reused. Every complete candidate still goes through fit_regions
and independent replay. A backtrack reuses the parent's unmodified witnesses.
"""
from dataclasses import dataclass
from itertools import combinations

from services.geometry.fabric import (DOOR_WIDTH, WINDOW_WIDTH, fit_regions, footprint,
                                   outside_door, region_obstacles, slots)
from services.geometry.geometry import at, intersects
from services.geometry.inputs import DOORS


@dataclass(frozen=True)
class Supports:
    points: frozenset
    doors: dict
    entries: dict


def obstructed(slot, obstacles, source=None):
    a, b = (at(slot, value) for value in slot[2:])
    middle = at(slot, (slot[2]+slot[3])//2)
    return any(intersects(a, b, box) or source is not None and intersects(source, middle, box)
               for box in obstacles)


def extend(problem, rooms, previous, rid):
    """Reuse an opening only if no added pier or room invalidates it."""
    if not rooms or rid not in rooms:
        return previous, None
    size = problem.column_size
    if previous is None and len(rooms) > 1:
        # Fixed choices at local restart or spans with moving intermediate posts.
        return None, fit_regions(problem, rooms)[1]
    area = rooms[rid]
    if problem.max_span:
        xs, ys = zip(*area.polygon)
        if (min(max(xs)-min(xs), max(ys)-min(ys)) > problem.max_span
                or any(end-start > problem.max_span for (_,_,start,end),_ in area.sides)):
            return None, fit_regions(problem, rooms)[1]
    prev = previous or Supports(frozenset(), {}, {})
    added = frozenset(area.polygon) - prev.points
    if any(abs(x-a) < size and abs(y-b) < size for x,y in added for a,b in prev.points):
        return None, "column_grid"
    if any(abs(x-a) < size and abs(y-b) < size for (x,y),(a,b) in combinations(added, 2)):
        return None, "column_grid"
    new_posts = [footprint(p,size) for p in added]
    if not all(problem.covers_box(post) for post in new_posts):
        return None, "column_grid"
    points = prev.points | added
    columns = [footprint(p,size) for p in points]
    doors, entries = {}, {}
    for link in problem.links:
        a,b,kind = link["a"],link["b"],link["kind"]
        if kind == "indirect" or a not in rooms or b not in rooms:
            continue
        pair = frozenset((a,b))
        if kind == "wall":
            if rid in pair and not any(rooms[a].interfaces(rooms[b])):
                return None, "interfaces"
            continue
        if pair in doors:
            return None, fit_regions(problem, rooms)[1]
        slot = prev.doors.get(pair)
        if not slot or obstructed(slot, new_posts):
            width = DOOR_WIDTH if kind in DOORS else WINDOW_WIDTH
            slot = next((s for w in rooms[a].interfaces(rooms[b]) for s in slots(w, (), columns, width)), None)
            if slot is None:
                return None, "openings"
        doors[pair] = slot

    for entry in problem.entries:
        key, source = entry["room"], entry["source"]
        if key not in rooms:
            continue
        if key in entries:
            return None, fit_regions(problem, rooms)[1]
        slot = prev.entries.get(key)
        if not slot or obstructed(slot, [*new_posts,*area.pieces],source):
            occupied = [wall for k,other in rooms.items() if k != key
                        for wall in rooms[key].interfaces(other)]
            slot = next(outside_door(source, rooms[key].sides,
                        lambda w, m: region_obstacles(rooms, key, w, m),
                        columns, problem.redline, occupied), None)
            if slot is None:
                return None, "entrances"
        entries[key] = slot
    return Supports(points, doors, entries), None
