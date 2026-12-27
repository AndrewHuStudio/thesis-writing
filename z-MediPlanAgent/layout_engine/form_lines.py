"""Shared massing lines for an existing, audited floor. Integer distances in dm."""

from collections import defaultdict
from itertools import combinations
from math import ceil
from statistics import median
from time import perf_counter
from ortools.sat.python import cp_model as cp

from .parcel import Parcel
from .site import domain
from .traffic import OPENINGS


def spans(rects):
    return {k: [round(v * 10) for v in r] for k, r in rects.items()}


def bands(g):
    catchments = defaultdict(list)
    for k, n in g["nodes"].items():
        if n["group"] not in ("public", "back"):
            catchments[n["group"]].append(k)
    return dict(catchments)


def edges(r):
    """Dense rectangles hide their internal edges. Only exposed fragments define a facade."""
    left = defaultdict(int)
    neighbours = []
    for a, b in combinations(r, 2):
        for j in range(2):
            t = 1 - j
            lo, hi = max(r[a][t], r[b][t]), min(r[a][t + 2], r[b][t + 2])
            if hi <= lo:
                continue
            for x, y in ((a, b), (b, a)):
                if r[x][j + 2] == r[y][j]:
                    neighbours.append((x, y, j, hi - lo))
                    left[x, j + 2] += hi - lo
                    left[y, j] += hi - lo
    exposed = {(k, i): q[3 - i % 2] - q[1 - i % 2] - left[k, i] for k, q in r.items() for i in range(4)}
    return {k: v for k, v in exposed.items() if v > 0}, neighbours


def adjust(p, g, sizes, c, pose, row, seed, trace, *, axes, radius, budget, scope, redistribute=False):
    """One sweep implementation. Directional proposals are not accepted plans."""
    from .concept_grid import review_with_grid
    from .floor_observation import compare
    from .floor_policy import wall_load

    initial = row
    data = dict(graph=g, sizes=sizes, gates=dict(main=c["frontage"]["main"]))
    if "form" in c or c.get("exterior_uses"):
        data["concept"] = c
    profile = dict(consult=[1.19, 1.357, 1.512], depth=[3.616, 4.353, 5.252])
    gaps = row.get("gaps", [])
    for j, axis in enumerate(axes):
        projected = wall_load(pose["boxes"])
        control = dict(radius=radius, budget=budget, pitch=c["pitch"], seed=seed,
                       shell_dm2=projected, transition=redistribute and j < 2,
                       pockets=[set(v["spaces"]) for v in gaps])
        out = sweep(p, data, pose, axis, profile, control)
        item = dict(scope=scope, axis=axis, status=out["status"], accepted=False,
                    estimated_walls_m2=projected / 100)
        trace.append(item)
        if "position" not in out:
            continue
        trial = out["position"]
        candidate = review_with_grid(p, g, sizes, trial, c["pitch"], seed)
        item["errors"] = candidate["errors"][:4]
        item["changed"] = [k for k in p["rooms"] if initial["plan"]["boxes"][k] != trial["boxes"][k]]
        if "commission09" in p:
            keep = compare(p, g, c, row, candidate, item)
            if keep:
                item["accepted"] = True
                row = candidate
                if not row["errors"]:
                    return row
            # Only a guide to the next axis. Never chain through an occupied
            # exterior reserve, a broken interface or an uncheckable pose.
            if item["decision"] in ("outdoor", "intent", "missing geometry"):
                continue
        elif not candidate["errors"]:
            item["accepted"] = True
            return candidate
        pose = trial
        if redistribute or candidate.get("gaps"):
            gaps = candidate.get("gaps", [])
    return row


