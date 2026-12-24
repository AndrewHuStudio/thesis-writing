"""Simultaneously place variable public spaces and service interfaces. No growth order."""

from math import ceil

import networkx as nx
from ortools.sat.python import cp_model as cp
from shapely import Polygon, box, union_all

from .fronts import distinct, options
from .openings import detail, resolve_exterior
from .packing import Conflict
from .public_space import direct_rooms, constrain, primary
from .site import approach_face, domain, validate
from .parcel import Parcel
from .validation import measure


def check_program(p, o):
    validate(p, o)
    hubs = {h["name"]: h for g in o["groups"] for h in g["hubs"]}
    commons = {c["id"]: c for c in o["centres"]}
    fused = set(o.get("integrated", []))
    if not fused <= (hubs.keys() & commons.keys()):
        raise Conflict(
            "name=to requires a declared centre; otherwise point to a real centre",
            *sorted(fused - (hubs.keys() & commons.keys())),
        )
    if (
        len(commons) != len(o["centres"])
        or "FOY" not in commons
        or commons.keys() & (p["rooms"].keys() | (hubs.keys() - fused))
    ):
        raise Conflict(
            "need unique public IDs including FOY. Remove collisions",
            *sorted(commons.keys() & (p["rooms"].keys() | (hubs.keys() - fused))),
        )
    if commons["FOY"]["use"] != "hall":
        raise Conflict("FOY is the arrival hall")
    if set(o["attach"]) != set(hubs) - fused or not set(o["attach"].values()) <= commons.keys():
        raise Conflict("attach each hub to one public node", *hubs)
    g = nx.Graph()
    g.add_nodes_from(commons)
    for a, b in o["links"]:
        if a == b or a not in commons or b not in commons:
            raise Conflict("links must join distinct public IDs", a, b)
        g.add_edge(a, b)
    if not nx.is_connected(g):
        raise Conflict("connect the public nodes", *commons)
    # Pairwise intersections of axis-aligned rectangles have a common point.
    # Four disjoint interiors around it force at least one point-only contact.
    for clique in nx.find_cliques(g):
        if len(clique) >= 4:
            raise Conflict(
                "four centres cannot all have pairwise shared door faces; remove a redundant link",
                *sorted(clique),
            )
    for c in commons.values():
        if c["use"] == "work":
            g.remove_node(c["id"])
    if not nx.is_connected(g):
        raise Conflict("public network depends on restricted link")
    for hub, parent in o["attach"].items():
        if parent not in g:
            from .openings import BACK

            if any(p["rooms"][k]["kind"] not in BACK for k in hubs[hub]["rooms"]):
                raise Conflict(
                    "move to public node, restricted branch cannot serve",
                    hub,
                    *[k for k in hubs[hub]["rooms"] if p["rooms"][k]["kind"] not in BACK],
                )
    if any(k not in hubs and k not in commons for k in [o["staff_at"], o["waste_at"]]):
        raise Conflict("work arrivals reference hub or public ID")
    if o["court_at"] and o["court_at"] not in commons:
        raise Conflict("reserve court at a public node")
    if o["staff"] == o["waste"] and "approaches" in p:
        raise Conflict("distinct work approaches required")
    if "approaches" in p:
        for key in ("staff", "waste", "main"):
            if o[key] not in p["approaches"]["public" if key == "main" else "work"]:
                raise Conflict("wrong approach role", key)
        if set(o["entries"].values()) - set(p["approaches"]["public"]):
            raise Conflict("split needs public approach")
    for k, r in p["rooms"].items():
        if r["kind"] == "hall" and k not in hubs:
            raise Conflict("use waiting as hub", k)
    from .relations import validate_policy

    if o.get("programme"):
        from .public_space import profile, interface_budget

        profile(p, o, "FOY")
        if set(o["architecture"]["directions"]) - commons.keys():
            raise Conflict("direction requires public centre ID")
        if any(k not in hubs.get("FOY", {}).get("rooms", []) for k in o["programme"]["front"]):
            raise Conflict("assign these services directly in unit name=to=FOY", *o["programme"]["front"])
        if "FOY" in fused:
            interface_budget(p, o)
        for k, h in hubs.items():
            if k in fused and commons[k]["use"] == "work":
                from .openings import BACK

                if any(p["rooms"][i]["kind"] not in BACK for i in h["rooms"]):
                    raise Conflict("public room on restricted face", k)
    validate_policy(o, hubs, commons)
    return hubs, commons


