"""Search comparable reference grids. The post, door and bay tests are unchanged."""

from math import dist, ceil
from itertools import product
from ortools.sat.python import cp_model as cp
from shapely import Point, box, union_all
from .packing import Conflict
from .fit_detail import support_options
from .openings import axis


def _protect_strips(model, choices, boxes, widths):
    """Choose a continuous clear strip together with the supporting posts."""
    from .boundaries import INTERIOR

    result = {}
    for key, width in sorted(widths.items()):
        r = boxes[key]
        along = 0 if r[2]-r[0] >= r[3]-r[1] else 1
        j = 1-along
        lo, hi = r[j]+INTERIOR, r[j+2]-INTERIOR-width
        if lo > hi+1e-7:
            raise Conflict("insufficient clear strip", key)
        # Any feasible band can slide towards the lower edge until it hits
        # a wall or the upper face of a selected post. These are all possible
        # lower endpoints. Each post must admit the SAME band for this room.
        starts = {lo}
        blocked = []
        for q, opts, _ in choices.values():
            spans = []
            for index, pt in enumerate(opts):
                if (pt[along]+.18 <= r[along]+INTERIOR+1e-8 or
                        pt[along]-.18 >= r[along+2]-INTERIOR-1e-8):
                    continue
                a, b = pt[j]-.18, pt[j]+.18
                if b <= lo+1e-8 or a >= hi+width-1e-8:
                    continue
                if b <= hi+1e-8:
                    starts.add(b)
                spans.append((index, a, b))
            if spans:
                blocked.append((q, spans))
        endpoints = sorted(starts)
        selected = model.new_int_var(0, len(endpoints)-1, "passage/"+key)
        for q, spans in blocked:
            forbidden = [(i, t) for i,a,b in spans for t,start in enumerate(endpoints)
                         if start < b-1e-8 and start+width > a+1e-8]
            if forbidden:
                model.add_forbidden_assignments([q, selected], forbidden)
        result[key] = (selected, endpoints, j, width)
    return result


def posts(plan, pitch, seed, extra, record, *, reference=None, budget=1):
    shift = pitch / 2
    boxes = plan["boxes"]
    footprint = union_all([box(*r) for r in boxes.values()])

    def grid_axis(coords, pitch):
        if extra is None:
            return axis(coords, pitch)
        lo, hi = min(coords), max(coords)
        n = ceil((hi - lo) / pitch) + extra
        if (hi - lo) / n < 4.2:
            raise Conflict("reference bay too short")
        return [round(lo + (hi - lo) * i / n, 4) for i in range(n + 1)]

    grid = reference or [
        grid_axis([v for r in boxes.values() for v in r[i::2]], pitch) for i in (0, 1)
    ]
    walls = {
        (i, c, *r[1 - i :: 2]) for r in boxes.values() for i in (0, 1) for c in r[i::2]
    }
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
    strips = _protect_strips(m, choices, boxes, plan.get("_strip_widths", {}))
    m.minimize(sum(cost))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = budget
    solver.parameters.random_seed = seed
    status = solver.solve(m)
    record.update(
        status=solver.status_name(status),
        deterministic=solver.response_proto.deterministic_time,
    )
    if status == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        if strips and status==cp.INFEASIBLE:
            from .traffic_refit import post_exposure
            record["strip_risk"]=post_exposure(boxes,plan["_strip_widths"],choices)
        raise Conflict("support study", solver.status_name(status))
    if strips:
        record["protected_strips"] = {
            k:dict(axis=j, start=starts[solver.value(q)], width=w)
            for k,(q,starts,j,w) in strips.items()
        }
    cols = [list(opts[solver.value(q)]) for q, opts, _ in choices.values()]
    return dict(
        columns=cols, grid=grid, bays=links, reference_pitch=pitch, shift_limit=shift
    )