def sweep(p, intent, pose, j, profile, control, active=None):
    start = perf_counter()
    g = intent["graph"]
    sizes = intent["sizes"]
    boxes = spans(pose["boxes"])
    pitch = round(control["pitch"] * 10)
    t = 1 - j
    exposed, neighbours = edges(boxes)
    units = bands(g)
    radius = control["radius"]
    budget = control["budget"]
    model = cp.CpModel()
    parcel = Parcel(domain(p), 0.24)
    rects = {}
    costs = []

    def amount(expr):
        cost = model.new_int_var(0, 10000000, "distance")
        model.add_abs_equality(cost, expr)
        return cost

    def join(a, b, importance):
        costs.append(max(1, round(importance / 17)) * amount(a - b))

    def overlap(x, y):
        return min(x[t + 2], y[t + 2]) - max(x[t], y[t])

    def stitch(a, b, dim, minimum):
        for x, y in ((a, b), (b, a)):
            model.add(rects[x][dim + 2] >= rects[y][dim] + minimum)

    net = []
    for k, r in boxes.items():
        q = rects[k] = list(r)
        spec = sizes[k]
        other = r[t + 2] - r[t] - 2
        if active is None or k in active:
            for d in (j, j + 2):
                q[d] = model.new_int_var(r[d] - radius, r[d] + radius, k)
                model.add_hint(q[d], r[d])
                costs.append(amount(q[d] - r[d]))
            parcel.contain(model, q)
            length = q[j + 2] - q[j] - 2
            if control.get("preserve_rooms") and k in p["rooms"]:
                model.add(length == r[j + 2]-r[j]-2)
            aspect = round(spec.get("aspect", 2.35) * 100)
            model.add(length >= ceil(10 * spec["short"] - 1e-7))
            model.add(100 * length <= aspect * other)
            model.add(100 * other <= aspect * length)
            # A wall adjustment must preserve the same public support span as
            # the initial coordination and independent floor_concept check.
            public09 = "commission09" in p and g["nodes"][k]["group"] == "public"
            allowance = pitch + (4 if public09 else 6)
            if other + 2 > allowance:
                model.add(length + 2 <= allowance)
            low = ceil(spec["area"] * 100 - 1e-6)
            pad = min(30, max(0, (r[j + 2] - r[j] - 2) * other - low))
            model.add(length * other >= low + pad)
            model.add(length * other <= int(spec["cap"] * 100))
            target = spec.get("programme_target", spec["area"])
            is_room = k in p["rooms"]
            if is_room or k == intent["gates"]["main"]:
                critical = is_room and spec["name"] in ("调剂", "药库", "护士站", "配液")
                clinical = is_room and any(w in spec["name"] for w in ("诊室", "检查", "治疗", "处置"))
                weight = 215 if critical else 30 if clinical else 8 if is_room else 1
                costs.append(weight * amount(length - round(100 * target / other)))
            if is_room and ("诊室" in spec["name"] or "治疗" in spec["name"]):
                ratio = round(profile["consult"][2] * 100)
                over = model.new_int_var(0, 10000, "consult aspect")
                model.add(over >= 100 * length - ratio * other)
                model.add(over >= 100 * other - ratio * length)
                costs.append(over)
        net.append((q[j + 2] - q[j]) * (other + 2))
    # Compare mass changes under the same shell allowance, then measure the actual shell.
    lo,hi=[int(100*z)-control["shell_dm2"] for z in p["gross"]]
    if control.get("transition") and "commission09" in p:
        # An axis move alone cannot always repair total area. Preserve the obligation
        # for the next axis and require a fresh measured shell before acceptance.
        excess=model.new_int_var(0,2000000,"area still to redistribute")
        model.add(excess>=lo+200-sum(net))
        model.add(excess>=sum(net)-hi+200)
        costs.append(excess*40)
    else:
        model.add(sum(net)<=hi)
        model.add(sum(net)>=lo)
    # A maximal section along the moving axis has a fixed left-to-right order.
    for a, b in combinations(boxes, 2):
        x, y = boxes[a], boxes[b]
        if overlap(x, y) <= 0:
            continue
        if x[j] > y[j]:
            x, y, a, b = y, x, b, a
        gap = y[j] - x[j + 2]
        assert gap >= 0
        distance = rects[b][j] - rects[a][j + 2]
        if gap == 0:
            model.add(distance == 0)
        else:
            model.add(distance >= 0)
            if (
                (a, j + 2) in exposed
                and (b, j) in exposed
                and gap <= 2.5 * pitch
                and not any(
                    r[t] <= max(x[t], y[t]) and r[t + 2] >= min(x[t + 2], y[t + 2]) and x[j + 2] <= r[j] < y[j]
                    for r in boxes.values()
                )
            ):
                if any(a in gap and b in gap for gap in control.get("pockets", ())):
                    costs.append(900 * amount(distance))
                near = model.new_bool_var("closed")
                model.add(distance == 0).only_enforce_if(near)
                model.add(distance >= max(12, min(pitch, gap))).only_enforce_if(near.Not())
                costs.append(195 * amount(distance))
                costs.append(420 * (1 - near))
    # Each original T-junction remains a physical contact. Align exterior frontages
    # across groups; preserve deliberate changes at the entry by its own reserve.
    for a, b, dim, width in neighbours:
        if dim != t:
            continue
        stitch(a, b, j, min(width, 9))
        for d in (j, j + 2):
            ext = (a, d) in exposed and (b, d) in exposed
            u, v = rects[a][d], rects[b][d]
            if ext:
                join(u, v, 2450)
                costs.append(5 * amount(u - v))
            elif boxes[a][d] == boxes[b][d]:
                join(u, v, 78)
            elif (a, d) in exposed or (b, d) in exposed:
                join(u, v, 210)
        if g["nodes"][a]["group"] == g["nodes"][b]["group"]:
            for d in (j, j + 2):
                join(rects[a][d], rects[b][d], 30)
    # Step-backs across a neighbouring bay can share one facade datum.
    for d in (j, j + 2):
        options = [k for k in boxes if (k, d) in exposed]
        for a, b in combinations(options, 2):
            gap = max(0, -overlap(boxes[a], boxes[b]))
            if gap > pitch * 2.2 or abs(boxes[a][d] - boxes[b][d]) > pitch:
                continue
            if gap > 0 and any(
                r[t] <= max(boxes[a][t], boxes[b][t])
                and r[t + 2] >= min(boxes[a][t + 2], boxes[b][t + 2])
                and r[j] < min(boxes[a][d], boxes[b][d])
                and r[j + 2] > max(boxes[a][d], boxes[b][d])
                for r in boxes.values()
            ):
                continue
            join(rects[a][d], rects[b][d], 1800 if gap < 0.5 * pitch else 730)
    # Link departmental extents and the public backbone to the original design bay.
    origin = min(r[j] for r in boxes.values())
    phase = model.new_int_var(origin - pitch // 2, origin + pitch // 2, "axis_phase")
    levels = {}
    groups = units | {k: [k] for k, n in g["nodes"].items() if n["group"] in ("public", "back")}
    for k, members in groups.items():
        bounds = []
        for d in (j, j + 2):
            q = model.new_int_var(0, 3000, "group line")
            (model.add_min_equality if d == j else model.add_max_equality)(q, [rects[v][d] for v in members])
            bounds.append(q)
            idx = round(2 * ((min if d == j else max)(boxes[v][d] for v in members) - origin) / pitch)
            costs.append(amount(2 * q - 2 * phase - idx * pitch))
        levels[k] = bounds
        if len(members) >= 3:
            widths = [boxes[v][t + 2] - boxes[v][t] for v in members]
            side = max(boxes[v][t + 2] for v in members) - min(boxes[v][t] for v in members)
            limit = round(profile["depth"][2] * median(widths))
            extra = model.new_int_var(0, 3000, "band depth")
            if side > limit:
                model.add(extra >= bounds[1] - bounds[0] - limit)
            costs.append(3 * extra)
    # Lock real door incidences, including windows, without adding contact rights.
    for e in g["relations"]:
        if e["type"] not in OPENINGS or e["level"] != "must" or e["type"] == "interface":
            continue
        a, b = e["a"], e["b"]
        if boxes[a][t + 2] == boxes[b][t] or boxes[b][t + 2] == boxes[a][t]:
            stitch(a, b, j, 2 * ceil(5 * e.get("width", 1.8 if e["type"] == "open" else 1.1) + 2.4))

    # The public approach can be nested deeply between occupied wings.
    # Only the first visible facade on either side is a frontage of this entrance.
    def landings(a, f, u, z):
        facing = set()
        sign = 1 if f < 2 else -1
        station = boxes[a][f]
        stations = sorted({v for b in boxes.values() for v in b[t::2] if (station - v) * sign >= 0})
        for x, y in zip(stations, stations[1:]):
            strip = [k for k, r in boxes.items() if r[t] <= x and r[t + 2] >= y]
            for d in (j, j + 2):
                direction = 1 if d == j else -1
                gaps = [((boxes[k][d] - u) * direction, k) for k in strip if (boxes[k][d] - u) * direction > 0]
                if gaps:
                    gap, k = min(gaps)
                    if gap <= pitch * 2 and (k, d) in exposed:
                        facing.add((k, d, direction))
        for k, d, direction in sorted(facing):
            costs.append(490 * amount(rects[k][d] - z - direction * pitch))

    gates = {}
    for e in g["relations"]:
        if e["type"] != "interface":
            continue
        a = e["a"]
        u, f = pose["gates"][e["id"]]
        u = round(10 * u)
        h = f % 2
        m = ceil(5 * e.get("width", 1.1)) + (11 if e["b"] == "@main" else 6)
        z = model.new_int_var(0, 3000, "entry") if h != j and (active is None or a in active) else u
        if h != j:
            model.add(z >= rects[a][j] + m)
            model.add(z <= rects[a][j + 2] - m)
            costs.append(amount(z - u))
            if control.get("entry_study") and e["b"] == "@main":
                landings(a, f, u, z)
        for k, r in boxes.items():
            if a == k:
                continue
            side = (r[f] - boxes[a][f]) * (1 if f < 2 else -1)
            if side >= 0:
                if h == j and r[t + 2] > u - m and r[t] < u + m:
                    model.add((rects[k][f] - rects[a][f]) * (1 if f < 2 else -1) >= 0)
            elif h != j:
                if r[j + 2] <= u:
                    model.add(rects[k][j + 2] <= z - m)
                elif r[j] >= u:
                    model.add(rects[k][j] >= z + m)
        gates[e["id"]] = (z, f)
    if "commission09" in p:
        from .brief_grid import controls
        links={e["id"]: (gates[e["id"]][0],e["a"],gates[e["id"]][1]) for e in g["relations"]if e["type"]=="interface"}
        controls(model,rects,p,g,links)
    concept = intent.get("concept", {})
    if "form" in concept or concept.get("exterior_uses"):
        from .floor_concept import structural_limits

        structural_limits(model, rects, concept)
    if "hall_split" in concept:
        info=concept["hall_split"]
        main=rects[info["main"]]
        face=info["face"]
        other=(face+2)%4
        for k in info["flanks"]:
            model.add((main[face]-rects[k][face])*(1 if face<2 else -1)<=0)
        # Permit an L-shaped continuation, never a disconnected vestibule.
        model.add(main[other]==rects[info["stem"]][other])
    model.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.linearization_level = 2
    solver.parameters.random_seed = control["seed"]
    solver.parameters.max_deterministic_time = budget
    result = solver.solve(model)
    if result == cp.MODEL_INVALID:
        raise ValueError(model.validate())
    info = dict(axis=j, seconds=round(perf_counter() - start, 4), status=solver.status_name(result))
    if result in (cp.FEASIBLE, cp.OPTIMAL):
        info.update(
            phase=solver.value(phase) / 10,
            envelopes={k: [solver.value(x) / 10 for x in r] for k, r in levels.items()},
            position=dict(
                boxes={k: [solver.value(v) / 10 for v in r] for k, r in rects.items()},
                gates={k: [solver.value(z) / 10, f] for k, (z, f) in gates.items()},
            ),
        )
    return info
