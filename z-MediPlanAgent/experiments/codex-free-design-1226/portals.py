"""Fit all mandatory cuts together, preserving the submitted boxes and approach faces."""
from itertools import combinations
from math import ceil, floor, dist
from ortools.sat.python import cp_model as cp

from layout_engine.openings import common, point
from layout_engine.orthogonal import FACES
from layout_engine.packing import Conflict
from layout_engine.traffic import OPENINGS


def spans(e, boxes):
    a = boxes[e["a"]]
    if e["type"] != "interface":
        wall = common(a, boxes[e["b"]])
        if not wall:
            raise Conflict("no common wall", e["id"])
        axis, fixed, lo, hi = wall
        return axis if a[axis] == fixed else axis+2, [(lo, hi)]

    side = FACES.index(e["face"])
    j = 1-side%2
    intervals = [(a[j], a[j+2])]
    for b in boxes.values():
        if (b[side] < a[side] if side < 2 else b[side] > a[side]):
            # Subtract all obstructions in the outward projection before insetting the jambs.
            intervals = [(x, y) for lo, hi in intervals
                         for x, y in ((lo, min(hi, b[j])), (max(lo, b[j+2]), hi)) if x < y]
    return side, intervals


def resolve(g, pos):
    model = cp.CpModel()
    boxes = pos["boxes"]
    points, widths, sides, centres, costs = {}, {}, {}, {}, []
    for e in g["relations"]:
        if e["level"] != "must" or e["type"] not in OPENINGS:
            continue
        key = e["id"]
        width = widths[key] = e.get("width", 1.8 if e["type"] == "open" else 1.1)
        side, intervals = spans(e, boxes)
        sides[key] = side
        fixed = boxes[e["a"]][side]
        margin = width/2 + .30
        penalties = {u: abs(2*u-round(10*(lo+hi))) for lo, hi in intervals
                     for u in range(ceil(10*(lo+margin)-1e-7), floor(10*(hi-margin)+1e-7)+1)}
        if not penalties:
            raise Conflict("insufficient exposed width", key)
        points[key] = {u: point(side%2, fixed, u/10) for u in penalties}
        var = centres[key] = model.new_int_var_from_domain(cp.Domain.from_values(list(penalties)), key)
        cost = model.new_int_var(0, max(penalties.values()), "off-centre")
        model.add_allowed_assignments([var, cost], list(penalties.items()))
        costs.append(cost)

    for a, b in combinations(points, 2):
        minimum = (widths[a]+widths[b])/2 + .10
        forbidden = [(u, v) for u, x in points[a].items() for v, y in points[b].items()
                     if dist(x, y) < minimum-1e-8]
        if len(forbidden) == len(points[a])*len(points[b]):
            best = max(dist(x, y) for x in points[a].values() for y in points[b].values())
            raise Conflict("no joint opening clearance", a, b, f"{best:.5f} < {minimum:.5f} m")
        if forbidden:
            model.add_forbidden_assignments([centres[a], centres[b]], forbidden)
    model.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = .1
    status = solver.solve(model)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        raise Conflict("opening fit", solver.status_name(status))
    fitted = {k: dict(face=FACES[sides[k]], centre_dm=solver.value(v)) for k, v in centres.items()}
    gates = {e["id"]: [fitted[e["id"]]["centre_dm"]/10, sides[e["id"]]] for e in g["relations"]
             if e["type"] == "interface" and e["level"] == "must"}
    return pos | dict(gates=gates, landing_intervals=fitted)
