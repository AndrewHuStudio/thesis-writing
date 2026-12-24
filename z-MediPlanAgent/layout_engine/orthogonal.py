"""Constraint embedding on a decimetre grid. No project, agent or archive state."""

from math import ceil, floor
from time import perf_counter
from itertools import combinations
import networkx as nx
from ortools.sat.python import cp_model as cp
from .traffic import OPENINGS, validate_graph
from .traffic_review import review

FACES = "WSEN"


def failure(status, related, **info):
    return dict(status=status, related=related, minimum_change=None, **info)


def separate(m, expressions, active=None):
    choices = []
    for expr in expressions:
        flag = m.new_bool_var("")
        m.add(expr).only_enforce_if(flag)
        choices.append(flag)
    if active is not None:
        choices.append(active.Not())
    m.add_bool_or(choices)


def dimensions(m, key, spec, w, h):
    # Net wall faces, 0.10 m on each side, with column deductions checked after solving.
    short = ceil(spec["short"] * 10 - 1e-7) + 2
    m.add(w >= short)
    m.add(h >= short)
    ratio = round(100 * spec.get("aspect", 2.35))
    for a, b in [(w, h), (h, w)]:
        m.add((a - 2) * 100 <= (b - 2) * ratio)
    low = ceil(spec["area"] * 100 - 1e-7)
    high = floor(spec["cap"] * 100 + 1e-7)
    net = m.new_int_var(low, high, "net/" + key)
    m.add_multiplication_equality(net, [w - 2, h - 2])
    return net - low


def split_spaces(g, rooms):
    specs = {}
    pieces = {}
    joins = []
    for key, s in rooms.items():
        n = s.get("parts", 1)
        if n < 1 or (n > 1 and g["nodes"][key]["kind"] != "traffic"):
            raise ValueError(key + " invalid parts")
        parts = pieces[key] = [key] + [f"{key}#{i}" for i in range(1, n)]
        for part in parts:
            if part in specs:
                raise ValueError(part + " duplicate part")
            specs[part] = s if n == 1 else s | dict(area=s["area"] / n, cap=s["cap"] / n)
        for i, (a, b) in enumerate(zip(parts, parts[1:])):
            joins.append(
                dict(id=f"join/{key}/{i}", a=a, b=b, type="seam", level="must", width=s["short"])
            )
    return specs, pieces, joins


def contact(m, e, boxes, pieces, extent, site, columns, enabled):
    # Select both physical face and connected component. Door centre slides over the overlap.
    a, b, typ = e["a"], e["b"], e["type"]
    choices = []
    width = ceil(10 * e.get("width", 1.8 if typ == "open" else 1.1))
    margin = ceil(width / 2) + (1 if typ == "seam" else 3)
    centre = m.new_int_var(0, max(extent), "centre/" + e["id"])
    for u in pieces.get(a, [a]):
        for v in pieces.get(b, [b]):
            A = boxes[u]
            B = boxes.get(v)
            for face in e.get("face", FACES):
                i = FACES.index(face)
                k = i % 2
                j = 1 - k
                limit = A[i]
                aligned = B[(i + 2) % 4] if B is not None else (extent[k] if i >= 2 else 0)
                q = m.new_bool_var(f"{u}:{face}:{v}")
                choices.append((q, u, v, i))
                if not (site.get("envelope") and typ == "interface" and i >= 2):
                    m.add(limit == aligned).only_enforce_if(q)
                for rect in (A, B):
                    if rect is None:
                        continue
                    m.add(centre >= rect[j] + margin).only_enforce_if(q)
                    m.add(centre <= rect[j + 2] - margin).only_enforce_if(q)
                if typ == "interface" and b in site.get("ports", {}):
                    interval = site["ports"][b].get(face)
                    if not interval:
                        m.add(q == 0)
                    else:
                        m.add(centre >= ceil(10 * interval[0] + width / 2)).only_enforce_if(q)
                        m.add(centre <= floor(10 * interval[1] - width / 2)).only_enforce_if(q)
                if typ in OPENINGS:
                    for pt in columns:
                        d = ceil(width / 2 + 2.6)
                        separate(
                            m,
                            [
                                limit <= pt[k] - 7,
                                limit >= pt[k] + 7,
                                centre <= pt[j] - d,
                                centre >= pt[j] + d,
                            ],
                            q,
                        )
    m.add(sum(t[0] for t in choices) == enabled)
    return choices, centre, width


