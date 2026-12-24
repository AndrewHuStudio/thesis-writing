"""Local CP-SAT on room boundaries in dm. No unit envelope survives as an obstacle."""

from itertools import combinations
from math import ceil, floor

from ortools.sat.python import cp_model as cp
from shapely import Point, Polygon, box, union_all

from .boundaries import enclosure
from .openings import common
from .packing import Conflict
from .portals import actual
from .site import domain
from .parcel import Parcel


def outcome(status):
    return {
        "UNKNOWN": "budget exhausted; feasibility unknown",
        "INFEASIBLE": "infeasible within current locks and bounds",
        "MODEL_INVALID": "invalid constraint model",
    }.get(status, status)


def neighborhood(plan, diagnosis, focus, rings):
    keys = set(focus)
    if not keys:
        keys.update(k for v in diagnosis["voids"] for k in v["spaces"])
        if not keys:
            keys.update(k for step in diagnosis["short_steps"] for k in step["pair"])
    for _ in range(rings):
        keys |= {q for a, b, _ in diagnosis["shared"] if a in keys or b in keys for q in (a, b)}
    if not keys or keys - plan["boxes"].keys():
        raise Conflict("no editable region or unknown IDs", *sorted(keys - plan["boxes"].keys()))
    return keys


def reshape(p, o, plan, active, mates, radius, seed, trace, *, seconds=2, preserve_open=True, focus=()):
    """Equal coordinates bind adjoining edges. A relation controls overlap, not an access right."""
    m = cp.CpModel()
    original = plan["boxes"]
    bounds = domain(p).bounds
    site = Parcel(domain(p))
    old = {k: [round(x * 10) for x in r] for k, r in original.items()}
    refs = {actual(c["id"]): c["area"] for c in o["centres"]}
    diagnosis = enclosure(plan)
    outline = union_all([box(*r) for r in original.values()]).exterior
    gaps = [
        Polygon(v["outline"], v["holes"])
        for v in diagnosis["voids"]
        if not focus or set(v["spaces"]) <= set(focus)
    ]
    # Prefer moving a run of rooms to inflating its area along a deep open recess.
    translate = bool(gaps) and not diagnosis["wall_cavities_m2"] and max(g.area for g in gaps) > 1
    multi_bay = any(
        max(g.bounds[i + 2] - g.bounds[i] for i in range(2)) > plan.get("pitch", 7.5) for g in gaps
    )
    costs, cells = [], {}
    growth = []
    intervals = [[], []]
    limit = round(10 * radius)
    peak = m.new_int_var(0, limit, "peak")
    costs.append(3 * peak)
    for k, r in old.items():
        ends = []
        for d, v in enumerate(r):
            if k not in active:
                ends.append(v)
                continue
            lower = max(v - limit, ceil(bounds[d % 2] * 10) + 2)
            upper = min(v + limit, floor(bounds[2 + d % 2] * 10) - 2)
            x = m.new_int_var(lower, upper, f"{k}:{d}")
            m.add_hint(x, v)
            diff = m.new_int_var(0, limit, "")
            m.add_abs_equality(diff, x - v)
            m.add(diff <= peak)
            costs.append(2 * diff)
            line = min((round(a * 10) for a in plan["grid"][d % 2]), key=lambda a: abs(a - v))
            if abs(line - v) <= 5:
                delta = m.new_int_var(0, limit + 5, "")
                m.add_abs_equality(delta, x - line)
                costs.append(delta)
            ends.append(x)
        cells[k] = ends
        site.contain(m, ends)
        if k not in active:
            for i in range(2):
                intervals[i].append(m.new_fixed_size_interval_var(r[i], r[i + 2] - r[i], k))
            continue
        room = p["rooms"].get(k)
        wh = []
        for i in range(2):
            span = r[i + 2] - r[i]
            minimum = ceil(room["short"] * 10) + 2 if room else min(span, 32)
            width = m.new_int_var(max(minimum, span - 2 * limit), span + 2 * limit, "")
            intervals[i].append(m.new_interval_var(ends[i], width, ends[i + 2], k))
            if translate:
                stretch = m.new_int_var(0, 2 * limit, "")
                m.add_abs_equality(stretch, width - span)
                costs.append(24 * stretch)
            wh.append(width - 2)
        orig_net = (r[2] - r[0] - 2) * (r[3] - r[1] - 2)
        area = m.new_int_var(1, 10**7, "")
        m.add_multiplication_equality(area, wh)
        if translate:
            added = m.new_int_var(0, 10**7, "")
            m.add(added >= area - orig_net)
            growth.append(added)
        if room:
            target = max(room["area"], room.get("minimum", 0))
            m.add(area >= min(orig_net, ceil(100 * target) + 15))
            m.add(area <= floor(room["cap"] * 100 + 1e-6))
        else:
            target = max(refs.get(k, 0), p.get("minimum_lobby", 0) if k == "$hall" else 0)
            if k in refs:
                from .public_space import constrain

                margin = min(0.45, max(0, orig_net / 100 - target)) if o.get("programme") else 0
                constrain(m, p, o, k, [a + 2 for a in wh], area, costs, extra=margin)
            else:
                m.add(area >= ceil(100 * target))
                m.add(area <= orig_net + min(300, round(0.04 * orig_net)))
    if growth:
        # Limit net enlargement. A deep opening should also cause repositioning of adjoining runs.
        m.add(sum(growth) <= max(1500, round(55 * sum(g.area for g in gaps))))
    if plan.get("court"):
        c = [round(x * 10) for x in plan["court"]]
        for i in range(2):
            intervals[i].append(m.new_fixed_size_interval_var(c[i], c[i + 2] - c[i], "court"))
    m.add_no_overlap_2d(*intervals)
    if translate:
        for gate in plan["doors"]:
            if gate["kind"] == "entry" and gate["a"] in active:
                k = gate["a"]
                axis = gate["axis"]
                side = axis if original[k][axis] == gate["point"][axis] else axis + 2
                m.add(cells[k][side] == old[k][side])
    openings = {}
    required = {
        frozenset((actual(a), actual(b))) for a, b in [*o.get("links", []), *o.get("attach", {}).items()]
    }
    for door in plan["doors"]:
        pair = frozenset([door["a"], door["b"]])
        if door["kind"] == "entry":
            continue
        if not preserve_open and door["kind"] == "open":
            if pair in required:
                openings[pair] = 14
            continue
        need = ceil(10 * door["width"]) + (3 if door["kind"] == "open" else 5)
        openings[pair] = openings.get(pair, 0) + need

    assigned = {frozenset((k, v)) for k, v in plan["access"].items()}
    requested = {frozenset((actual(a), actual(b))) for a, b in mates}
    if any(len(pair) != 2 for pair in requested):
        raise Conflict("shared wall requires distinct IDs")
    unknown = set().union(*requested) - old.keys()
    if unknown:
        raise Conflict("unknown shared boundary", *unknown)
    for a, b in combinations(sorted(old), 2):
        pair = frozenset([a, b])
        if not active & pair and pair not in requested:
            continue
        r, s = old[a], old[b]
        u, v = cells[a], cells[b]
        contact = common(original[a], original[b])
        width = max(openings.get(pair, 0), 17 if pair in assigned | requested else 0)
        if contact:
            i = contact[0]
            j = 1 - i
            d = i if r[i] == s[i + 2] else i + 2
            m.add(u[d] == v[(d + 2) % 4])
            m.add(u[j + 2] >= v[j] + width)
            m.add(v[j + 2] >= u[j] + width)
            for edge in (j, j + 2):
                if translate and r[edge] == s[edge]:
                    corner = [0, 0]
                    corner[i], corner[j] = contact[1], r[edge] / 10
                    if multi_bay and outline.distance(Point(corner)) < 1e-5:
                        m.add(u[edge] == v[edge])
                        continue
                    aligned = m.new_bool_var("")
                    m.add(u[edge] == v[edge]).only_enforce_if(aligned)
                    costs.append(900 * (1 - aligned))
                    continue
                if abs(r[edge] - s[edge]) <= 6:
                    same = m.new_bool_var("")
                    m.add(u[edge] == v[edge]).only_enforce_if(same)
                    costs.append((80 if r[edge] == s[edge] else 44) * (1 - same))
            continue
        faces = []
        for i in range(2):
            j = 1 - i
            lo, hi = max(r[j], s[j]), min(r[j + 2], s[j + 2])
            for left, right, x, y in ((r, s, u, v), (s, r, v, u)):
                gap = right[i] - left[i + 2]
                if gap < 0 or gap > 2 * limit:
                    continue
                pt = [0, 0]
                pt[i], pt[j] = (right[i] + left[i + 2]) / 20, (lo + hi) / 20
                residual = hi - lo >= 6 and any(g.covers(Point(pt)) for g in gaps)
                if not residual and pair not in requested:
                    continue
                joined = m.new_bool_var("")
                m.add(x[i + 2] == y[i]).only_enforce_if(joined)
                overlap = max(width, min(hi - lo, 12), 1)
                m.add(u[j + 2] >= v[j] + overlap).only_enforce_if(joined)
                m.add(v[j + 2] >= u[j] + overlap).only_enforce_if(joined)
                faces.append(joined)
                if residual:
                    priority = 5 if translate else 1
                    costs.append(priority * (300 + min(hi - lo, 90) + gap * (hi - lo)) * (1 - joined))
                for edge in (j, j + 2):
                    if 0 < abs(r[edge] - s[edge]) < 6:
                        same = m.new_bool_var("")
                        m.add(u[edge] == v[edge]).only_enforce_if(same)
                        costs.append(50 * (1 - same))
        if pair in requested:
            m.add_bool_or(faces)
    m.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_time_in_seconds = seconds
    status = solver.solve(m)
    label = solver.status_name(status)
    trace.append(
        {
            "status": label,
            "seconds": round(solver.wall_time, 3),
            "editable": sorted(active),
            "radius": radius,
            "mates": mates,
            "seed": seed,
        }
    )
    if status not in (cp.FEASIBLE, cp.OPTIMAL):
        raise Conflict(outcome(label), *sorted(active))
    return {k: [solver.value(x) / 10 for x in r] for k, r in cells.items()}