def model(p, o, control, variants, *, bundled=False):
    site = Parcel(domain(p))
    x0, y0, x1, y1 = domain(p).bounds
    size = [int((x1 - x0) * 10) - 8, int((y1 - y0) * 10) - 8]
    origin = [round(x0 * 10) + 4, round(y0 * 10) + 4]
    m = cp.CpModel()

    def var(low=0, high=None):
        return m.new_int_var(low, max(size) if high is None else high, "")

    rects, ports, choices = {}, {}, {}
    intervals = [[], []]
    costs = []

    def region(key, span):
        start = [var(0, t) for t in size]
        end = [var(0, t) for t in size]
        for i in range(2):
            intervals[i].append(m.new_interval_var(start[i], span[i], end[i], key))
        rects[key] = start + end
        site.contain(m, rects[key], origin)
        return rects[key]

    staff_faces = {}
    for k, opts in variants.items():
        index = choices[k] = var(0, len(opts) - 1)
        values = [var() for _ in range(6)]
        m.add_allowed_assignments([index, *values], [(j, w, h, *b[k]) for j, (w, h, b) in enumerate(opts)])
        r = region(k, values[:2])
        ports[k] = [r[i % 2] + v for i, v in enumerate(values[2:])]
        for room in o.get("work_doors", {}):
            if room in opts[0][2]:
                offsets = [var() for _ in range(4)]
                m.add_allowed_assignments(
                    [index, *offsets], [(j, *b[room]) for j, (_, _, b) in enumerate(opts)]
                )
                staff_faces[room] = [r[i % 2] + v for i, v in enumerate(offsets)]
        costs.extend(values[:2])

    direct = direct_rooms(p, o, region, m, var, costs)
    staff_faces.update(direct)
    for c in o["centres"]:
        k = c["id"]
        minimum = max(c["area"], p.get("minimum_lobby", 0) if k == "FOY" else 0)
        short = round(10 * control["clearance"]) if c["use"] != "hall" else max(44, ceil(minimum**0.5 * 6))
        dims = [var(short, n) for n in size]
        if bundled and c["use"] != "hall":
            # Keep at least one transverse span near the circulation brief.
            # Release the band with the other frontage restrictions on fallback.
            horizontal = m.new_bool_var("")
            for i, flag in enumerate((horizontal, horizontal.Not())):
                m.add(dims[i] <= ceil(1.5 * short)).only_enforce_if(flag)
        area = var(0, size[0] * size[1])
        m.add_multiplication_equality(area, [t - 2 for t in dims])
        constrain(m, p, o, k, dims, area, costs, extra=0.45 if o.get("programme") else 1)
        if not o.get("programme"):
            surplus = var(0, size[0] * size[1])
            m.add(surplus * 10 >= area - ceil(minimum * 150))
            costs.append(surplus)
        axis = o.get("architecture", {}).get("directions", {}).get(k, control["axes"].get(k))
        if axis:
            i = int(axis == "NS")
            m.add(dims[i] >= dims[1 - i] + 12)
        costs.extend(4 * v for v in dims)
        ports[k] = region(k, dims)
    if o["court_at"]:
        ports["$court"] = region("$court", [round(control["court"] * 10)] * 2)
    if bundled:
        from .service_faces import couple

        couple(m, p, o, direct, ports)

    def touch(a, b, width):
        flags = []
        for side in range(4):
            i = side % 2
            j = 1 - i
            yes = m.new_bool_var("")
            m.add(a[side] == b[(side + 2) % 4]).only_enforce_if(yes)
            m.add(a[j] + width <= b[j + 2]).only_enforce_if(yes)
            m.add(b[j] + width <= a[j + 2]).only_enforce_if(yes)
            flags.append(yes)
        m.add_exactly_one(flags)

    for a, b in o["links"]:
        touch(ports[a], ports[b], 29)
    for a, b in o["attach"].items():
        touch(ports[a], ports[b], 26)
    for group in o["groups"]:
        for hub in group["hubs"]:
            if hub["name"] in o.get("integrated", []):
                for key in hub["rooms"]:
                    wide = p["rooms"][key]["kind"] in ("registration", "pharmacy_counter")
                    touch(direct[key], ports[hub["name"]], 36 if wide else 19)
    for a, b in o["direct"]:
        if a in direct:
            touch(direct[a], direct[b], 18)
    for k, corridor in o.get("work_doors", {}).items():
        touch(staff_faces[k], ports[corridor], 17)
    if o["court_at"]:
        touch(ports["$court"], ports[o["court_at"]], 35)
    # Overall extents and arrival faces remain variables throughout the solve.
    ext = []
    for i in range(4):
        t = var()
        (m.add_min_equality if i < 2 else m.add_max_equality)(t, [r[i] for r in rects.values()])
        ext.append(t)
    costs.extend(6 * (ext[i + 2] - ext[i]) for i in range(2))
    if bundled:
        from .service_faces import reserve_work_arrivals

        reserve_work_arrivals(m, p, o, ports, ext)
    if "architecture" in o:
        for i, j in ((0, 1), (1, 0)):
            m.add(
                100 * (ext[i + 2] - ext[i])
                <= round(o["architecture"]["max_aspect"] * 100) * (ext[j + 2] - ext[j])
            )

    def pull(a, b, weight):
        for i in range(2):
            delta = var(0, 2 * max(size) + max(origin) * 4 + 500)
            m.add_abs_equality(delta, a[i] + a[i + 2] - b[i] - b[i + 2])
            costs.append(weight * delta)

    groups = {g["name"]: g["hubs"][0]["name"] for g in o["groups"]}
    for a, b in o["near"]:
        pull(ports[groups[a]], ports[groups[b]], 1)
    for k, side in control["bias"].items():
        if k not in ports:
            raise Conflict("bias needs hub or public ID", k)
        i = "WSEN".index(side)
        costs.append(4 * (ports[k][i] - ext[i]) * (1 if i < 2 else -1))

    def orient(k, key, weight):
        face = approach_face(p, key)
        inset = (ports[k][face] - ext[face]) * (1 if face < 2 else -1)
        if k == "FOY" and key == o["main"]:
            m.add(inset == 0)
        else:
            costs.append(weight * inset)

    for k, role in [("FOY", "main"), (o["staff_at"], "staff"), (o["waste_at"], "waste")]:
        orient(k, o[role], 2)
    landings = set()
    for service, key in o["entries"].items():
        for g in o["groups"]:
            for h in g["hubs"]:
                if any(
                    p["rooms"][r]["service"] == service and p["rooms"][r]["kind"] == "consultation"
                    for r in h["rooms"]
                ):
                    orient(h["name"], key, 4)
                    if o.get("programme") and key != o["main"]:
                        face = approach_face(p, key)
                        if bundled:
                            m.add(ports[h["name"]][face] == ext[face])
                        else:
                            landings.add(h["name"])
    if not bundled and o.get("programme"):
        from .service_faces import reserve_landing

        for node in sorted(landings):
            reserve_landing(m, ports[node], intervals, size, public=True)
        for node in [o["staff_at"], o["waste_at"]]:
            reserve_landing(m, ports[node], intervals, size)
    m.add_no_overlap_2d(*intervals)
    m.minimize(sum(costs))
    return m, origin, rects, choices


