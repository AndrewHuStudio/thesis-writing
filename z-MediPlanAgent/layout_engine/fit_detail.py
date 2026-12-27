"""Door schedules and a wall-aligned support study on a reference structural grid."""

from itertools import product
from math import dist
from ortools.sat.python import cp_model as cp
from shapely import box, union_all, Point
from .traffic import OPENINGS
from .openings import axis, common, point, resolve_exterior
from .packing import Conflict


def cuts(g, r):
    cells = r["boxes"]
    doors = []
    pending = []
    for e in g["relations"]:
        kind = e["type"]
        if kind not in OPENINGS or e["level"] != "must":
            continue
        a, b = e["a"], e["b"]
        width = e.get("width", 1.8 if kind == "open" else 1.1)
        base = dict(a=a, b=b, width=width, roles=e["roles"], kind=kind, id=e["id"])
        if kind == "interface":
            u, i = r["gates"][e["id"]]
            doors.append(base | dict(axis=i % 2, anchor=b[1:], point=point(i % 2, cells[a][i], u)))
            continue
        w = common(cells[a], cells[b])
        if not w:
            raise Conflict("contact", e["id"], a, b)
        dim, c, lo, hi = w
        margin = width / 2 + 0.24
        candidates = [
            point(dim, c, k / 10)
            for k in range(round(lo * 10), round(hi * 10) + 1)
            if lo + margin <= k / 10 <= hi - margin
        ]
        # Keep an actual CP centre when it survives this wall, door width
        # and clearance check. A refit may have changed the usable interval.
        landing = r.get("landing_intervals", {}).get(e["id"])
        side = dim if cells[a][dim] == c else dim + 2
        target = (lo + hi) / 2
        if landing and landing["face"] == "WSEN"[side]:
            target = landing["centre_dm"] / 10
        candidates.sort(key=lambda x: abs(x[1 - dim] - target))
        pending.append((base | dict(axis=dim), candidates))
    pending.sort(key=lambda v: len(v[1]))
    for j, (row, points) in enumerate(pending):

        def free(q, d):
            return dist(q, d["point"]) >= (row["width"] + d["width"]) / 2 + 0.10 - 1e-7

        choices = []
        for q in points:
            if not all(free(q, d) for d in doors):
                continue
            # Leave space for a second cut on this wall.
            if all(
                any(dist(q, v) >= (row["width"] + other["width"]) / 2 + 0.10 - 1e-7 for v in pts)
                for other, pts in pending[j + 1 :]
                if {other["a"], other["b"]} == {row["a"], row["b"]}
            ):
                choices.append(q)
        if not choices:
            raise Conflict("opening", row["id"], row["a"], row["b"])
        doors.append(row | dict(point=choices[0]))
    return doors


def support_options(origin, walls, doors, shift):
    def clear(pt):
        for d in doors:
            i = d["axis"]
            if (
                abs(pt[i] - d["point"][i]) < 0.65
                and abs(pt[1 - i] - d["point"][1 - i]) < d["width"] / 2 + 0.26
            ):
                return False
        return True

    options = set()
    for i, c, lo, hi in walls:
        if abs(c - origin[i]) > shift:
            continue
        u = origin[1 - i]
        if u + shift < lo or u - shift > hi:
            continue
        for a in {lo, hi, *(round(u + n * 0.5, 3) for n in range(-8, 9))}:
            q = tuple(point(i, c, a))
            if lo <= a <= hi and dist(q, origin) <= shift and clear(q):
                options.add(q)
    return sorted(options, key=lambda q: (dist(q, origin), q))


def structure(plan, pitch=6):
    shift = pitch / 2
    boxes = plan["boxes"]
    footprint = union_all([box(*r) for r in boxes.values()])
    grid = [axis([v for r in boxes.values() for v in r[i::2]], pitch) for i in (0, 1)]
    walls = {(i, c, *r[1 - i :: 2]) for r in boxes.values() for i in (0, 1) for c in r[i::2]}
    m = cp.CpModel()
    choices = {}
    cost = []
    links = []
    for (i, x), (j, y) in product(*map(enumerate, grid)):
        if not footprint.covers(Point(x, y)):
            continue
        opts = support_options((x, y), walls, plan["doors"], shift)
        if not opts:
            raise Conflict("no wall post", x, y)
        q = m.new_int_var(0, len(opts) - 1, "support")
        d = m.new_int_var(0, round(shift * 100), "shift")
        m.add_element(q, [round(100 * dist(v, (x, y))) for v in opts], d)
        cost.append(d)
        for coord, (a, b) in enumerate(((i - 1, j), (i, j - 1))):
            if (a, b) not in choices:
                continue
            p, prior, idx = choices[a, b]
            pairs = [
                (u, v)
                for u, A in enumerate(prior)
                for v, B in enumerate(opts)
                if 4.2 - 1e-6 <= B[coord] - A[coord] and dist(A, B) <= pitch + 0.600001
            ]
            if not pairs:
                raise Conflict("no bay", a, b, i, j)
            m.add_allowed_assignments([p, q], pairs)
            links.append([idx, len(choices)])
        choices[i, j] = (q, opts, len(choices))
    m.minimize(sum(cost))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = 1
    status = solver.solve(m)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        raise Conflict("support study", solver.status_name(status))
    cols = [list(opts[solver.value(q)]) for q, opts, _ in choices.values()]
    return dict(columns=cols, grid=grid, bays=links, reference_pitch=pitch, shift_limit=shift)


def detail(p, g, r, pitch=6):
    plan = dict(
        version="orthogonal/1", boxes=r["boxes"], parts={k: [k] for k in r["boxes"]}, doors=cuts(g, r)
    )
    plan.update(structure(plan, pitch))
    entries = [d | dict(kind="entry") for d in plan["doors"] if d["kind"] == "interface"]
    resolve_exterior(p, plan | dict(doors=entries))
    paths = {d["id"]: d["path"] for d in entries}
    for d in plan["doors"]:
        if d["id"] in paths:
            d["path"] = paths[d["id"]]
    return plan
