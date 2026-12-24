"""Refine wall partitions concurrently while keeping every agreed group perimeter."""

from concurrent.futures import ThreadPoolExecutor
from math import ceil
from time import perf_counter
from shapely import box, union_all
from ortools.sat.python import cp_model as cp
from .form_lines import spans, bands, edges, sweep
from .layer_patch import schedule
from .validation import fingerprint, measure
from .concept_grid import review_with_grid
from .traffic import OPENINGS


def shell(boxes):
    return union_all([box(*b) for b in boxes.values()])


def partition(keys, old, graph, sizes, grid, profile, seed):
    """Orthogonal line arrangement. External runs and interface clearances are immutable."""
    src = {k: old[k] for k in keys}
    r = spans(src)
    face, _ = edges(r)
    model = cp.CpModel()
    cells = {k: list(v) for k, v in r.items()}
    costs = []

    def penalty(expr, weight):
        diff = model.new_int_var(0, 10000000, "deviation")
        model.add_abs_equality(diff, expr)
        costs.append(weight * diff)

    lines = 0
    for j in (0, 1):
        fixed = {r[k][d] for k, d in face if d % 2 == j}
        axis = sorted({v for b in r.values() for v in b[j::2]})
        levels = {}
        for u in axis:
            if u in fixed:
                levels[u] = u
            else:
                lines += 1
                q = levels[u] = model.new_int_var(axis[0], axis[-1], "partition")
                model.add_hint(q, u)
                penalty(q - u, 4)
                penalty(q - min([round(10 * v) for v in grid[j]], key=lambda z: abs(z - u)), 6)
        for u, v in zip(axis, axis[1:]):
            model.add(levels[v] > levels[u])
        for k, b in r.items():
            for d in (j, j + 2):
                cells[k][d] = levels[b[d]]
    if not lines:
        return dict(status="fixed envelope", lines=0, boxes=src)
    for k, b in cells.items():
        sp = sizes[k]
        x, y = [b[j + 2] - b[j] - 2 for j in (0, 1)]
        for u, v in ((x, y), (y, x)):
            model.add(u >= ceil(sp["short"] * 10 - 1e-7))
            model.add(100 * u <= round(100 * sp.get("aspect", 2.35)) * v)
        minimum = ceil(100 * sp["area"] - 1e-6)
        reserve = min(24, max(0, (r[k][2] - r[k][0] - 2) * (r[k][3] - r[k][1] - 2) - minimum))
        area = model.new_int_var(minimum + reserve, int(100 * sp["cap"]), "area")
        model.add_multiplication_equality(area, [x, y])
        if "name" in sp:
            name = sp["name"]
            penalty(
                area - round(100 * sp.get("programme_target", sp["area"])),
                4 if name in ("调剂", "药库", "护士站", "配液") else 1,
            )
            if "诊室" in name:
                ratio = round(profile["consult"][2] * 100)
                dev = model.new_int_var(0, 1000000, "aspect")
                model.add(dev >= 100 * x - ratio * y)
                model.add(dev >= 100 * y - ratio * x)
                costs.append(2 * dev)
    all_cells = spans(old)
    for e in graph["relations"]:
        if e["type"] not in OPENINGS or e["type"] == "interface" or e["level"] != "must":
            continue
        a, b = e["a"], e["b"]
        if a not in r and b not in r:
            continue
        x, y = all_cells[a], all_cells[b]
        t = 1 if x[0] == y[2] or x[2] == y[0] else 0
        lo = max(x[t], y[t])
        hi = min(x[t + 2], y[t + 2])
        clearance = 2 * ceil(e.get("width", 1.8 if e["type"] == "open" else 1.1) * 5 + 2.4)
        if a in r and b in r:
            for u, v in ((a, b), (b, a)):
                model.add(cells[u][t + 2] >= cells[v][t] + clearance)
        else:
            # Reserve a common interval on both sides so neighbouring workers
            # cannot move separate ends past each other.
            q = cells[a if a in r else b]
            mid = (lo + hi) // 2
            model.add(q[t] <= mid - clearance // 2)
            model.add(q[t + 2] >= mid + clearance // 2)
    model.minimize(sum(costs))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = 0.13
    result = solver.solve(model)
    if result == cp.MODEL_INVALID:
        raise ValueError(model.validate())
    candidate = src
    if result in (cp.FEASIBLE, cp.OPTIMAL):
        candidate = {k: [solver.value(v) / 10 for v in b] for k, b in cells.items()}
        if not shell(candidate).equals(shell(src)):
            raise ValueError("changed envelope")
    return dict(status=solver.status_name(result), lines=lines, boxes=candidate)


def refine(original, d, ctl, *, prior, profile, axes, radius, budget):
    """Opt-in local variant of the Layout solver. Never select or write a floor."""
    start = perf_counter()
    g = d["graph"]
    p = d["effective"]
    sizes = d["sizes"]
    plan = prior["plan"]
    old = prior["intent"]
    if g != old["graph"]:
        raise ValueError("different room graph variant, excluded from replay")
    if old["concept"] != d["concept"] or old["internal"] != d["internal"]:
        raise ValueError("inconsistent organization")
    if measure(original, old, plan)["errors"]:
        raise ValueError("invalid starting floor")
    shape = shell(plan["boxes"])
    c = dict(
        radius=radius,
        budget=budget,
        seed=ctl["seed"],
        pitch=plan["reference_pitch"],
        shell_dm2=round((shape.buffer(0.16, join_style="mitre").area - shape.area) * 100),
    )
    if c["pitch"] != ctl["pitch"]:
        raise ValueError("pitch mismatch")
    intent = dict(
        version=g["version"],
        graph=g,
        sizes=sizes,
        concept=d["concept"],
        internal=d["internal"],
        area_policy=d["area_policy"],
    )
    event = dict(turn=0, position=dict(status="UNKNOWN"), errors=[], gaps=[])
    trace = dict(
        version="joint-form/1",
        coarse=dict(status="UNKNOWN"),
        source=fingerprint(plan),
        control=c,
        events=[event],
        history=[],
        validation=[],
    )

    def stop(errors, **kw):
        event["errors"] = errors
        return dict(seconds=round(perf_counter() - start, 4), search=trace, errors=errors, **kw)

    pos = dict(boxes=plan["boxes"], gates=schedule(plan))
    for axis in axes:
        row = sweep(p, intent | dict(gates=old["gates"]), pos, int(axis), profile, c)
        trace["history"].append(row)
        event["position"] = trace["coarse"] = dict(status=row["status"])
        if "position" not in row:
            return stop(["form " + row["status"]])
        pos = row["position"]

    def verify(q, stage):
        out = review_with_grid(p, g, sizes, q, c["pitch"], c["seed"])
        if not out["errors"]:
            out["check"] = measure(original, intent, out["plan"])
            out["errors"] = out["check"]["errors"]
        trace["validation"].append(
            dict(stage=stage, errors=out["errors"], grids=out.get("grids", []), gaps=out.get("gaps", []))
        )
        return out

    base = verify(pos, "massing")
    if base["errors"]:
        event["gaps"] = base.get("gaps", [])
        return stop(base["errors"])
    from .form_front import flank

    for gate in g["relations"]:
        if gate["type"] != "interface" or gate["b"] != "@staff":
            continue
        suggestion = flank(original, g, pos, gate)
        if not suggestion:
            continue
        new, report = suggestion
        trace["flank"] = report
        # The rest of the building is pinned. If the revised access fails
        # post or approach review we retain the validated group arrangement.
        attempt = verify(new, "flank")
        report["accepted"] = not attempt["errors"]
        if report["accepted"]:
            pos, base = new, attempt
    # A recessed outdoor approach should read between occupied wings. Test one
    # local alignment against the structural bay, never assign a courtyard.
    gate = next(e for e in g["relations"] if e["type"] == "interface" and e["b"] == "@main")
    u, f = pos["gates"][gate["id"]]
    j = 1 - f % 2
    pitch = c["pitch"]
    station = pos["boxes"][gate["a"]][f]
    side = 1 if f < 2 else -1
    near = {
        k
        for k, r in pos["boxes"].items()
        if (station - r[f]) * side > 0 and r[j] < u + 2 * pitch and r[j + 2] > u - 2 * pitch
    }
    deep = [pos["boxes"][k] for k in near if (station - pos["boxes"][k][f]) * side > 2 * pitch + 1e-6]
    if any(r[j + 2] <= u for r in deep) and any(r[j] >= u for r in deep):
        active = set(near)
        for keys in bands(g).values():
            if near.intersection(keys):
                active.update(keys)
        line = sweep(
            p, intent | dict(gates=old["gates"]), pos, j, profile, c | dict(entry_study=True), active=active
        )
        trace["entry"] = line | dict(active=sorted(active), accepted=False)
        if "position" in line:
            trial = verify(line["position"], "entry")
            if not trial["errors"]:
                pos, base = line["position"], trial
                trace["entry"]["accepted"] = True
    from .form_front import return_wall

    trace["service_ends"] = []
    for gate in g["relations"]:
        if gate["type"] != "interface" or gate["b"] not in ("@logistics", "@waste"):
            continue
        changed_end = return_wall(g, pos, gate)
        if not changed_end:
            continue
        trial = verify(changed_end, gate["id"])
        trace["service_ends"].append(
            dict(
                gate=gate["id"],
                accepted=not trial["errors"],
                changes={k: b for k, b in changed_end["boxes"].items() if b != pos["boxes"][k]},
            )
        )
        if not trial["errors"]:
            pos, base = changed_end, trial
    units = bands(g)
    trace["workers"] = min(4, len(units))
    with ThreadPoolExecutor(max_workers=trace["workers"]) as pool:
        tasks = {
            unit: pool.submit(partition, keys, pos["boxes"], g, sizes, base["plan"]["grid"], profile, c["seed"])
            for unit, keys in units.items()
        }
        trace["units"] = records = {u: job.result() for u, job in tasks.items()}
    proposed = dict(pos["boxes"])
    changed = []
    for u, rec in records.items():
        rec["changed"] = [k for k, b in rec["boxes"].items() if b != proposed[k]]
        if rec["changed"]:
            changed.append(u)
            proposed.update(rec["boxes"])
    row = verify(pos | dict(boxes=proposed), "rooms") if changed else base
    accepted = changed
    if row["errors"]:
        # Bisect the failed edits; no other groups need to be redesigned.
        row = base
        accepted = []

        def merge(batch):
            nonlocal row
            if not batch:
                return
            q = dict(row["plan"]["boxes"])
            for u in batch:
                q.update(records[u]["boxes"])
            attempt = verify(pos | dict(boxes=q), batch)
            if not attempt["errors"]:
                accepted.extend(batch)
                row = attempt
            elif len(batch) > 1:
                mid = len(batch) // 2
                merge(batch[:mid])
                merge(batch[mid:])

        mid = len(changed) // 2
        merge(changed[:mid])
        if len(changed) > 1:
            merge(changed[mid:])
    trace["accepted"] = accepted
    trace["retained"] = [k for k in changed if k not in accepted]
    return stop([], intent=intent, plan=row["plan"], check=row["check"])