def fill_cycle(m, boxes, cycle):
    # Triangulations of this loop only. Each triangle of touching axis-aligned
    # rectangles has a common point, so this fill cannot surround a void.
    def split(chain, enabled):
        if len(chain) <= 3:
            return
        choices = []
        for j in range(1, len(chain) - 1):
            q = m.new_bool_var("fill")
            choices.append(q)
            for span in (chain[: j + 1], chain[j:]):
                if len(span) < 3:
                    continue
                a, b = boxes[span[0]], boxes[span[-1]]
                for k in (0, 1):
                    m.add(a[k] <= b[k + 2]).only_enforce_if(q)
                    m.add(b[k] <= a[k + 2]).only_enforce_if(q)
                split(span, q)
        m.add(sum(choices) == enabled)

    split(cycle, 1)


def close_cycle(m, boxes, cycle):
    # A compact fill of a contact cycle needs chords, or other cells inside it.
    # Search the chord case as a refinement only after an actual unassigned void.
    # Every missing contact can instead break the cycle. Never change any door.
    options = []
    for i, j in combinations(range(len(cycle)), 2):
        a, b = boxes[cycle[i]], boxes[cycle[j]]
        gaps = [x[k] - y[k + 2] for x, y in ((a, b), (b, a)) for k in (0, 1)]
        if j - i in (1, len(cycle) - 1):
            for gap in gaps:
                q = m.new_bool_var("release")
                m.add(gap >= 1).only_enforce_if(q)
                options.append(q)
        else:
            q = m.new_bool_var("chord")
            for gap in gaps:
                m.add(gap <= 0).only_enforce_if(q)
            options.append(q)
    m.add_bool_or(options)


def refine_voids(m, boxes, plan):
    from shapely import box

    shapes = {k: box(*v) for k, v in plan["boxes"].items()}
    graph = nx.Graph()
    graph.add_edges_from((a, b) for a, b in combinations(shapes, 2) if shapes[a].intersects(shapes[b]))
    from .boundaries import cavities
    from shapely import union_all

    gaps = list(cavities(union_all(list(shapes.values()))))
    cuts = [
        cycle
        for cycle in nx.chordless_cycles(graph)
        if len(cycle) >= 4
        and any(any(shapes[k].intersection(gap.boundary).length > 0 for k in cycle) for gap in gaps)
    ]
    for cycle in cuts:
        close_cycle(m, boxes, cycle)
    return cuts


def cover(m, boxes, spans, extent):
    # Sweep horizontal sections. At each interior event the widths appearing
    # and disappearing must balance. Nonoverlap then implies exact coverage.
    for axis in (0, 1):
        j = 1 - axis
        events = [(0, -spans[j]), (spans[axis], spans[j])]
        for r in boxes.values():
            width = r[j + 2] - r[j]
            events.extend([(r[axis], width), (r[axis + 2], -width)])
        for i, (level, w) in enumerate(events):
            flows = [w]
            for k, (other, size) in enumerate(events):
                if k == i:
                    continue
                q = m.new_bool_var("same_level")
                m.add(other == level).only_enforce_if(q)
                m.add(other != level).only_enforce_if(q.Not())
                z = m.new_int_var(-extent[j], extent[j], "flow")
                m.add(z == size).only_enforce_if(q)
                m.add(z == 0).only_enforce_if(q.Not())
                flows.append(z)
            m.add(sum(flows) == 0)


