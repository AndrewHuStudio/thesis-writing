"""Resize both axes of a witnessed arrangement, keeping its true circulation graph."""

from itertools import combinations
from math import ceil, sqrt
from time import perf_counter
from ortools.sat.python import cp_model as cp
from .form_lines import spans, edges
from .traffic import OPENINGS
from .orthogonal import separate
from .openings import common
from .parcel import Parcel
from .site import domain
from .brief_grid import controls
from .layer_patch import schedule
from .concept_grid import review_with_grid


def hull(area, short):
    """Lower convex hull of integer net dimensions. Every original point is above it.
    The continuous epigraph of area / width is convex, so no invalid integer point enters.
    """
    stack = []
    for x in range(short, max(short + 1, ceil(area / short) + 1)):
        y = ceil(area / x)
        while len(stack) >= 2:
            a, b = stack[-2]
            c, d = stack[-1]
            if (c - a) * (y - d) > (d - b) * (x - c):
                break
            stack.pop()
        stack.append((x, y))
    return list(zip(stack, stack[1:]))


def refit(p, g, sizes, c, plan, seed, mode, active=None, *, pressure=False):
    start = perf_counter()
    fixed = spans(plan["boxes"])
    exposed, neighbours = edges(fixed)
    pitch = round(10 * c["pitch"])
    m = cp.CpModel()
    parcel = Parcel(domain(p), 0.24)
    r = {}
    costs = []

    def dev(expr, weight):
        v = m.new_int_var(0, 20000, "offset")
        m.add_abs_equality(v, expr)
        costs.append(weight * v)

    for k, q in fixed.items():
        if active is not None and k not in active:
            r[k] = q
            continue
        z = r[k] = []
        for f in q:
            a = m.new_int_var(0, 3000, k)
            m.add_hint(a, f)
            dev(a - f, 1)
            z.append(a)
        parcel.contain(m, z)
        s = sizes[k]
        d = [z[j + 2] - z[j] - 2 for j in (0, 1)]
        short = ceil(10 * s["short"] - 1e-7)
        lower = ceil(100 * (s["area"] + 0.24))
        for j in (0, 1):
            m.add(d[j] >= short)
            m.add(100 * d[j] <= round(100 * s.get("aspect", 2.35)) * d[1 - j])
        for (a, b), (u, v) in hull(lower, short):
            m.add((d[1] - b) * (u - a) >= (d[0] - a) * (v - b))
        # Preserve one support direction, but allow the other axis to grow.
        axis = min((0, 1), key=lambda j: q[j + 2] - q[j])
        m.add(d[axis] <= pitch + (2 if k in c["hierarchy"] else 4))
        target = s.get("programme_target", s["area"])
        goal = max(lower, round(target * 100 * mode))
        ratio = max(0.45, min(2.2, (q[2] - q[0]) / (q[3] - q[1])))
        if k in p["rooms"]:
            for j in (0, 1):
                dev(d[j] - round(sqrt(goal * (ratio if not j else 1 / ratio))), 26)
        else:
            # Keep the required portal length free. Pay for excess depth and preserve lobby capacity.
            width = max(short, round(sqrt(goal / 2))) if k == c["frontage"]["main"] else short
            dev(d[axis] - width, 95)
            dev(d[1 - axis] - max(short, round(goal / width)), 14)
    for k, l in combinations(fixed, 2):
        if active is not None and k not in active and l not in active:
            continue
        choices = []
        for a, b in ((k, l), (l, k)):
            for j in (0, 1):
                t = 1 - j
                gap = fixed[b][j] - fixed[a][j + 2]
                overlap = min(fixed[a][t + 2], fixed[b][t + 2]) - max(fixed[a][t], fixed[b][t])
                if gap < 0:
                    continue
                delta = r[b][j] - r[a][j + 2]
                # A point contact is not a shared wall. Keep one line incident,
                # allowing the other to slide without introducing overlap.
                if pressure and gap == 0 and overlap == 0:
                    choices.append(delta == 0)
                    continue
                if gap == 0 and overlap >= 0:
                    m.add(delta == 0)
                    if overlap > 0:
                        for x, y in ((a, b), (b, a)):
                            m.add(r[x][t + 2] - r[y][t] >= min(5, overlap))
                        for face in (t, t + 2):
                            if (a, face) in exposed and (b, face) in exposed:
                                dev(r[a][face] - r[b][face], 22)
                    continue
                if overlap > 0:
                    m.add(delta >= 0)
                    if not pressure and gap <= pitch and (a, j + 2) in exposed and (b, j) in exposed:
                        if any(
                            fixed[x][j] >= fixed[a][j + 2]
                            and fixed[x][j + 2] <= fixed[b][j]
                            and fixed[x][t] < min(fixed[a][t + 2], fixed[b][t + 2])
                            and fixed[x][t + 2] > max(fixed[a][t], fixed[b][t])
                            for x in fixed
                        ):
                            continue
                        shut = m.new_bool_var("align")
                        m.add(delta == 0).only_enforce_if(shut)
                        m.add(delta >= pitch).only_enforce_if(shut.Not())
                        costs.append(650 * (1 - shut))
                else:
                    # Do not interlock diagonally separated exterior faces
                    # within one bay. Closing their mouth can hide a deep void.
                    if pressure and (a, j + 2) in exposed and (b, j) in exposed and gap <= pitch and overlap >= -pitch:
                        m.add(delta >= 0)
                    choices.append(delta >= 0)
        if choices:
            separate(m, choices)
    if active is not None:
        # Reallocate a witnessed clinical neighbourhood. Keep preferred wall contact
        # optional and distinct from any permission, opening or view guarantee.
        for e in g["relations"]:
            a, b = e["a"], e["b"]
            if e["level"] != "prefer" or e["type"] != "near" or not {a, b} <= active:
                continue
            if {sizes[a].get("activity"), sizes[b].get("activity")}.isdisjoint({"护士站", "调剂"}):
                continue
            choice = []
            for left, right in ((a, b), (b, a)):
                for j in (0, 1):
                    t = 1 - j
                    contact = m.new_bool_var("working frontage")
                    m.add(r[left][j + 2] == r[right][j]).only_enforce_if(contact)
                    for x, y in ((a, b), (b, a)):
                        m.add(r[x][t + 2] - r[y][t] >= 16).only_enforce_if(contact)
                    choice.append(contact)
            m.add_at_most_one(choice)
            costs.append(2600 * (1 - sum(choice)))
    gate = {}
    for e in g["relations"]:
        if e["level"] != "must":
            continue
        a, b = e["a"], e["b"]
        if e["type"] == "interface":
            ref, f = schedule(plan)[e["id"]]
            t = 1 - f % 2
            z = m.new_int_var(0, 3000, "entry")
            dev(z - round(10 * ref), 5)
            margin = ceil(5 * e.get("width", 1.1)) + (11 if b == "@main" else 6)
            m.add(z >= r[a][t] + margin)
            m.add(z <= r[a][t + 2] - margin)
            for k, v in r.items():
                if k != a:
                    outside = v[f] >= r[a][f] if f < 2 else v[f] <= r[a][f]
                    separate(m, [outside, v[t + 2] <= z - margin, v[t] >= z + margin])
            gate[e["id"]] = (z, a, f)
        elif e["type"] in OPENINGS or e["type"] == "wall":
            info = common(fixed[a], fixed[b])
            if not info:
                return {"status": "no common edge", "relation": e["id"]}
            t = 1 - info[0]
            width = 2 * ceil(5 * e.get("width", 1.8 if e["type"] == "open" else 1.1) + 2.4)
            for u, v in ((a, b), (b, a)):
                m.add(r[u][t + 2] >= r[v][t] + width)
    controls(m, r, p, g, gate)
    from .joint_search import entry_limits

    entry_limits(m, r, c)
    if "form" in c:
        from .floor_concept import structural_limits

        structural_limits(m, r, c)
    if pressure:
        # Tangent to occupied area about this attempt, not an area certificate.
        # This replaces the second repair objective only on actual gross excess.
        # The exact wall shell, posts, clinical graph and court must pass afresh.
        demand = []
        for k, old in fixed.items():
            dx, dy = old[2] - old[0], old[3] - old[1]
            v = r[k]
            demand.append(dx * (v[3] - v[1]) + dy * (v[2] - v[0]) - dx * dy)
        m.minimize(sum(demand))
    else:
        m.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.linearization_level = 2
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = 0.74
    st = solver.solve(m)
    if st == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    res = dict(status=solver.status_name(st), seconds=perf_counter() - start)
    if st in (cp.OPTIMAL, cp.FEASIBLE):
        res["position"] = dict(
            boxes={k: [solver.value(x) / 10 for x in v] for k, v in r.items()},
            gates={k: [solver.value(z) / 10, f] for k, (z, _, f) in gate.items()},
        )
    return res


