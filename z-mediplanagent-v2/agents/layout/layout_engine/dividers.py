"""Move a common partition continuously within an area interval, then quantize to a millimetre."""

from itertools import combinations
from math import ceil, floor

from services.geometry.fabric import metres, DOOR_WIDTH
from services.geometry.geometry import common, corners
from services.geometry.regions import Region


def rectangle(region):
    if len(region.polygon) != 4:
        return None
    xs, ys = zip(*region.polygon)
    return min(xs), min(ys), max(xs), max(ys)


def refine(problem, original, frame, goals):
    """Rebalance adjacent rectangles without changing their union or moving the frame."""
    rooms = original.copy()
    changes = []
    protected = set(frame["open_spaces"])
    axes = [list(map(lambda v: round(v * 1000), frame[key])) for key in ("x", "y")]
    candidates = [k for k, r in rooms.items() if k not in protected and rectangle(r)]
    for a, b in combinations(candidates, 2):
        first, second = rectangle(rooms[a]), rectangle(rooms[b])
        wall = common(first, second)
        if not wall:
            continue
        k, line, start, end = wall
        if any((box[k], box[k + 2]) != (start, end) for box in (first, second)):
            continue
        axis = 1 - k
        if first[axis] > second[axis]:
            a, b = b, a
            first, second = second, first
        if line in axes[axis] and any(start < x < end for x in axes[k]):
            continue
        depth = end - start
        lower, upper = first[axis], second[axis + 2]
        ra, rb = problem.rooms[a], problem.rooms[b]
        lo = max(lower + ra.min_side, lower + ceil(ra.minimum / depth), upper - floor(rb.maximum / depth))
        hi = min(upper - rb.min_side, upper - ceil(rb.minimum / depth), lower + floor(ra.maximum / depth))
        if hi <= lo:
            continue

        def target(key):
            short, long = goals[key]
            return short if abs(depth - long) < abs(depth - short) else long

        desired = (lower + target(a) + upper - target(b)) / 2
        cut = min(hi, max(lo, round(desired)))
        if cut == line:
            continue
        left, right = list(first), list(second)
        left[axis + 2] = right[axis] = cut
        adjusted = {
            name: Region.parse([metres(p) for p in corners(box)]) for name, box in ((a, left), (b, right))
        }
        # A compressed side must not strand a former door or remove a contact.
        keep = True
        for key in adjusted:
            for other, r in rooms.items():
                if other in adjusted:
                    continue
                before = max((j - i for _, _, i, j in rooms[key].interfaces(r)), default=0)
                if not before:
                    continue
                after = max((j - i for _, _, i, j in adjusted[key].interfaces(r)), default=0)
                if after < min(before, DOOR_WIDTH + problem.column_size + 2):
                    keep = False
                    break
        if keep:
            changes.append(dict(a=a, b=b, axis=axis, from_mm=line, to_mm=cut))
            rooms.update(adjusted)
    return rooms, changes
