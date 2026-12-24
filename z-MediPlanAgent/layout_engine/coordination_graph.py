"""Place actual contact interfaces on freely located public spaces in a metric parcel."""

from itertools import combinations
from math import ceil
from time import perf_counter
from ortools.sat.python import cp_model as cp
from .orthogonal import FACES, dimensions, contact, separate
from .parcel import Parcel
from .packing import rotate
from .site import domain, approach_face
from .traffic import OPENINGS


def rotations(offer):
    plan = offer["result"]["plan"]
    for turn in range(4):
        for reverse in [False, True]:
            rects = {}
            for k, r in plan["boxes"].items():
                a, b, c, d = rotate([round(v * 10) for v in r], turn)
                rects[k] = (-c, b, -a, d) if reverse else (a, b, c, d)
            base = [min(r[j] for r in rects.values()) for j in (0, 1)]
            cells = {k: [v - base[j % 2] for j, v in enumerate(r)] for k, r in rects.items()}
            faces = {}
            for eid, f in offer["ports"].items():
                i = (FACES.index(f) + turn) % 4
                faces[eid] = (2 - i) % 4 if reverse else i
            yield cells, faces


def reservation_search(m, budget, seed, workers):
    """One deterministic budget. Change the branching guidance, never the plan constraints."""
    if m.has_objective():
        raise ValueError("Reservation search requires a satisfaction model")
    phases = []
    remaining = budget
    for level in (0, None):
        solver = cp.CpSolver()
        params = solver.parameters
        params.num_search_workers = workers
        params.random_seed = seed
        if level == 0:
            params.linearization_level = 0
        params.max_deterministic_time = budget / 4 if level == 0 else remaining
        status = solver.solve(m)
        used = solver.response_proto.deterministic_time
        phases.append(dict(linearization=params.linearization_level, status=solver.status_name(status),
                           limit=params.max_deterministic_time, deterministic=used,
                           branches=solver.num_branches, conflicts=solver.num_conflicts,
                           lp_iterations=solver.response_proto.num_lp_iterations))
        remaining -= used
        if status != cp.UNKNOWN or remaining <= 0:
            break
    return solver, status, phases


