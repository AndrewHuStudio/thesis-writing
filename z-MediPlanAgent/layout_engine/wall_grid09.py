"""Retry post support on shared wall lines without moving a door or relaxing a span."""

from collections import Counter
from .post_grid import posts
from .building_review import audit
from .packing import Conflict


def axis(boxes, dim, pitch, factor):
    weight = Counter()
    for a in boxes.values():
        for station in a[dim::2]:
            weight[round(10 * station)] += a[3 - dim] - a[1 - dim]
    left, right = min(weight), max(weight)
    # Dynamic programming over a single structural axis. Full building extents retained.
    scale = max(weight.values())
    best = {left: (0, [left])}
    ideal = round(pitch * factor * 10)
    for x in range(left + 42, right + 1):
        choices = []
        for delta in range(42, round(10 * pitch) + 5):
            if x - delta in best:
                cost, path = best[x - delta]
                choices.append((cost + (delta - ideal) ** 2 + 120 - 240 * weight[x] / scale, path + [x]))
        if choices:
            best[x] = min(choices)
    if right in best:
        return [x / 10 for x in best[right][1]]


def align(p, g, sizes, row, pitch, seed):
    plan = row["plan"]
    if any(k in row["errors"] for k in ("gross", "setback", "enclosure")):
        return row
    for factor in (0.81, 0.735, 0.88):
        grid = [axis(plan["boxes"], j, pitch, factor) for j in (0, 1)]
        if not all(grid):
            continue
        rec = dict(wall_axis=factor, seed=seed, workers=1, budget=1)
        row["grids"].append(rec)
        try:
            trial = plan | posts(plan, pitch, seed, None, rec, reference=grid)
        except Conflict as e:
            rec["errors"] = [str(e)]
            continue
        check = audit(p, g, sizes, trial)
        rec["errors"] = check["errors"]
        if not check["errors"]:
            return row | dict(plan=trial, check=check, errors=[])
        if "gross" in check["errors"]:
            break
    return row