def construct(p, o, variants, origin, values, choices):
    boxes, kinds, names, groups, access = {}, {}, {}, {}, {}

    def put(k, r, kind, name):
        boxes[k] = [round((v + origin[i % 2]) / 10, 4) for i, v in enumerate(r)]
        kinds[k], names[k] = kind, name

    parts = []
    for g in o["groups"]:
        owners = {}
        for h in g["hubs"]:
            k = h["name"]
            if k in o.get("integrated", []):
                for key in h["rooms"]:
                    put(key, values[key], "room", p["rooms"][key]["name"])
                    owners[key] = primary(o, k)
                    groups[key] = g["name"]
                continue
            x, y = values[k][:2]
            local = variants[k][choices[k]][2]
            for key, r in local.items():
                put(
                    key,
                    [v + (x, y)[i % 2] for i, v in enumerate(r)],
                    "public" if key == k else "room",
                    p["rooms"].get(key, {}).get("name", key),
                )
                groups[key] = g["name"]
                if key != k:
                    owners[key] = k
        parts.append(dict(group=g["name"], owners=owners))
        access.update(owners)
    for c in o["centres"]:
        k = c["id"]
        put("$hall" if k == "FOY" else k, values[k], "staff" if c["use"] == "work" else "public", c["title"])
    court = [(v + origin[i % 2]) / 10 for i, v in enumerate(values.get("$court", []))]
    return dict(
        boxes=boxes,
        kinds=kinds,
        names=names,
        groups=groups,
        access=access,
        parts=parts,
        assembly=True,
        skeleton=True,
        court=court,
    )