def model(g, rooms, site):
    m = cp.CpModel()
    extent = [round(10 * v) for v in site["size"]]
    columns = [[round(10 * x) for x in pt] for pt in site.get("columns", [])]
    specs, pieces, joins = split_spaces(g, rooms)
    boxes = {}
    intervals = [[], []]
    residual = []
    targets = {}
    for key, spec in specs.items():
        coords = []
        lengths = []
        for j, limit in enumerate(extent):
            x, w, r = [m.new_int_var(0, limit, key + t) for t in "xwr"]
            intervals[j].append(m.new_interval_var(x, w, r, key))
            coords.append((x, r))
            lengths.append(w)
        boxes[key] = [coords[0][0], coords[1][0], coords[0][1], coords[1][1]]
        residual.append(dimensions(m, key, spec, *lengths))
        if "programme_target" in spec:
            target = round(100 * spec["programme_target"])
            offset = m.new_int_var(0, ceil(100 * spec["cap"]), "programme-deviation")
            m.add_abs_equality(offset, residual[-1] + ceil(100 * spec["area"] - 1e-7) - target)
            targets[len(residual) - 1] = offset
        deductions = []
        for pt in columns:
            # No column centre inside a clear room. Columns can sit on its perimeter.
            l, b, r, t = boxes[key]
            separate(m, [l >= pt[0], r <= pt[0], b >= pt[1], t <= pt[1]])
            # On the 100 mm grid, an on-axis perimeter post takes at most
            # (180-100)*360 mm². Charge only if the post touches this rectangle.
            hit = m.new_bool_var("post")
            separate(m, [l > pt[0], r < pt[0], b > pt[1], t < pt[1]], hit.Not())
            deductions.append(hit)
        if deductions:
            m.add(residual[-1] * 100 >= 288 * sum(deductions))
    for key, rect in site.get("holes", {}).items():
        boxes[key] = [round(10 * x) for x in rect]
        for j in range(2):
            x = boxes[key][j]
            intervals[j].append(m.new_fixed_size_interval_var(x, boxes[key][j + 2] - x, key))
    m.add_no_overlap_2d(*intervals)
    # Avoid deep exterior slits narrower than the project's diagnostic throat.
    for a, b in combinations(specs, 2):
        A, B = boxes[a], boxes[b]
        for j in (0, 1):
            i = 1 - j
            for x, y in ((A, B), (B, A)):
                gap = y[j] - x[j + 2]
                separate(m, [gap <= 0, gap >= 12, x[i] >= y[i + 2], y[i] >= x[i + 2]])
    contacts = []
    preferences = []
    for e in g["relations"] + joins:
        typ = e["type"]
        if typ not in OPENINGS | {"seam", "wall", "court", "exterior", "no_wall", "near"}:
            continue
        required = e["level"] == "must"
        active = 1 if required else m.new_bool_var(e["id"])
        if not required:
            preferences.append(1 - active)
        if typ in {"no_wall", "near"}:
            for a in pieces[e["a"]]:
                for b in pieces[e["b"]]:
                    A, B = boxes[a], boxes[b]
                    if typ == "no_wall":
                        separate(
                            m,
                            [A[i + 2] + 1 <= B[i] for i in range(2)]
                            + [B[i + 2] + 1 <= A[i] for i in range(2)],
                            None if required else active,
                        )
                    else:
                        for i in range(2):
                            d = floor(e["limit"] * 20)
                            m.add_linear_constraint(
                                A[i] + A[i + 2] - B[i] - B[i + 2], -d, d
                            ).only_enforce_if(active)
            continue
        contacts.append((e, *contact(m, e, boxes, pieces, extent, site, columns, active)))
    for first, second in combinations(contacts, 2):
        a, _, u, w = first
        b, _, v, d = second
        if a["type"] not in OPENINGS or b["type"] not in OPENINGS:
            continue
        if {a["a"], a["b"]} == {b["a"], b["b"]} or (
            a["type"] == b["type"] == "interface"
            and a["a"] == b["a"]
            and a.get("face")
            and a.get("face") == b.get("face")
        ):
            gap = ceil((w + d) / 2) + 2
            separate(m, [u >= v + gap, v >= u + gap])
    spans = []
    for j, bound in enumerate(extent):
        lo, hi = [m.new_int_var(0, bound, "") for _ in range(2)]
        m.add_min_equality(lo, [boxes[k][j] for k in specs])
        m.add_max_equality(hi, [boxes[k][j + 2] for k in specs])
        spans.append(hi - lo)
    if site.get("envelope"):
        # A boundary offer, not a requirement to fill the rectangle.
        for j in (0, 1):
            m.add(spans[j] <= extent[j])
            for k in specs:
                m.add(boxes[k][j + 2] <= spans[j])
        receivers = {}
        for e, choices, _, _ in contacts:
            if e["type"] != "interface":
                continue
            if "face" in e:
                i = FACES.index(e["face"])
                if i >= 2:
                    m.add(boxes[e["a"]][i] == spans[i - 2])
                continue
            # Different ports to the same receiving wall must agree on its side.
            if e["b"] not in receivers:
                receivers[e["b"]] = m.new_int_var(0, 3, "face/" + e["b"])
            for flag, u, _, i in choices:
                if i >= 2:
                    m.add(boxes[u][i] == spans[i - 2]).only_enforce_if(flag)
                m.add(receivers[e["b"]] == i).only_enforce_if(flag)
    if site.get("cover"):
        cover(m, boxes, spans, extent)
    m.minimize(
        sum(targets.get(i, x) for i, x in enumerate(residual))
        + sum(spans)
        + sum(preferences) * (sum(extent) + sum(ceil(s["cap"] * 100) for s in specs.values()))
    )
    return m, boxes, pieces, contacts


