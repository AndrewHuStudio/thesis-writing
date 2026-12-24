"""Balance departmental loads against site sections without preassigning any building coordinates."""

from collections import Counter

from ortools.sat.python import cp_model as cp
from shapely import LineString
from shapely.affinity import rotate
from .site import domain, approach_face
from .packing import Conflict


def allocate(p, preferences, tiers, d, to):
    """Signed positions are preferences. No service may disappear or occur twice."""
    local = rotate(domain(p), -90 * ((approach_face(p, "main") - 1) % 4), origin=(0, 0))
    x, y, u, v = local.bounds
    total = p["brief"]["room_net"]
    fees = []
    imbalance = []
    m = cp.CpModel()
    area = Counter()
    counts = Counter()
    for r in p["rooms"].values():
        area[r["service"]] += round(r["area"])
        counts[r["service"]] += 1
    depth = 2 * d + 3
    front = (v - y - min(depth * tiers, v - y)) * 0.25 + y
    weights = {}
    for i in range(1, tiers + 1):
        level = min(v - 0.1, front + min(depth, (v - y) / tiers) * (i - 0.5))
        line = LineString([(x, level), (u, level)]).intersection(local)
        spans = [g for g in getattr(line, "geoms", [line]) if g.length > 0]
        if not spans:
            raise Conflict("no connected section", i)
        width = max(g.length for g in spans)
        reserve = p["brief"]["lobby"] / depth if i == 1 else 4
        weights[i] = max(1, width - reserve)
    indices = [sign * i for sign in (-1, 1) for i in weights]
    targets = {i: round(total * weights[abs(i)] / sum(weights.values()) / 2) for i in indices}
    choices = {}
    front_face = approach_face(p, "main")
    requested = {k: [] for k in preferences}
    for role, key in to.items():
        relative = (approach_face(p, role) - front_face) % 4
        requested[key].append(relative)
    public = {r["service"] for r in p["rooms"].values() if r["zone"] == "Z01"}
    for k, want in preferences.items():
        choices[k] = {i: m.new_bool_var(f"{k}_{i}") for i in indices}
        m.add_exactly_one(choices[k].values())
        for i, var in choices[k].items():
            cost = (6 if i * want < 0 else 0) + abs(abs(i) - abs(want))
            if k in public:
                cost += 14 * (abs(i) - 1)
            for side in requested[k]:
                if side == 2:
                    cost += 12 * (tiers - abs(i))
                if side in (1, 3) and (side == 1) != (i > 0):
                    cost += 90
            fees.append(cost * var)
    # Charge for separation along the spine in proportion to actual scheduled transfers.
    from itertools import pairwise

    loads = Counter()
    for trip in p["trips"]:
        units = [p["rooms"][k]["service"] for k in trip["stops"] if k != "@"]
        for a, b in pairwise(units):
            if a != b:
                loads[tuple(sorted((a, b)))] += 1
    ranks = {k: sum(abs(i) * flag for i, flag in row.items()) for k, row in choices.items()}
    for (a, b), n in loads.items():
        gap = m.new_int_var(0, tiers, "transfer")
        m.add_abs_equality(gap, ranks[a] - ranks[b])
        fees.append(n * gap)
    worst = m.new_int_var(0, 10000, "worst_overload")
    for i in indices:
        m.add(sum(counts[k] * row[i] for k, row in choices.items()) >= 2)
        load = sum(area[k] * row[i] for k, row in choices.items())
        excess = m.new_int_var(0, round(total), "deviation")
        m.add_abs_equality(excess, load - targets[i])
        m.add(100 * (load - targets[i]) <= worst * targets[i])
        imbalance.append(excess * 9)
    m.minimize(worst * round(total / 6) + sum(fees) * round(total / 50) + sum(imbalance))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = 1.3
    if solver.solve(m) not in (cp.FEASIBLE, cp.OPTIMAL):
        raise Conflict("insufficient balanced units; revise branch count", tiers)
    sides = {-1: [], 1: []}
    actual = {}
    for i in indices:
        keys = [k for k, values in choices.items() if solver.value(values[i])]
        keys.sort(key=lambda k: (bool(requested[k]), k not in public, abs(preferences[k]), k))
        sides[-1 if i < 0 else 1].append(keys)
        actual.update(dict.fromkeys(keys, i))
    return dict(
        left=sides[-1],
        right=sides[1],
        preferences=preferences,
        adjusted={k: [pref, actual[k]] for k, pref in preferences.items() if pref != actual[k]},
    )
