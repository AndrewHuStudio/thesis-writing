"""Move shared partition faces, zone interfaces, posts and openings together.

All values in the brief are ratios. The integer lattice is a drawing precision,
not a conversion to metres. A plate is an experimental design hypothesis.
"""

from collections import defaultdict
from itertools import product
from ortools.sat.python import cp_model as cp
import networkx as nx
from layout_engine.form_lines import edges
from layout_engine.orthogonal import separate
from partition import schedule

S = 10


def linked(brief):
    for h, keys in brief["graph"].items():
        for k in keys:
            yield h, k, brief["interfaces"][k]
            if brief["interfaces"][k] == "counter":
                yield h, k, "service"
    for a, b, mode in brief["links"]:
        yield a, b, mode


def refine(brief, base, budget, seed, reopen=False):
    aim, u = schedule(brief)
    design = base.get("study_dimensions")
    if design:
        from dimensions import access_size

        study_step = design["metres_per_unit"] / S
        reach = round((design["clear_goal"] + design["post"]) / study_step)
        served = set(design["primary_passages"])
    unit = round(S * u)
    model = cp.CpModel()

    def var(lo, hi, key):
        return model.new_int_var(lo, hi, key)

    loss = []

    def distance(expr, bound):
        d = var(0, bound, "residual")
        model.add_abs_equality(d, expr)
        return d

    cells = {
        (k, n): [round(S * x) for x in r] for k, rr in base["parts"].items() for n, r in enumerate(rr)
    }
    plate = [round(S * x) for x in base["plate"]]
    x1, y1 = plate[2:]
    maxlen = max(x1, y1)
    exposed, pairs = edges(cells)
    # Each actual shared face is one variable. Collinear but unrelated
    # partitions are free to move independently.
    incidence = nx.Graph()
    incidence.add_nodes_from((a, i) for a in cells for i in range(4))
    ports = defaultdict(list)
    delta = round(0.42 * unit)
    finish = design and design.get("coordinate_detail")
    if finish:
        delta = round(design["movement"] / study_step)
    for a, b, j, l in pairs:
        # Short contacts can disappear when two transverse walls pass each
        # other. Preserve continuous joins within a polygon and long contacts.
        if not reopen or a[0] == b[0] or l > 2 * delta:
            incidence.add_edge((a, j + 2), (b, j))
        ports[a[0], b[0]].append((a, b, j, l))
        ports[b[0], a[0]].append((a, b, j, l))
    walls = {}
    lines = defaultdict(list)
    for components in nx.connected_components(incidence):
        a, i = next(iter(components))
        start = cells[a][i]
        if start in (0, plate[i % 2 + 2]) or any(face in exposed for face in components):
            t = start
        else:
            t = var(max(1, start - delta), min(plate[i % 2 + 2] - 1, start + delta), "wall")
            model.add_hint(t, start)
            loss.append((design.get("stability", 1) if design else 1) * distance(t - start, maxlen))
            if design:
                # Softly line up nearby breaks on overlapping wall runs.
                j = i % 2
                lo = min(cells[c][1 - j] for c, _ in components)
                hi = max(cells[c][3 - j] for c, _ in components)
                for value, position, left, right in lines[j]:
                    if abs(position - start) < 0.3 * unit and max(lo, left) - min(hi, right) < unit:
                        loss.append(100 * distance(t - value, maxlen))
                lines[j].append((t, start, lo, hi))
        walls.update({f: t for f in components})
    rect = {a: [walls[a, i] for i in range(4)] for a in cells}
    axes = []
    for j, ticks in enumerate(base["grid"]):
        step = plate[j + 2] / (len(ticks) - 1)
        seq = [0]
        for tick in ticks[1:-1]:
            start = round(S * tick)
            z = var(start - round(0.31 * step), start + round(0.31 * step), "axis")
            model.add_hint(z, start)
            seq.append(z)
        seq.append(plate[j + 2])
        for a, b in zip(seq, seq[1:]):
            model.add_linear_constraint(b - a, round(0.75 * step), round(1.25 * step))
            weight = design.get("span_cost", 2) if design else 2
            loss.append(weight * distance(b - a - round(step), maxlen))
        axes.append(seq)
        if finish:
            for wall, x, lo, hi in lines[j]:
                for axis, tick in zip(seq[1:-1], ticks[1:-1]):
                    if abs(tick * S - x) <= 2 * delta and hi - lo > unit:
                        fee = min(100, (hi - lo) // 4)
                        if (
                            design.get("coordinate_detail")
                            and abs(tick * S - x) * study_step <= design["post"]
                        ):
                            fee = design.get("coincident_cost", fee)
                        loss.append(fee * distance(axis - wall, maxlen))
    areas = defaultdict(list)
    intervals = [[], []]
    for a, b in rect.items():
        k = a[0]
        widths = []
        for j in (0, 1):
            old = cells[a][j + 2] - cells[a][j]
            w = var(max(1, old - 2 * delta), old + 2 * delta, "space")
            model.add(w == b[j + 2] - b[j])
            intervals[j].append(model.new_interval_var(b[j], w, b[j + 2], "footprint"))
            widths.append(w)
            if k in brief["graph"]:
                model.add(w >= round(0.24 * unit))
                if design:
                    gap = var(0, reach, "width shortfall")
                    model.add(w + gap >= reach)
                    loss.append((1300 if k in served else 120) * gap)
                    if design.get("clearance_trial") and (k in served or design.get("check_all")):
                        model.add(gap == 0)
        w, h = widths
        if k not in brief["graph"]:
            model.add(10 * w <= 27 * h)
            model.add(10 * h <= 27 * w)
            if design and "furnishing" in design and brief["rooms"][k]["kind"] == "consultation":
                # Reward a usable shorter side for the proposed treatment
                # equipment, without setting a room size or an orientation.
                target = round(design["furnishing"] / study_step)
                deficiency = var(0, target, "treatment depth")
                model.add(deficiency >= target - w)
                model.add(deficiency >= target - h)
                loss.append(2000 * deficiency)
                if "short_side" in design:
                    model.add(w >= round(design["short_side"] / study_step))
                    model.add(h >= round(design["short_side"] / study_step))
        area = var(1, x1 * y1, "area")
        model.add_multiplication_equality(area, widths)
        areas[k].append(area)
        # Keep posts out of enclosed rooms and narrow connector pieces.
        if k not in brief["graph"] or min(cells[a][2] - cells[a][0], cells[a][3] - cells[a][1]) < unit:
            for x, y in product(axes[0][1:-1], axes[1][1:-1]):
                if any(
                    z.proto.domain[0] > cells[a][j + 2] + delta or z.proto.domain[1] < cells[a][j] - delta
                    for j, z in enumerate((x, y))
                ):
                    continue
                separate(model, [x <= b[0], x >= b[2], y <= b[1], y >= b[3]])
    floor_area = x1 * y1
    for site in base.get("exterior", []):
        edge = [round(v * S) for v in site]
        floor_area -= (edge[2] - edge[0]) * (edge[3] - edge[1])
        for j in (0, 1):
            intervals[j].append(model.new_fixed_size_interval_var(edge[j], edge[j + 2] - edge[j], "site"))
    model.add_no_overlap_2d(*intervals)
    model.add(sum(sum(pieces) for pieces in areas.values()) == floor_area)
    worst = var(0, 100 * x1 * y1, "largest relative residual") if reopen or design else None
    for k, v in areas.items():
        target = round(aim[k] * S * S)
        # Equal emphasis on area-share error and smaller clinical rooms.
        residual = distance(sum(v) - target, x1 * y1)
        loss.append(max(1, round(16000 / target)) * residual)
        if (reopen or design) and (k in brief["interfaces"] or (design and k not in served)):
            model.add(1000 * residual <= worst * target)
    if reopen or design:
        loss.append(240 * worst)
        if design and "goal" in design:
            # Optional tighter area study, in thousandths of the target.
            model.add(worst <= design["goal"])
    # Preserve navigable joins between parts of one space.
    for k, rr in base["parts"].items():
        for a, b, j, l in ports[k, k]:
            for t, q in ((a, b), (b, a)):
                model.add(rect[t][3 - j] - rect[q][1 - j] >= min(l, round(0.24 * unit)))
                if design and (k in served or design.get("check_all")):
                    short = var(0, reach, "turn")
                    model.add(rect[t][3 - j] - rect[q][1 - j] + short >= reach)
                    loss.append(1300 * short)
                    if design.get("clearance_trial"):
                        model.add(short == 0)
    # Place openings on actual shared intervals including setbacks. Keep
    # clearance to all posts, also when a grid line shifts with the rooms.
    openings = []

    def port(a, b, mode, choices):
        width = round(
            unit
            * dict(
                public=0.30,
                patient=0.16,
                pending=0.15,
                staff=0.15,
                controlled=0.16,
                counter=0.38,
                office=0.31,
                main=0.47,
            ).get(mode, 0.16)
        )
        pad = (width + 1) // 2 + 3
        minimum = pad
        if design:
            width = access_size(brief, a, mode, design, width, study_step)
            pad = (width + 1) // 2 + 3
            minimum = pad
            if mode == "main":
                # The inlet serves concurrent downstream flows. Choose its clear
                # span within a real bay; keep the apron free of interior posts.
                low = round(
                    max(design["public_clear"], width * study_step - design["room_clear"])
                    / study_step
                    / 2
                )
                half = var(low, width, "inlet half")
                loss.append(2000 * distance(half * 2 - width, maxlen))
                width = 2 * half
                minimum = low + 3
                pad = half + 3
        flags = []
        for r, t, j, l in choices:
            if l + (2 * delta if design else 0) < 2 * minimum:
                continue
            wall = rect[r][j + 2] if t else rect[r][j]
            axis = j % 2
            centre = var(0, plate[3 - axis], "centre")
            flag = model.new_bool_var("open")
            flags.append(flag)
            if design and mode == "office" and design.get("return_face") is not None:
                if j != design["return_face"]:
                    loss.append(100000 * flag)
            if reopen and t:
                model.add(wall == rect[t][j]).only_enforce_if(flag)
            for v in [r, t] if t else [r]:
                model.add(centre >= rect[v][1 - axis] + pad).only_enforce_if(flag)
                model.add(centre <= rect[v][3 - axis] - pad).only_enforce_if(flag)
            if mode == "service":
                for chosen, i, h, kind, normal, line, middle, w0, _, _ in openings:
                    if i == a and h == b and kind == "counter" and normal == axis:
                        apart = var(0, maxlen, "window to service door")
                        model.add_abs_equality(apart, centre - middle)
                        model.add(apart >= pad + (w0 + 1) // 2 + 3).only_enforce_if([chosen, flag])
            if finish and mode == "main":
                # Match the clear arrival space between neighbouring posts.
                spans = []
                for lo, hi in zip(axes[1 - axis], axes[1 - axis][1:]):
                    here = model.new_bool_var("receiving bay")
                    model.add(centre >= lo).only_enforce_if(here)
                    model.add(centre <= hi).only_enforce_if(here)
                    spans.append(here)
                    offset = var(0, 2 * maxlen, "arrival offset")
                    model.add(offset >= 2 * centre - lo - hi).only_enforce_if(here)
                    model.add(offset >= lo + hi - 2 * centre).only_enforce_if(here)
                    loss.append(80 * offset)
                model.add(sum(spans) == flag)
            if design and mode == "public" and b in design.get("directed", []):
                # A public link should lead towards the rooms it serves.
                # Measure access from a representative interior point on the
                # distribution floor, keeping the exact route for final review.
                destination = round(design["directed"][b][1 - axis] * S)
                pull = distance(centre - destination, maxlen)
                active = var(0, maxlen, "direct approach")
                model.add(active == pull).only_enforce_if(flag)
                model.add(active == 0).only_enforce_if(~flag)
                loss.append(50 * active)
            if mode in ("main", "office", "public", "counter"):
                pull = var(0, maxlen * 2, "frontage")
                model.add_abs_equality(pull, 2 * centre - rect[r][1 - axis] - rect[r][3 - axis])
                term = var(0, maxlen * 2, "active error")
                model.add(term == pull).only_enforce_if(flag)
                model.add(term == 0).only_enforce_if(~flag)
                loss.append((15 if mode == "main" else 3) * term)
            for post in product(*axes):
                z = post[axis]
                u1 = post[1 - axis]
                if design:

                    def limits(v):
                        return (v, v) if isinstance(v, int) else (v.proto.domain[0], v.proto.domain[1])

                    lo, hi = limits(wall)
                    left, right = limits(z)
                    if right <= lo - 7 or left >= hi + 7:
                        continue
                    xl, xr = limits(u1)
                    a0, _ = limits(rect[r][1 - axis])
                    _, a1 = limits(rect[r][3 - axis])
                    if xr < a0 - 2 or xl > a1 + 2:
                        continue
                separate(
                    model,
                    [wall - z >= 7, z - wall >= 7, centre - u1 >= pad + 2, u1 - centre >= pad + 2],
                    flag,
                )
            openings.append((flag, a, b, mode, axis, wall, centre, width, r, t))
        model.add_exactly_one(flags)

    for a, b, mode in linked(brief):
        port(a, b, mode, ports[a, b])
    for a, face in brief["entrance"].items():
        options = []
        for (key, i), l in exposed.items():
            if key[0] == a and cells[key][i] == plate[i] and (face == "exterior" or i == 1):
                options.append((key, None, i, l))
        port(a, None, "main" if brief["roles"][a] == "patient" else "office", options)
    model.minimize(sum(loss))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = budget
    solver.parameters.linearization_level = design.get("linearization", 2) if design else 2
    status = solver.solve(model)
    if status == cp.MODEL_INVALID:
        raise ValueError(model.validate())
    report = dict(
        status=solver.status_name(status), budget=budget, spent=solver.response_proto.deterministic_time
    )
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return report
    val = solver.value
    parts = {
        k: [[val(z) / S for z in rect[k, n]] for n in range(len(rr))] for k, rr in base["parts"].items()
    }
    grid = [[val(z) / S for z in seq] for seq in axes]
    doors = []
    for flag, a, b, mode, j, wall, centre, width, r, t in openings:
        if val(flag):
            coords = [val(wall) / S, val(centre) / S]
            doors.append(
                dict(
                    a=a,
                    b=b,
                    mode=mode,
                    axis=j,
                    point=coords[::-1] if j else coords,
                    width=val(width) / S,
                    pair=[r, t],
                )
            )
    return report | dict(
        parts=parts,
        grid=grid,
        doors=doors,
        plate=[v / S for v in plate],
        exterior=[[round(v * S) / S for v in r] for r in base.get("exterior", [])],
        loss=solver.objective_value,
    )
