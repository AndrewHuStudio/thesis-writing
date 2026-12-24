"""Repair a bounded cluster of unassigned pockets by changing independent local wall lines."""

from itertools import combinations, product, pairwise
from math import ceil
from time import perf_counter

from ortools.sat.python import cp_model as cp
from shapely import Polygon, box, union_all, Point, prepare

from .orthogonal import contact
from .traffic import OPENINGS


def schedule(base):
    return {
        d["id"]: [
            d["point"][1 - d["axis"]],
            d["axis"] + (0 if base["boxes"][d["a"]][d["axis"]] == d["point"][d["axis"]] else 2),
        ]
        for d in base["doors"]
        if d["kind"] == "interface"
    }


def choices(r, knots, domain, spec, radius):
    """Use local existing wall coordinates, moving at most two sides in one repair."""
    for n in range(3):
        for axes in combinations(range(4), n):
            ranges = [[v for v in knots[j % 2] if 0 < abs(v - r[j]) <= radius] for j in axes]
            for values in product(*ranges):
                q = list(r)
                for j, v in zip(axes, values):
                    q[j] = v
                w, h = [q[i + 2] - q[i] - 2 for i in (0, 1)]
                if min(w, h) < ceil(10 * spec["short"] - 1e-7):
                    continue
                if max(w, h) > min(w, h) * spec.get("aspect", 2.35) + 1e-7:
                    continue
                if not spec["area"] * 100 - 1e-7 <= w * h <= spec["cap"] * 100 + 1e-7:
                    continue
                if domain.covers(box(*q)):
                    yield q


def retile(g, sizes, row, pitch, seed, budget):
    """Keep every exterior door, wall outside the pockets and original required contacts."""
    t = perf_counter()
    before = row["plan"]
    gaps = row["gaps"]
    affected = sorted({k for gap in gaps for k in gap["spaces"]})
    if not affected or len(affected) > 32:
        return dict(status="scope limit", affected=affected)
    original = {k: [round(x * 10) for x in r] for k, r in before["boxes"].items()}

    def dm(points):
        return [(round(a * 10), round(b * 10)) for a, b in points]

    holes = [Polygon(dm(gap["outline"]), [dm(h) for h in gap["holes"]]) for gap in gaps]
    domain = union_all([box(*original[k]) for k in affected] + holes)
    prepare(domain)
    knots = [
        sorted(
            {v for k in affected for v in original[k][j::2]}
            | {t[j] for poly in holes for t in poly.exterior.coords}
        )
        for j in (0, 1)
    ]
    knots = [[int(v) for v in axis] for axis in knots]
    # An exact cover of occupied cells plus failed gaps. No extension of the shell.
    cover = {
        (x, y): []
        for x, u in pairwise(knots[0])
        for y, v in pairwise(knots[1])
        if domain.covers(Point((x + u) / 2, (y + v) / 2))
    }
    model = cp.CpModel()
    cells = dict(original)
    costs = []
    counts = {}
    for k in affected:
        prev = original[k]
        pool = list(choices(prev, knots, domain, sizes[k], round(10 * pitch)))
        counts[k] = len(pool)
        cells[k] = [model.new_int_var(min(a), max(a), k) for a in (knots * 2)]
        flags = []
        for cell in pool:
            flag = model.new_bool_var(k)
            flags.append(flag)
            move = sum(abs(v - z) for v, z in zip(prev, cell))
            costs.append(move * flag)
            for x, v in zip(cells[k], cell):
                model.add(x == v).only_enforce_if(flag)
            for (x, y), bits in cover.items():
                if cell[0] <= x < cell[2] and cell[1] <= y < cell[3]:
                    bits.append(flag)
        model.add_exactly_one(flags)
    for flags in cover.values():
        model.add_exactly_one(flags)
    gates = schedule(before)
    for e in g["relations"]:
        a, b = e["a"], e["b"]
        if e["type"] not in OPENINGS or e["level"] != "must" or (a not in affected and b not in affected):
            continue
        if e["type"] == "interface":
            u, i = gates[e["id"]]
            model.add(cells[a][i] == original[a][i])
            j = 1 - i % 2
            margin = ceil(e.get("width", 1.1) * 5) + (11 if b == "@main" else 6)
            model.add(cells[a][j] + margin <= round(10 * u))
            model.add(cells[a][j + 2] - margin >= round(10 * u))
            continue
        contact(model, e, cells, {}, [max(z) for z in knots], {}, [], 1)
    model.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.max_deterministic_time = budget
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    status = solver.solve(model)
    if status == cp.MODEL_INVALID:
        raise ValueError(model.validate())
    rec = dict(
        status=solver.status_name(status),
        counts=counts,
        seed=seed,
        budget=budget,
        affected=affected,
        cells=len(cover),
        seconds=round(perf_counter() - t, 4),
    )
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return rec
    boxes = before["boxes"] | {k: [solver.value(v) / 10 for v in cells[k]] for k in affected}
    changed = sorted(k for k in boxes if boxes[k] != before["boxes"][k])
    assert set(changed) <= set(affected)
    rec.update(changed=changed, position=dict(boxes=boxes, gates=gates))
    return rec