def refine_voids(p, plan):
    """Return narrow sealed residuals to adjoining faces, only within the original caps."""
    boxes = plan["boxes"]
    shell = union_all([box(*r) for r in boxes.values()])
    if shell.geom_type != "Polygon":
        return False
    for ring in shell.interiors:
        hole = Polygon(ring)
        if plan["court"] and hole.covers(box(*plan["court"])) and hole.area <= 2 * box(*plan["court"]).area:
            continue
        if not hole.equals(box(*hole.bounds)):
            return False
        for k, r in sorted(boxes.items(), key=lambda item: item[0] in p["rooms"]):
            enlarged = hole.union(box(*r))
            if not enlarged.equals(enlarged.envelope):
                continue
            if k in p["rooms"] and enlarged.buffer(-0.1).area > p["rooms"][k]["cap"]:
                continue
            if k not in p["rooms"] and hole.area > 20:
                continue
            boxes[k] = list(enlarged.bounds)
            break
        else:
            return False
    return True


def solve(p, o, control, trace, alternatives=None):
    hubs, commons = check_program(p, o)
    if set(control["axes"]) - commons.keys():
        raise Conflict("axes only for public nodes", *commons)
    variants = {
        k: distinct(options(p, h, o["direct"], control["depth"]))
        for k, h in hubs.items()
        if k not in o.get("integrated", [])
    }
    # For crowded problems start with a smaller domain. Re-open all fronts on failure.
    compact = len(hubs) + len(commons) >= 13
    solver = cp.CpSolver()
    solver.parameters.max_time_in_seconds = 6 if len(hubs) > 10 else 4
    solver.parameters.num_search_workers = 6
    solver.parameters.random_seed = control["seed"]
    solver.parameters.randomize_search = True
    from .local import outcome

    failure = Conflict("no verified realization in sampled solutions")

    class Pool(cp.CpSolverSolutionCallback):
        def __init__(self):
            super().__init__()
            self.plans = []

        def on_solution_callback(self):
            self.plans.append(
                (
                    {k: [self.value(x) for x in r] for k, r in rects.items()},
                    {k: self.value(t) for k, t in choices.items()},
                )
            )

    from .use import inspect

    shortlist = []
    seen = set()
    for iteration in range(2):
        bundled = bool(o.get("programme") and iteration == 0)
        if compact or iteration == 0 or o.get("programme"):
            active = variants
            if compact and iteration == 0:
                active = {
                    k: sorted(opts, key=lambda t: (t[0] * t[1], max(t[:2])))[:6]
                    for k, opts in variants.items()
                }
            m, origin, rects, choices = model(p, o, control, active, bundled=bundled)
        pool = Pool()
        result = solver.solve(m, pool)
        row = dict(
            coupled_fronts=bundled,
            domain_sizes={k: len(v) for k, v in active.items()},
            status=solver.status_name(result),
            seconds=round(solver.wall_time, 3),
        )
        trace.append(row)
        if result not in (cp.OPTIMAL, cp.FEASIBLE):
            failure = Conflict(outcome(row["status"]))
            if (compact or bundled) and iteration == 0:
                continue
            break
        row["solutions"] = len(pool.plans)
        sample = pool.plans[::-1]
        for values, indices in sample[:4] + sample[4 :: max(1, len(sample) // 24)]:
            if len(row.get("tested", [])) >= 18:
                break
            attempt = {}
            row.setdefault("tested", []).append(attempt)
            attempt.update(bounds=values, alternatives=indices)
            plan = construct(p, o, active, origin, values, indices)
            if not refine_voids(p, plan):
                failure = Conflict("unassigned enclosed void")
                attempt["rejected"] = [str(failure)]
                continue
            for delta in (0, 0.35, -0.35):
                try:
                    detail(p, o, plan, control["pitch"] + delta, None)
                    resolve_exterior(p, plan)
                    check = measure(p, o, plan)
                    issues = check["errors"]
                    if issues:
                        raise Conflict("as built", *issues[:4])
                    if check["plan_id"] in seen:
                        break
                    seen.add(check["plan_id"])
                    use, routes = inspect(p, o, plan)
                    if use["errors"]:
                        raise Conflict("unroutable", *use["errors"])
                    journeys = use["journeys"]
                    oversized = any(
                        check["clear"]["$hall" if c["id"] == "FOY" else c["id"]] > 3 * c["area"]
                        for c in o["centres"]
                        if c["use"] == "hall"
                    )
                    from .boundaries import enclosure
                    from .coordination import movements

                    walls = enclosure(plan)
                    order = (
                        journeys.get("from_wait", {}).get("max", 0) > 15,
                        oversized,
                        journeys.get("patient", {}).get("mean", 0),
                        use["shared_waste_supply"],
                        walls["unassigned_m2"],
                        len(walls["short_steps"]),
                        len(movements(p["rooms"], routes)["through_wait"]),
                        sum(v["space"] != v["target"] for v in plan["entries"].values()),
                    )
                    if o.get("programme"):
                        # Break ties in favour of landing in the assigned rooms before comparing route lengths.
                        order = order[-1:] + order[:-1]
                    attempt.update(plan_id=check["plan_id"], pitch=plan["pitch"], comparison=list(order))
                    shortlist.append((order, plan))
                    break
                except Conflict as exc:
                    failure = exc
                    attempt.setdefault("rejected", []).append(str(exc))
                    if exc.code in ("enclosed gap", "disconnected footprint"):
                        break
            if len(shortlist) >= 3:
                break
        if shortlist:
            # Keep observed tradeoffs within the existing search cap.
            frontier = [
                plan
                for x, plan in shortlist
                if not any(y != x and all(a <= b for a, b in zip(y, x)) for y, _ in shortlist)
            ]
            if alternatives is not None:
                alternatives.extend(frontier[1:])
            return frontier[0]
        if bundled:
            continue
        if not choices:
            break
        for _, indices in pool.plans[-16:]:
            m.add_forbidden_assignments(list(choices.values()), [list(indices.values())])
    raise failure
