"""Optimise offset walls along a chain of hubs, preserving real opening frontage.

Room breaks need not align with hub partitions. A branch is swept in the order
chosen by Topology, with a separately advancing wall on either side. Depths,
side assignment, chain contact, hub lengths and room widths are solved jointly.
"""

from ortools.sat.python import cp_model as cp


def offset_faces(rooms, group, clusters, limit, target, preference, penalty, bounds):
    model = cp.CpModel()

    def var(lo, hi):
        return model.new_int_var(lo, hi, "")

    def depth():
        return model.new_int_var_from_domain(cp.Domain.from_values(list(range(33, 64, 3))), "")

    lower, upper, path = depth(), depth(), var(30, 65)
    width = var(29, limit)
    height = var(96, 191)
    model.add(lower <= upper)
    model.add(height == lower + upper + path)
    if target:
        model.add(width == round(target[0] * 10))
        model.add(height == round(target[1] * 10))
    positions = [0, 0]
    frontier = 0
    hubs = {}
    cells = {}
    owners = {}

    def fit(room, d, w, start=33, end=64, step=3):
        rows = []
        mins = []
        maxs = []
        for n in range(start, end, step):
            rng = bounds(room, n)
            if rng:
                rows.append((n, *rng))
                mins.append(rng[0])
                maxs.append(rng[1])
        if not rows:
            model.add(False)
            return
        a, b = var(min(mins), max(mins)), var(min(maxs), max(maxs))
        model.add_allowed_assignments([d, a, b], rows)
        model.add(w >= a)
        model.add(w <= b)

    cost = []
    for hub, parts in zip(group["hubs"], clusters):
        name = hub["name"]
        end = var(29, limit)
        counter = group.get("counter_front", 25)
        has_counter = any(rooms[k]["kind"] in ("registration", "pharmacy_counter") for k in hub["rooms"])
        model.add(end >= frontier + (max(29, counter) if has_counter else 29))
        if name in rooms:
            span = var(29, limit)
            model.add(span == end - frontier)
            fit(rooms[name], path, span, 30, 66, 1)
        hubs[name] = (frontier, end)
        for part in parts:
            side = model.new_bool_var("")
            for key in part:
                a, b, w = var(0, limit), var(0, limit), var(20, limit)
                d = depth()
                model.add_element(side, [lower, upper], d)
                fit(rooms[key], d, w)
                model.add(b == a + w)
                # The door may only use the portion shared with its assigned hub.
                clearance = counter if rooms[key].get("kind") in {"pharmacy_counter", "registration"} else 22
                if counter > 25:
                    model.add(w >= clearance)
                model.add(b >= frontier + clearance)
                model.add(a <= end - clearance)
                for i, on in enumerate((side.Not(), side)):
                    model.add(a == positions[i]).only_enforce_if(on)
                    advanced = var(0, limit)
                    model.add(advanced == b).only_enforce_if(on)
                    model.add(advanced == positions[i]).only_enforce_if(on.Not())
                    positions[i] = advanced
                cells[key] = (a, b, side)
                owners[key] = name
        for wall in positions:
            distance = var(0, limit)
            model.add_abs_equality(distance, wall - end)
            cost.append(distance)
        frontier = end
    for pos in [*positions, frontier]:
        model.add(pos == width)
    area = var(0, limit * 191)
    model.add_multiplication_equality(area, width, height)
    for d in (lower, upper):
        diff = var(0, 40)
        model.add_abs_equality(diff, d - round(preference * 10))
        cost.append(8 * diff)
    model.minimize(area + round(10 * penalty) * width + sum(cost))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = 0.28
    status = solver.solve(model)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return None

    def v(n):
        return solver.value(n)

    boxes = {}
    for k, (a, b) in hubs.items():
        boxes[k] = [v(a), v(lower), v(b), v(lower) + v(path)]
    for k, (a, b, i) in cells.items():
        y = v(lower) + v(path) if v(i) else 0
        boxes[k] = [v(a), y, v(b), y + v(upper if v(i) else lower)]
    return dict(
        width=v(width) / 10,
        height=v(height) / 10,
        owners=owners,
        boxes={k: [c / 10 for c in rect] for k, rect in boxes.items()},
        group=group["name"],
        hubs=list(hubs),
        method="contact",
        optimal=status == cp.OPTIMAL,
    )
