"""Continuous millimetre dock positions and street depth with disjunctive obstacle separation."""

from ortools.sat.python import cp_model
from shapely import box
from shapely.affinity import affine_transform

from tools.layout_design import polygon


def mm(v):
    return round(v * 1000)


def preferred(domain, anchor):
    a, b, c, d = domain.bounds
    x, y = anchor
    return min([(abs(x - a), (1, 0)), (abs(y - b), (0, 1)), (abs(x - c), (-1, 0)), (abs(y - d), (0, -1))])[
        1
    ]


def dock_positions(f, project, domain, loads=None):
    """Optimize a free row of piers. Retest the assembled solution against the actual polygon."""
    if f.log["split"] != len(f.facade) or len(f.facade) < 2:
        return None
    roles = f.zoning.roles
    axis = preferred(domain, roles["patient"]["point"])
    dx, dy = axis

    def pt(x, y):
        return x * dy - y * dx, x * dx + y * dy

    def local(p):
        return affine_transform(p, [dy, -dx, dx, dy, 0, 0])

    site = local(domain)
    lo, bottom, hi, top = map(mm, site.bounds)
    anchors = {a["id"]: tuple(map(mm, pt(*a["point"]))) for a in roles.values()}
    obstacles = [tuple(map(mm, local(polygon(r)).bounds)) for r in project.get("fixed_objects", [])]
    model = cp_model.CpModel()

    def horizontal(name):
        return model.new_int_var(lo, hi, name)

    def absolute(expr):
        term = model.new_int_var(0, 2 * (hi - lo + top - bottom), "delta")
        model.add_abs_equality(term, expr)
        return term

    y = model.new_int_var(bottom, top, "origin")
    front = horizontal("front")
    back = horizontal("back")
    x = [horizontal("wing" + str(i)) for i in range(len(f.facade))]
    start, end = horizontal("start"), horizontal("end")
    rs, re = horizontal("rs"), horizontal("re")

    def separate(x1, y1, x2, y2):
        model.add(x1 >= lo)
        model.add(x2 <= hi)
        model.add(y1 >= bottom)
        model.add(y2 <= top)
        for a, b, c, d in obstacles:
            disjoint = [model.new_bool_var("clear") for _ in range(4)]
            for opt, condition in zip(disjoint, (x2 <= a - 10, x1 >= c + 10, y2 <= b - 10, y1 >= d + 10)):
                model.add(condition).only_enforce_if(opt)
            model.add_bool_or(disjoint)

    def envelope(keys):
        bounds = [f.shapes[k].bounds for k in keys]
        return [mm(fn(b[j] for b in bounds)) for j, fn in enumerate((min, min, max, max))]

    patient = roles["patient"]["id"]
    plaza = [patient.split(":")[1]] + [r.id for r in f.zoning.plaza]
    team = [r.id for r in f.zoning.back] + [
        a["id"].split(":")[1] for k, a in roles.items() if k != "patient"
    ]
    a, b, c, d = envelope(plaza)
    front_left, front_right = a, c
    separate(front + a, y + b, front + c, y + d)
    model.add(start <= front + a)
    model.add(end >= front + c)
    height = mm(f.shapes["street"].bounds[3])
    separate(start, y, end, y + height)
    if team:
        a, b, c, d = envelope(team)
        separate(back + a, y + b, back + c, y + d)
        model.add(rs <= back + a)
        model.add(re >= back + c)
        _, v, _, t = map(mm, f.shapes["returnway"].bounds)
        separate(rs, y + v, re, y + t)
    else:
        model.add(rs == re)
    offsets = {k: front for k in plaza} | {k: back for k in team}
    weighted = []
    previous = None
    extrema = []
    flips = {}
    sides = []
    lanes = [[], []]
    gap = mm(f.log["gap"])
    # In the second pass each whole service zone can switch side and independently slide.
    # The public forecourt is a reserved interval on the patient side.
    if loads:
        lanes[1].append(
            model.new_fixed_size_interval_var(front + front_left, front_right - front_left + gap, "apron")
        )
    for index, i in enumerate(f.log["order"]):
        pod = f.zoning.pods[i]
        members = [r.id for r in [pod.hall, *pod.members]] + ["pod" + str(i)]
        if "work_" + pod.hall.node in f.names:
            members.append("work_" + pod.hall.node)
        a, b, c, d = envelope(members)
        shift = x[index] - a
        offsets.update({k: shift for k in members})
        right = x[index] + c - a
        if loads:
            flip = model.new_bool_var("opposite")
            sides.append(flip)
            for k in members:
                flips[k] = flip
            for lane, lit in enumerate((flip.Not(), flip)):
                lanes[lane].append(
                    model.new_optional_fixed_size_interval_var(x[index], c - a + gap, lit, f"ward{i}")
                )
            extent = d - b
            separate(
                x[index], y + height - (height + extent) * flip, right, y + d - (height + extent) * flip
            )
            model.add_hint(flip, int(index % 2 and index < len(f.facade) - 1))
        else:
            separate(x[index], y + b, right, y + d)
        if not loads and previous is not None:
            model.add(x[index] >= previous + mm(f.log["gap"]))
        previous = right
        model.add(start <= x[index])
        model.add(end >= right)
        if team:
            l = model.add(rs <= x[index] + mm(f.log["depth"]))
            r = model.add(re >= right - mm(f.log["depth"]))
            if loads:
                l.only_enforce_if(flip.Not())
                r.only_enforce_if(flip.Not())
        dist = absolute(x[index] + (c - a) // 2 - front)
        weighted.append(dist)
        extrema.append(dist + (mm(loads[pod.hall.id]) if loads else (d - b) // 2))
    if loads:
        model.add(sum(sides) >= 1)
        model.add(sum(sides) < len(sides))
        for intervals in lanes:
            model.add_no_overlap(intervals)
    longest = model.new_int_var(0, hi - lo + top - bottom, "radius")
    model.add_max_equality(longest, extrema)
    arrival = []
    for key, (a, b) in anchors.items():
        u, v = [mm((i + j) / 2) for i, j in zip(*f.exits[key])]
        xv = (front if key == patient else back) + u
        yv = y + v
        approach = absolute(xv - a) + absolute(yv - b)
        arrival.append((5 if key == patient else 2) * approach)
        # Where the entry anchor is beyond the outer elevation reserve a clear straight apron.
        if key == patient and b <= bottom or key != patient and b >= top:
            for u0, v0, u1, v1 in obstacles:
                vertical = model.new_bool_var("clear_apron")
                model.add(yv <= v0 - 10 if key == patient else yv >= v1 + 10).only_enforce_if(vertical)
                if u0 <= a <= u1:
                    model.add(vertical == 1)
                else:
                    model.add(xv <= u0 - 10 if a < u0 else xv >= u1 + 10).only_enforce_if(vertical.Not())
    model.minimize(
        (15 if loads else 5) * longest + sum(weighted) + 2 * (end - start + re - rs) + sum(arrival)
    )
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = 2029
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = 0.45 if loads else 0.08
    outcome = solver.solve(model)
    if outcome not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        return None
    if loads:
        # Adding a redundant bound changes CP-SAT's incumbent order. Keep both searches and
        # evaluate against the same centre-of-arrival requirement.
        def centered(solution):
            left = solution.value(front - start)
            right = solution.value(end - front)
            return 4 * min(left, right) >= left + right

        second = cp_model.CpSolver()
        second.parameters.copy_from(solver.parameters)
        model.add(4 * (front - start) >= end - start)
        model.add(4 * (end - front) >= end - start)
        result = second.solve(model)
        if result in (cp_model.FEASIBLE, cp_model.OPTIMAL) and (
            not centered(solver) or second.objective_value < solver.objective_value
        ):
            outcome, solver = result, second
        if not centered(solver):
            return None
    shapes = {}
    for k, p in f.shapes.items():
        a, b, c, d = p.bounds
        if k == "street":
            a, c = solver.value(start) / 1000, solver.value(end) / 1000
        elif k == "returnway":
            a, c = solver.value(rs) / 1000, solver.value(re) / 1000
        else:
            shift = solver.value(offsets[k]) / 1000
            a, c = round(a + shift, 3), round(c + shift, 3)
            if k in flips and solver.value(flips[k]):
                b, d = round(height / 1000 - d, 3), round(height / 1000 - b, 3)
        shapes[k] = box(a, b, c, d)
    origin_y = solver.value(y) / 1000
    if not all(
        site.covers(box(a, round(b + origin_y, 3), c, round(d + origin_y, 3)))
        for a, b, c, d in (r.bounds for r in shapes.values())
    ):
        return None
    f.shapes = shapes
    if loads:
        order = []
        for j, i in enumerate(f.log["order"]):
            south = bool(solver.value(sides[j]))
            order.append((south, solver.value(x[j]), i))
            if not south:
                continue
            pod = f.zoning.pods[i]
            key = f"pod{i}"
            f.facade[pod.hall.node][0] = -1
            f.edges.discard(tuple(sorted((key, "returnway"))))
            a, b, c, d = shapes[key].bounds
            tip = min(shapes[r.id].bounds[1] for r in pod.members)
            if tip < d - 1.75:
                shapes[key] = box(a, tip, c, d)
        f.log.update(order=[i for _, _, i in sorted(order)], split=len(order) - solver.value(sum(sides)))
    for k, p in f.exits.items():
        shift = solver.value(front if k == patient else back) / 1000
        f.exits[k] = [[round(a + shift, 3), b] for a, b in p]
    for k, row in f.facade.items():
        hall = next(p.hall for p in f.zoning.pods if p.hall.node == k)
        row[1] = round(row[1] + solver.value(offsets[hall.id]) / 1000 - solver.value(front) / 1000, 3)
    f.log.update(
        axis=list(axis),
        origin=[dx * origin_y, dy * origin_y],
        solver=solver.status_name(outcome),
        estimated_outside=round(solver.value(sum(arrival)) / 5000, 2),
    )
    return (
        solver.value(longest) / 1000
        + f.log["estimated_outside"]
        + sum(shapes[k].area for k in f.names) / 60
    )