def recover(p, g, sizes, c, row, seed, trace):
    plan = row["plan"]
    if row.get("gaps") and len(row["gaps"]) > 4:
        return row
    for ratio in (1, 0):
        pressure = bool(c.get("reflow") and not ratio and "gross" in row["errors"]
                        and row["enclosure"]["shell_m2"] > p["gross"][1])
        repair = refit(p, g, sizes, c, plan, seed, ratio, pressure=pressure)
        if pressure:
            repair.update(method="exposed corners", before=row["enclosure"]["shell_m2"])
        z = repair.pop("position", None)
        repair.update(scope="joint room dimensions", accepted=False, mode=ratio)
        trace.append(repair)
        if not z:
            break
        candidate = review_with_grid(p, g, sizes, z, c["pitch"], seed)
        repair["changed"] = [k for k in p["rooms"] if plan["boxes"][k] != z["boxes"][k]]
        repair.update(errors=candidate["errors"][:4], shell=candidate.get("enclosure", {}).get("shell_m2"))
        from .floor_observation import compare
        if "commission09" in p and not compare(p, g, c, row, candidate, repair):
            continue
        if not candidate["errors"]:
            repair["accepted"] = True
            return candidate
        if candidate.get("plan") and not candidate.get("gaps"):
            plan = candidate["plan"]
    return row
