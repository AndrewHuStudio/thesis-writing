"""Resolve a measured clear-span conflict without releasing the rest of the plan."""

from itertools import combinations, product
from math import ceil
from time import perf_counter

from ortools.sat.python import cp_model as cp
from shapely import box
from .layer_patch import schedule
from .orthogonal import dimensions, separate as disjoint
from .parcel import Parcel
from .site import domain
from .traffic import OPENINGS
from .openings import common


def shift(p, g, sizes, plan, pitch, seed, budget):
    start = perf_counter()
    original = plan["boxes"]
    shapes = {k: box(*r) for k, r in original.items()}
    wide = {k for k, (x, y, u, v) in original.items() if min(u - x, v - y) > pitch + 0.6 + 1e-6}
    if not wide:
        return dict(status="no measured span")
    active = set(wide)
    for _ in range(2):
        active.update({k for k, q in shapes.items() if any(q.touches(shapes[v]) for v in active)})
    old = {k: [round(z * 10) for z in r] for k, r in original.items()}
    model = cp.CpModel()
    r = dict(old)
    parcel = Parcel(domain(p), 0.24)
    costs = []
    radius = round(pitch * 5)
    for k in sorted(active):
        cell = r[k] = []
        for x in old[k]:
            a = model.new_int_var(x - radius, x + radius, k)
            cell.append(a)
            d = model.new_int_var(0, radius, "distance")
            model.add_abs_equality(d, a - x)
            costs.append(d)
        parcel.contain(model, cell)
        spec = sizes[k]
        lengths = [cell[i + 2] - cell[i] for i in (0, 1)]
        dimensions(model, k, spec | dict(area=min(spec["area"] + 0.25, spec["cap"])), *lengths)
        axis = min((0, 1), key=lambda i: old[k][i + 2] - old[k][i])
        model.add(lengths[axis] <= round(10 * (pitch + (0.4 if k in wide else 0.6))))
    for a, b in combinations(old, 2):
        if a not in active and b not in active:
            continue
        touching = shapes[a].touches(shapes[b])
        separate = []
        if shapes[a].distance(shapes[b]) > 2 * radius * 0.15:
            continue
        for x, y in ((a, b), (b, a)):
            for j in range(2):
                gap = old[y][j] - old[x][j + 2]
                if gap == 0 and touching:
                    model.add(r[y][j] == r[x][j + 2])
                if gap >= 0:
                    separate.append(r[y][j] >= r[x][j + 2])
        if not touching:
            disjoint(model, separate)
    gates = schedule(plan)
    for e in g["relations"]:
        if e["level"] != "must" or e["type"] not in OPENINGS:
            continue
        a, b = e["a"], e["b"]
        if a not in active and b not in active:
            continue
        if e["type"] == "interface":
            u, j = gates[e["id"]]
            model.add(r[a][j] == old[a][j])
            t = 1 - j % 2
            d = ceil(5 * e.get("width", 1.1)) + (11 if b == "@main" else 6)
            model.add(r[a][t] <= round(10 * u) - d)
            model.add(r[a][t + 2] >= round(10 * u) + d)
            continue
        axis = common(original[a], original[b])[0]
        d = 2 * ceil(5 * e.get("width", 1.8 if e["type"] == "open" else 1.1) + 2.4)
        for i, j in product((a, b), repeat=2):
            model.add(r[i][3 - axis] - r[j][1 - axis] >= d)
    model.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.random_seed = seed
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = budget
    st = solver.solve(model)
    if st == cp.MODEL_INVALID:
        raise ValueError(model.validate())
    report = dict(
        status=solver.status_name(st),
        conflicts=sorted(wide),
        active=sorted(active),
        seed=seed,
        budget=budget,
        seconds=round(perf_counter() - start, 4),
    )
    if st in (cp.FEASIBLE, cp.OPTIMAL):
        cells = original | {k: [solver.value(v) / 10 for v in r[k]] for k in sorted(active)}
        report.update(
            changed=sorted(k for k in original if original[k] != cells[k]),
            position=dict(boxes=cells, gates=gates),
        )
    return report