def unpack(solver, boxes, pieces, contacts, site):
    val = solver.value
    rects = {k: [val(x) / 10 for x in r] for k, r in boxes.items() if k not in site.get("holes", {})}
    doors = []
    assignment = []
    for e, choices, centre, width in contacts:
        for q, u, v, i in choices:
            if not val(q):
                continue
            assignment.append(q)
            if e["type"] not in OPENINGS:
                continue
            point = [val(centre) / 10] * 2
            point[i % 2] = rects[u][i]
            doors.append(
                dict(
                    id=e["id"],
                    a=e["a"],
                    b=e["b"],
                    kind=e["type"],
                    roles=e["roles"][:],
                    point=point,
                    axis=i % 2,
                    width=width / 10,
                )
            )
    return (
        dict(
            version="orthogonal/1",
            boxes=rects,
            parts=pieces,
            doors=doors,
            columns=site.get("columns", []),
        ),
        assignment,
    )


def embed(g, rooms, site, *, budget=0.6, seed=0, attempts=3):
    start = perf_counter()
    try:
        validate_graph(g)
        expected = {k for k, v in g["nodes"].items() if v["kind"] != "court"}
        if expected != set(rooms):
            raise ValueError(f"room set {expected^rooms.keys()}")
        if min(site["size"]) <= 0:
            raise ValueError("boundary")
        for k, s in rooms.items():
            if not 0 < s["area"] <= s["cap"] or s["short"] <= 0:
                raise ValueError("dimensions " + k)
        for k, v in g["nodes"].items():
            if v["kind"] == "court" and k not in site.get("holes", {}):
                raise ValueError("court " + k)
        m, boxes, pieces, contacts = model(g, rooms, site)
    except (KeyError, ValueError) as exc:
        return failure("input_conflict", [str(exc)])
    params = dict(budget=budget, seed=seed, workers=site.get("workers", 1))
    history = []
    related = [dict(id=e["id"], a=e["a"], b=e["b"]) for e in g["relations"] if e["level"] == "must"]
    available = site["size"][0] * site["size"][1] - sum(
        (r - l) * (t - b) for l, b, r, t in site.get("holes", {}).values()
    )
    delta = sum(r["area"] for r in rooms.values()) - available
    if delta > 0:
        return failure("boundary", related, area_deficit=delta)
    for _ in range(attempts):
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = site.get("workers", 1)
        solver.parameters.stop_after_first_solution = site.get("first", False)
        solver.parameters.random_seed = seed
        solver.parameters.max_deterministic_time = budget
        status = solver.solve(m)
        name = solver.status_name(status)
        if status not in (cp.OPTIMAL, cp.FEASIBLE):
            if status == cp.MODEL_INVALID:
                raise RuntimeError(m.validate())
            reason = "model_infeasible" if status == cp.INFEASIBLE else "unknown"
            return failure(
                "finite_exhausted" if history and status == cp.INFEASIBLE else reason,
                related,
                solver=name,
                history=history,
                seconds=perf_counter() - start,
                **params,
            )
        plan, assignment = unpack(solver, boxes, pieces, contacts, site)
        actual = site
        if site.get("envelope"):
            actual = site | dict(size=[max(r[i] for r in plan["boxes"].values()) for i in (2, 3)])
        check = review(g, rooms, actual, plan)
        row = dict(plan=plan, check=check, solver=name)
        if not check["errors"]:
            return dict(
                status="verified", history=history, seconds=perf_counter() - start, **params, **row
            )
        history.append(row)
        if any("unassigned void" in error for error in check["errors"]):
            row["cycles"] = refine_voids(m, boxes, plan)
            if len(history) == 1:
                required = nx.Graph()
                required.add_edges_from(
                    (e["a"], e["b"])
                    for e in g["relations"]
                    if e["type"] in {"door", "wall", "window", "open"}
                    and e["level"] == "must"
                    and all(len(pieces.get(k, [])) == 1 for k in (e["a"], e["b"]))
                )
                for cycle in nx.cycle_basis(required):
                    if 4 <= len(cycle) <= 7:
                        fill_cycle(m, boxes, cycle)
        # Exclude only this exact geometry and these door centres. Preserve other boundary fits.
        values = [x for k in boxes if k not in site.get("holes", {}) for x in boxes[k]] + [
            c for e, _, c, _ in contacts if e["type"] in OPENINGS
        ]
        m.add_forbidden_assignments(values, [[solver.value(x) for x in values]])
    return failure("postcheck", related, history=history, seconds=perf_counter() - start, **params)
