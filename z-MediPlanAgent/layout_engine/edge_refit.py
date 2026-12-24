"""Local revision under measured contact intervals. Metres in, decimetres inside CP."""

from itertools import combinations
from math import ceil
from time import perf_counter
from ortools.sat.python import cp_model as cp
from shapely import box, Polygon
from layout_engine.orthogonal import dimensions, separate
from layout_engine.traffic import OPENINGS
from layout_engine.site import domain
from layout_engine.parcel import Parcel
from layout_engine.openings import common


def revise(p, g, s, base, gaps, budget, seed, radius=40, extra=(), pitch=9, *, constrain=None):
    t = perf_counter()
    groups = {
        k: k if v["group"] in ("back", "public") else v["group"]
        for k, v in g["nodes"].items()
    }
    affected = {groups[k] for gap in gaps for k in gap["spaces"]} | set(extra)
    m = cp.CpModel()
    fixed = {k: [round(x * 10) for x in v] for k, v in base["boxes"].items()}
    if any(k.startswith("#") for k in (*fixed, *groups.values())):
        raise ValueError("reserved refit identifier")
    limits = Parcel(domain(p), 0.24)
    bounds = {}
    lines = {}
    cost = []
    for group in sorted(affected):
        # Use one variable for each continuous local alignment. Fixed neighbours retain all coordinates.
        for j in (0, 1):
            order = sorted(
                {x for k, r in fixed.items() if groups[k] == group for x in r[j::2]}
            )
            last = None
            for x in order:
                z = m.new_int_var(x - radius, x + radius, "line")
                m.add_hint(z, x)
                lines[group, j, x] = z
                if last is not None:
                    m.add(z >= last)
                last = z
                d = m.new_int_var(0, radius, "move")
                m.add_abs_equality(d, z - x)
                cost.append(d)
    for k, r in fixed.items():
        if groups[k] not in affected:
            bounds[k] = r
            continue
        u = bounds[k] = [lines[groups[k], i % 2, x] for i, x in enumerate(r)]
        limits.contain(m, u)
        spec = s[k]
        dimensions(
            m,
            k,
            spec | dict(area=min(spec["cap"], spec["area"] + 0.4)),
            u[2] - u[0],
            u[3] - u[1],
        )
    constraints = []
    from collections import defaultdict

    collections = defaultdict(list)
    for k, v in fixed.items():
        collections[groups[k]].append(k)
    for group, keys in collections.items():

        def side(i):
            return (min if i < 2 else max)(fixed[k][i] for k in keys)

        fixed["#" + group] = [side(i) for i in range(4)]
        groups["#" + group] = group
        bounds["#" + group] = [
            lines.get((group, i % 2, side(i)), side(i)) for i in range(4)
        ]
    for a, b in combinations(["#" + v for v in collections], 2):
        if {groups[a], groups[b]}.isdisjoint(affected):
            continue
        choices = []
        distant = False
        for x, y in [(a, b), (b, a)]:
            for j in (0, 1):
                gap = fixed[y][j] - fixed[x][j + 2]
                if gap >= radius * (
                    int(groups[x] in affected) + int(groups[y] in affected)
                ):
                    distant = True
                if gap >= 0:
                    choices.append(bounds[x][j + 2] <= bounds[y][j])
        if distant:
            continue
        if len(choices) == 1:
            m.add(choices[0])
        else:
            separate(m, choices)
    for x, y in combinations(["#" + v for v in collections], 2):
        for j in (0, 1):
            i = 1 - j
            span = min(fixed[x][i + 2], fixed[y][i + 2]) - max(fixed[x][i], fixed[y][i])
            if span < 1:
                continue
            for a, b in [(x, y), (y, x)]:
                if fixed[a][j + 2] == fixed[b][j]:
                    m.add(bounds[a][j + 2] == bounds[b][j])
    moved_gates = {}
    for e in g["relations"]:
        if e["type"] not in OPENINGS or e["level"] != "must":
            continue
        a, b = e["a"], e["b"]
        if e["type"] == "interface":
            u, i = base["gates"][e["id"]]
            dim = 1 - i % 2
            margin = ceil(e.get("width", 1.1) * 5) + (11 if constrain and b == "@main" else 6)
            u0 = round(u * 10)
            z = m.new_int_var(u0 - radius, u0 + radius, "entry")
            m.add(bounds[a][dim] <= z - margin)
            m.add(bounds[a][dim + 2] >= z + margin)
            if groups[a] not in affected:
                m.add(z == u0)
            m.add_hint(z, u0)
            d = m.new_int_var(0, radius, "entry_move")
            m.add_abs_equality(d, z - u0)
            cost.append(d)
            for v in collections:
                if v == groups[a]:
                    continue
                cell = bounds["#" + v]
                outside = cell[i] >= bounds[a][i] if i < 2 else cell[i] <= bounds[a][i]
                separate(
                    m, [outside, cell[dim + 2] <= z - margin, cell[dim] >= z + margin]
                )
            for gate, (prev, face, room, orig) in moved_gates.items():
                if room == a and face == i:
                    m.add(z - prev >= 40 if u0 > orig else prev - z >= 40)
            moved_gates[e["id"]] = (z, i, a, u0)
            continue
        wall = common(fixed[a], fixed[b])
        if not wall:
            raise ValueError(e["id"])
        j, c, lo, hi = wall
        axis = j if fixed[a][j] == c else j + 2
        A, B = bounds[a], bounds[b]
        m.add(A[axis] == B[(axis + 2) % 4])
        length = 2 * ceil(5 * e.get("width", 1.8 if e["type"] == "open" else 1.1) + 2.4)
        for left in (A, B):
            for right in (A, B):
                m.add(left[3 - j] - right[1 - j] >= length)
        if groups[a] != groups[b] and not {groups[a], groups[b]}.isdisjoint(affected):
            constraints.append([a, b, axis, lo, hi, length])
    # Restrict this attempt to collapsing or opening the measured pocket, never exclude another global pose.
    threshold = round(pitch * 10)
    repairs = []
    for gap in gaps:
        region = Polygon(gap["outline"], gap["holes"])
        pairs = []
        for a, b in combinations(sorted({"#" + groups[k] for k in gap["spaces"]}), 2):
            for x, y in ((a, b), (b, a)):
                for j in (0, 1):
                    near, far = fixed[x][j + 2], fixed[y][j]
                    l = max(fixed[x][1 - j], fixed[y][1 - j])
                    h = min(fixed[x][3 - j], fixed[y][3 - j])
                    if near >= far or h <= l:
                        continue
                    stripe = box(
                        *(
                            [near / 10, l / 10, far / 10, h / 10]
                            if j == 0
                            else [l / 10, near / 10, h / 10, far / 10]
                        )
                    )
                    if stripe.intersection(region).area < 0.98 * stripe.area:
                        continue
                    pairs.append((x, y, j, far - near))
        repairs.append(pairs)
        if not pairs:
            continue
        moves = []
        for x, y, j, delta in pairs:
            d = bounds[y][j] - bounds[x][j + 2]
            moves.extend(
                [
                    d == 0,
                    bounds[x][3 - j] <= bounds[y][1 - j],
                    bounds[y][3 - j] <= bounds[x][1 - j],
                ]
            )
            if (
                delta < threshold
                and delta
                < round(
                    min(
                        region.bounds[2] - region.bounds[0],
                        region.bounds[3] - region.bounds[1],
                    )
                    * 10
                )
                + 1
                and len(pairs) == 1
            ):
                moves.append(d >= threshold)
        separate(m, moves)
    if constrain is not None:
        constrain(m, bounds)
    m.minimize(sum(cost))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.linearization_level = 2
    solver.parameters.stop_after_first_solution = False
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = budget
    status = solver.solve(m)
    if status == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    for v in collections:
        bounds.pop("#" + v)
    record = dict(
        radius_dm=radius,
        deterministic=solver.response_proto.deterministic_time,
        status=solver.status_name(status),
        affected=sorted(affected),
        interfaces=constraints,
        moves=repairs,
        seed=seed,
        workers=1,
        budget=budget,
        seconds=perf_counter() - t,
    )
    if status in (cp.OPTIMAL, cp.FEASIBLE):
        record["boxes"] = {
            k: [solver.value(x) / 10 for x in r] for k, r in bounds.items()
        }
        record["gates"] = {
            k: [solver.value(z) / 10, i] for k, (z, i, _, _) in moved_gates.items()
        }
    return record