def coordinate(
    p,
    g,
    sizes,
    offers,
    *,
    budget=2,
    exact=False,
    seed=0,
    limits=None,
    excluded=(),
    workers=1,
    clearance=0,
    hint=None,
    wide=(),
    retain=None,
    constrain=None,
    reserve_area=True,
    report_time=False,
    reserve_search=False,
    reservation_minima=None,
):
    start = perf_counter()
    m = cp.CpModel()
    parcel = Parcel(domain(p), 0.24)
    X, Y, U, V = [round(x * 10) for x in domain(p).bounds]

    def var(name, lo=min(0, X, Y), hi=max(U, V)):
        return m.new_int_var(lo, hi, name)

    rects = {}
    regions = {}
    intervals = [[], []]

    def reserve(name, r):
        x, y, u, v = r
        parcel.contain(m, r)
        for j in (0, 1):
            w = var("span", 1)
            a, b = var("start"), var("end")
            m.add(a == r[j])
            m.add(b == r[j + 2])
            intervals[j].append(m.new_interval_var(a, w, b, name))

    # In the opt-in commission study account for occupied floor area while choosing
    # units. Offers may be non-rectangular; charge their occupied cells, not envelopes.
    occupied=[]
    public = {k for k, v in g["nodes"].items() if v["group"] in {"public", "back"}}
    for k in sorted(public):
        x, y = var("x"), var("y")
        w, h = var("w", 1), var("h", 1)
        spec = sizes[k]
        slack = dimensions(m, k, spec | dict(area=spec["area"] + 1), w, h)
        if reservation_minima is not None and k in reservation_minima:
            occupied.append(reservation_minima[k])
        elif reservation_minima is not None or ("commission09" in p and offers and reserve_area):
            occupied.append(slack+ceil((spec["area"]+1)*100-1e-7)+2*(w+h)-4)
        regions[k] = rects[k] = [x, y, x + w, y + h]
        reserve(k, rects[k])
    if reservation_minima is not None:
        # Detailed multi-room units may be nonrectangular. Count only the
        # member minima, plus actual singletons and circulation rectangles.
        if offers or set(reservation_minima) - public:
            raise ValueError("reservation minima require mass nodes")
        m.add(sum(occupied) <= round(100 * p["gross"][1]))
    choices = {}
    candidates = {}
    face = {}
    for key, items in sorted(offers.items()):
        options = []
        for i, d in enumerate(items):
            if d["result"]["status"] == "verified":
                options.extend((cells, faces, i) for cells, faces in rotations(d))
        if not options:
            return dict(status="missing_embedding", unit=key)
        candidates[key] = options
        q = choices[key] = var(key, 0, len(options) - 1)

        def select(values):
            if len(set(values)) == 1:
                return values[0]
            out = var(key, min(values), max(values))
            m.add_element(q, values, out)
            return out

        x, y = var("x"), var("y")
        spans = [select([max(r[j] for r in cells.values()) for cells, _, _ in options]) for j in (2, 3)]
        if "commission09" in p and reserve_area:
            occupied.append(select([sum((r[2]-r[0])*(r[3]-r[1]) for r in cells.values())
                                     for cells,_,_ in options]))
        regions[key] = [x, y, x + spans[0], y + spans[1]]
        if limits and key in limits:
            for j, cap in enumerate(limits[key]):
                m.add(spans[j] <= round(10 * cap))
        if not exact:
            reserve(key, regions[key])
        ports = {e["a"] for e in items[0]["graph"]["relations"] if e["type"] == "interface"}
        for k in options[0][0]:
            if not exact and k not in ports:
                continue
            rects[k] = [(x, y)[j % 2] + select([c[k][j] for c, _, _ in options]) for j in range(4)]
            if exact:
                reserve(k, rects[k])
        for eid in options[0][1]:
            face[key, eid] = select([f[eid] for _, f, _ in options])
    m.add_no_overlap_2d(*intervals)
    if not exact:
        for a, b in combinations(regions.values(), 2):
            separate(m, [x[j + 2] <= y[j] for x, y in ((a, b), (b, a)) for j in (0, 1)])
    if clearance:
        for ka, kb in combinations(regions, 2):
            a, b = regions[ka], regions[kb]
            for j in (0, 1):
                i = 1 - j
                for x, y in [(a, b), (b, a)]:
                    gap = y[j] - x[j + 2]
                    width = 76 if (ka, kb, j) in wide or (kb, ka, j) in wide else round(clearance * 10)
                    separate(m, [gap <= 0, gap >= width, x[i] >= y[i + 2], y[i] >= x[i + 2]])
    for key, r in (retain or {}).items():
        for x, v in zip(regions[key], r):
            m.add(x == v)
        if len(r) > 4:
            m.add(choices[key] == r[4])
    if hint:
        for k, r in hint.items():
            for j in (0, 1):
                m.add_hint(regions[k][j], r[j])
            if k in choices:
                m.add_hint(choices[k], r[-1])
    for record in excluded:
        variables = []
        for k in record:
            variables.extend(regions[k])
            if k in choices:
                variables.append(choices[k])
        separate(m, [v != n for v, n in zip(variables, sum(record.values(), []))])
    gates = {}
    for e in g["relations"]:
        a, b = e["a"], e["b"]
        if e["type"] == "interface":
            i = approach_face(p, b[1:])
            if FACES[i] != e.get("face", FACES[i]):
                return dict(status="direction_conflict", relation=e)
            handle = (g["nodes"][a]["group"], e["id"])
            if handle in face:
                m.add(face[handle] == i)
            # Clear exterior approach perpendicular to the road-facing door.
            j = 1 - i % 2
            margin = ceil(e.get("width", 1.1) * 5) + (11 if constrain and b == "@main" else 6)
            u = var("gate")
            m.add(u >= rects[a][j] + margin)
            m.add(u <= rects[a][j + 2] - margin)
            for k, cell in (rects if exact else regions).items():
                if k == a or k == g["nodes"][a]["group"]:
                    continue
                outside = cell[i] >= rects[a][i] if i < 2 else cell[i] <= rects[a][i]
                separate(m, [outside, cell[j + 2] <= u - margin, cell[j] >= u + margin])
            for k, (v, other, _) in gates.items():
                if other == a:
                    from .site import anchors

                    previous = next(link["b"][1:] for link in g["relations"] if link["id"] == k)
                    order = anchors(p)[previous][j] < anchors(p)[b[1:]][j]
                    m.add(u >= v + 40 if order else v >= u + 40)
            gates[e["id"]] = (u, a, i)
            continue
        if a not in public and b not in public and g["nodes"][a]["group"] == g["nodes"][b]["group"]:
            continue
        if e["type"] not in OPENINGS or e["level"] != "must":
            continue
        q, _, _ = contact(m, e, rects, {}, [U, V], {}, [], 1)
        for end in (a, b):
            handle = (g["nodes"][end]["group"], e["id"])
            if handle in face:
                for flag, _, _, i in q:
                    m.add(face[handle] == ((i + 2) % 4 if end == b else i)).only_enforce_if(flag)
    if "commission09" in p:
        from .brief_grid import controls

        controls(m, regions, p, g, gates)
        if offers and reserve_area:
            # Preliminary only. The measured wall shell is still tested independently.
            from .brief_grid import allowance
            allowance(m,occupied,p)
    if constrain is not None:
        constrain(m, regions)
    if reserve_search:
        solver, status, phases = reservation_search(m, budget, seed, workers)
    else:
        solver = cp.CpSolver()
        solver.parameters.max_deterministic_time = budget
        solver.parameters.random_seed = seed
        solver.parameters.num_search_workers = workers
        status = solver.solve(m)
    if status == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    result = dict(
        status=solver.status_name(status),
        budget=budget,
        seed=seed,
        exact=exact,
        workers=workers,
        wide=sorted(wide),
        clearance=clearance,
        seconds=perf_counter() - start,
    )
    if reserve_search:
        result["phases"] = phases
        result["deterministic"] = sum(p["deterministic"] for p in phases)
    elif report_time:
        result["deterministic"] = solver.response_proto.deterministic_time
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return result
    val = solver.value
    record = {
        k: [val(v) for v in r] + ([val(choices[k])] if k in choices else []) for k, r in regions.items()
    }
    placed = {k: [val(v) / 10 for v in r] for k, r in rects.items()}
    for key, q in choices.items():
        cells = candidates[key][val(q)][0]
        for k, r in cells.items():
            placed[k] = [(v + record[key][j % 2]) / 10 for j, v in enumerate(r)]
    return result | dict(
        boxes=placed,
        gates={k: [val(v) / 10, i] for k, (v, _, i) in gates.items()},
        state=record,
        chosen={k: candidates[k][val(v)][2] for k, v in choices.items()},
    )
