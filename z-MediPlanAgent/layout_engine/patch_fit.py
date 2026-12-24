"""Re-solve a conflict inside the measured envelope of affected units only."""

from ortools.sat.python import cp_model as cp
from .traffic import OPENINGS
from .orthogonal import contact, dimensions, cover, separate
from .parcel import Parcel
from .site import domain


def patch(p, g, sizes, base, regions, budget=5):
    m = cp.CpModel()
    extent = [round(x * 10) for x in domain(p).bounds[2:]]
    fixed = {k: [round(v * 10) for v in r] for k, r in base["boxes"].items()}
    movable = set().union(*(keys for keys, bounds in regions))
    boxes = {k: r for k, r in fixed.items() if k not in movable}
    parcel = Parcel(domain(p), 0.24)
    cells = [[], []]

    def reserve(k, rect):
        for j in (0, 1):
            width = m.new_int_var(1, extent[j], "")
            cells[j].append(m.new_interval_var(rect[j], width, rect[j + 2], k))

    for k, r in boxes.items():
        reserve(k, r)
    for keys, bounds in regions:
        low = [round(v * 10) for v in bounds[:2]]
        high = [round(v * 10) for v in bounds[2:]]
        span = [high[i] - low[i] for i in (0, 1)]
        relative = {}
        for k in sorted(keys):
            r = boxes[k] = [m.new_int_var(low[i % 2], high[i % 2], k) for i in range(4)]
            reserve(k, r)
            parcel.contain(m, r)
            dimensions(m, k, sizes[k], r[2] - r[0], r[3] - r[1])
            relative[k] = [v - low[i % 2] for i, v in enumerate(r)]
        cover(m, relative, span, span)
    m.add_no_overlap_2d(*cells)
    for e in g["relations"]:
        if e["level"] != "must" or not {e["a"], e["b"]} & movable:
            continue
        if e["type"] == "interface":
            raise ValueError("Do not move protected gate " + e["id"])
        if e["type"] in OPENINGS | {"wall"}:
            contact(m, e, boxes, {}, extent, {}, [], 1)
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = budget
    status = solver.solve(m)
    row = dict(
        status=solver.status_name(status), regions=[(sorted(keys), limits) for keys, limits in regions]
    )
    if status == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    if status in (cp.OPTIMAL, cp.FEASIBLE):
        row.update(
            boxes={k: [solver.value(v) / 10 for v in r] for k, r in boxes.items()}, gates=base["gates"]
        )
    return row
