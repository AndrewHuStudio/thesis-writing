"""Reference grid candidates anchored on the primary public space's walls."""

from itertools import product
from math import ceil, floor


def anchored(plan, pitch):
    main = next(d["a"] for d in plan["doors"] if d["kind"] == "interface" and d["b"] == "@main")
    hall = plan["boxes"][main]
    limits = []
    for i in range(2):
        lo = min(r[i] for r in plan["boxes"].values())
        hi = max(r[i + 2] for r in plan["boxes"].values())
        bounds = [lo, hall[i], hall[i + 2], hi]
        if bounds[1] - lo < 4.2:
            bounds.pop(1)
        if hi - bounds[-2] < 4.2:
            bounds.pop(-2)

        def divide(a, b):
            width = b - a
            least = ceil((width - 1e-6) / (pitch + 0.6))
            most = floor((width + 1e-6) / 4.2)
            for n in range(least, min(least + 3, most + 1)):
                yield [round(a + j * width / n, 4) for j in range(n)]

        axes = []
        for pieces in product(*(divide(a, b) for a, b in zip(bounds, bounds[1:]))):
            axes.append(sum(pieces, []) + [hi])
        limits.append(
            sorted(axes, key=lambda grid: sum(abs(b - a - 0.88 * pitch) for a, b in zip(grid, grid[1:])))
        )
    return sorted(product(*limits), key=lambda pair: sum(limits[i].index(v) for i, v in enumerate(pair)))


def review_with_grid(p, g, sizes, position, pitch, seed):
    from .floor_check import assemble
    from .building_review import audit
    from .packing import Conflict
    from .post_grid import posts

    row = assemble(p, g, sizes, position, pitch, seed)
    if not row["errors"] or row["errors"][0] != "post/geometry review":
        return row
    for i, grid in enumerate(anchored(row["plan"], pitch)[:6]):
        rec = dict(anchored=i, seed=seed, workers=1, budget=1)
        row["grids"].append(rec)
        try:
            plan = row["plan"] | posts(row["plan"], pitch, seed, None, rec, reference=grid)
        except Conflict as exc:
            rec["errors"] = [str(exc)]
            continue
        check = audit(p, g, sizes, plan)
        rec["errors"] = check["errors"]
        if not check["errors"]:
            return row | dict(plan=plan, errors=[], check=check)
    if "commission09" in p and row.get("plan"):
        from .wall_grid09 import align
        return align(p, g, sizes, row, pitch, seed)
    return row
