"""One bounded post-acceptance neighbourhood, separate from cold-start evidence."""

from ortools.sat.python import cp_model as cp
from .orthogonal import contact, dimensions, separate
from .layer_patch import schedule
from .traffic import OPENINGS
from .concept_grid import review_with_grid
from .validation import measure
from .joint_search import operations
from .brief_grid import exterior
from .openings import common
from .floor_concept import structural_limits
from .parcel import Parcel
from .site import domain
from math import ceil


def dock(p, d, row, unit, stem, seed, budget, *, gaps=(), expand=False):
    """Reattach a terminal group at a second wall without adding any access right."""
    assert not row["errors"]
    z = row["plan"]
    r = {k: [round(v * 10) for v in a] for k, a in z["boxes"].items()}
    g = d["graph"]
    ids = sorted(k for k, n in g["nodes"].items() if n["group"] == unit)
    assert ids and stem not in ids
    active = set(ids + [stem])
    stable = set(r) - active
    m = cp.CpModel()
    parcel = Parcel(domain(d["effective"]), 0.24)
    dims = [round(v * 10) for v in domain(d["effective"]).bounds[2:]]
    pitch = round(z["pitch"] * 10)
    trunk = r[stem]
    j = int(trunk[3] - trunk[1] > trunk[2] - trunk[0])
    end = j + (2 if sum(r[k][j] + r[k][j + 2] for k in ids) > len(ids) * (trunk[j] + trunk[j + 2]) else 0)
    old = trunk[end]
    delta = m.new_int_var(0, trunk[j + 2] - trunk[j] - 1, "edge")
    trunk[end] = old + (-1 if end >= 2 else 1) * delta
    dims_stem = [trunk[i + 2] - trunk[i] for i in (0, 1)]
    m.add(dims_stem[j] >= ceil(10 * d["sizes"][stem]["short"]) + 2)
    for call in z["doors"]:
        if call["a"] == stem and call["kind"] == "interface":
            anchor = round(call["point"][j] * 10)
            margin = ceil(5 * call["width"]) + 6
            m.add(trunk[j] <= anchor - margin)
            m.add(trunk[j + 2] >= anchor + margin)
    occupied = []
    seams = []
    released = set()
    if expand:
        receivers = sorted(
            {
                k
                for gap in gaps
                for k in gap["spaces"]
                if k in p["rooms"] and k in stable and common(z["boxes"][k], z["boxes"][stem])
            }
        )
        if receivers:
            key = receivers[0]
            active.add(key)
            stable.remove(key)
            released.add(key)
            diff = m.new_int_var(0, pitch, "interface adjustment")
            r[key][end] += diff if end >= 2 else -diff
            parcel.contain(m, r[key])
            seams.append(diff)
            occupied.append(diff * (r[key][3 - j] - r[key][1 - j]))
            for other in sorted(stable):
                separate(
                    m, [v[i + 2] <= u[i] for v, u in [(r[other], r[key]), (r[key], r[other])] for i in (0, 1)]
                )
    for k in ids:
        x, y = [m.new_int_var(0, lim, k) for lim in dims]
        w, h = [m.new_int_var(1, pitch, k) for i in (0, 1)]
        spec = d["sizes"][k]
        base = spec["area"] + 0.26
        slack = dimensions(m, k, spec | dict(area=base), w, h)
        occupied.append(slack + ceil(base * 100 - 1e-7) + 2 * (w + h) - 4)
        for n, span in enumerate((w, h)):
            term = m.new_int_var(0, 2 * pitch, k + "/change")
            m.add_abs_equality(term, span - round(10 * (z["boxes"][k][n + 2] - z["boxes"][k][n])))
            seams.append(term)
        r[k] = [x, y, x + w, y + h]
        parcel.contain(m, r[k])
        for a in sorted(stable | released | {stem} | set(ids[: ids.index(k)])):
            separate(m, [v[i + 2] <= u[i] for v, u in [(r[a], r[k]), (r[k], r[a])] for i in (0, 1)])
    # Do not trade a dangling wing for an oversized terminal or a free
    # extension past the last room. Retain the overall allocation to the stem.
    previous = sum(
        round(100 * (z["boxes"][a][2] - z["boxes"][a][0]) * (z["boxes"][a][3] - z["boxes"][a][1]))
        for a in ids
    )
    m.add(sum(occupied) <= previous + delta * dims_stem[1 - j])
    extreme = m.add_max_equality if end >= 2 else m.add_min_equality
    extreme(trunk[end], [r[k][end] for k in ids])
    align = []
    for a in ids:
        for b in sorted(stable):
            for u, v in ((a, b), (b, a)):
                for i in (0, 1):
                    t = 1 - i
                    # Restrict the possible docking faces to the stem's own
                    # neighbourhood, independent of which clinical service is near.
                    if r[b][1 - j] - trunk[3 - j] > pitch * 2 or trunk[1 - j] - r[b][3 - j] > pitch * 2:
                        continue
                    if (
                        r[b][j] > z["boxes"][stem][j + 2] * 10 + pitch
                        or r[b][j + 2] < z["boxes"][stem][j] * 10 - pitch
                    ):
                        continue
                    if common(z["boxes"][a], z["boxes"][b]):
                        continue
                    flag = m.new_bool_var("abut")
                    m.add(r[u][i + 2] == r[v][i]).only_enforce_if(flag)
                    for l in (a, b):
                        for h in (a, b):
                            m.add(r[l][t + 2] >= r[h][t] + 24).only_enforce_if(flag)
                    align.append(flag)
    m.add(sum(align) >= 1)
    for e in g["relations"]:
        if (
            e["level"] == "must"
            and e["type"] in OPENINGS
            and e["type"] != "interface"
            and active.intersection((e["a"], e["b"]))
        ):
            contact(m, e, r, {}, dims, {}, [], 1)
    structural_limits(m, r, d["concept"])
    # Conflict-directed cut: require coverage at inset vertices of the
    # outstanding pocket. Full envelope checking still decides acceptance.
    from shapely import Polygon, Point

    for gap in gaps:
        outline = Polygon(gap["outline"], gap["holes"])
        for a, b in outline.exterior.coords[:-1]:
            for dx in (-0.05, 0.05):
                for dy in (-0.05, 0.05):
                    x, y = a + dx, b + dy
                    if not outline.contains(Point(x, y)):
                        continue
                    selectors = []
                    for key in sorted(active):
                        bit = m.new_bool_var("cover")
                        selectors.append(bit)
                        for i, v in enumerate([x, y]):
                            m.add(2 * r[key][i] <= round(v * 20)).only_enforce_if(bit)
                            m.add(2 * r[key][i + 2] >= round(v * 20)).only_enforce_if(bit)
                    m.add_bool_or(selectors)
    m.minimize(sum(seams))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = budget
    status = solver.solve(m)
    trace = dict(
        status=solver.status_name(status),
        seed=seed,
        budget=budget,
        active=sorted(active),
        fixed=len(stable),
        original=row["check"]["plan_id"],
    )
    if status not in (cp.FEASIBLE, cp.OPTIMAL):
        return dict(trace=trace, errors=[trace["status"]])
    candidate = {k: [solver.value(v) / 10 for v in a] for k, a in r.items()}
    assert all(candidate[k] == z["boxes"][k] for k in stable)
    trace["trial"] = dict(boxes=candidate, gates=schedule(z))
    trace["passive_pairs"] = [
        (a, b) for a in ids for b in sorted(stable) if common(candidate[a], candidate[b])
    ]
    res = review_with_grid(d["effective"], g, d["sizes"], trace["trial"], z["pitch"], seed)
    trace["gaps"] = res.get("gaps", [])
    if res["errors"]:
        return dict(trace=trace, errors=res["errors"])
    check = measure(p, row["intent"], res["plan"])
    facts = operations(p, d, res["plan"], check)
    site = exterior(p, res["plan"], d)
    errors = check["errors"] + facts["issues"] + site["alerts"] + facts["entry"]["review"]
    if errors:
        return dict(trace=trace, errors=errors)
    return dict(
        trace=trace,
        errors=[],
        check=check,
        plan=res["plan"],
        intent=row["intent"],
        search=dict(operations=facts, site_check=site, events=[]),
    )
