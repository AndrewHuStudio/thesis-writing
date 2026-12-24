"""Compose independent department envelopes against a connected public spine system."""

from math import ceil, sqrt
from ortools.sat.python import cp_model as cp
from .department import shapes, materialize, openings
from .packing import Conflict
from .openings import resolve_exterior
from .parcel import Parcel
from .site import domain, approach_face
from .structure import network
from .portals import arrivals
from .packing import rotate


def turn_form(form):
    """Rotate about the envelope. The entrance still touches the public street at x=0."""
    h = form["height"]
    boxes = {}
    # Keep any step in the footprint on the exterior. A shorter branch against
    # the street can otherwise trap an inaccessible void between adjacent units.
    lanes = sorted((v for k, v in form["boxes"].items() if k.startswith("$clinic:")), key=lambda v: v[1])
    mirror = len(lanes) == 2 and lanes[0][2] > lanes[1][2]
    for k, (x, b, r, t) in form["boxes"].items():
        if k == form["entry"] and k.startswith("$junction:"):
            b, t = 0, h
        boxes[k] = (b, x, t, r) if mirror else (h - t, x, h - b, r)
    return form | dict(width=h, height=form["width"], boxes=boxes, turned=True)


def alternatives(p, o, c):
    branch = round(c["branch"] * 10)
    result = []
    for unit in o["units"]:
        mode = "fork" if unit["distribution"] == "shared_foyer" else "flexible"
        if set(unit["front"]).intersection(o["care"].get("street_doors", [])):
            mode = "single"
        forms = shapes(p | dict(care=o["care"]), unit["services"], branch, unit["front"], mode)
        if c.get("rotate_units") and mode != "single":
            # A double-loaded corridor cannot turn its long side towards the street
            # unless it has a transverse entrance hall. Keep street-door frontages fixed.
            turned = [
                turn_form(s)
                for s in forms
                if s["entry"].startswith("$junction:")
                or (not unit["front"] and s["boxes"][s["entry"]][3] == s["height"])
            ]
            forms = sorted(forms + turned, key=lambda s: s["score"])
        unique = {}
        for form in forms:
            key = (form["width"] // 10, form["height"] // 10)
            if key not in unique:
                unique[key] = form
        result.append(list(unique.values()))
    return result


def compose(p, o, c, options):
    # The author chooses membership, entry sequence and sharing. Site dimensions
    # and envelope combinations determine the number and depth of the branches.
    turn = (approach_face(p, "main") - 1) % 4
    n = c["streets"]
    street = round(c["street"] * 10)
    if len(options) < 2 * n:
        raise Conflict("not enough units for public network", n)
    banks = [[] for _ in range(2 * n)]
    loads = [0] * len(banks)
    for idx, forms in enumerate(options):
        i = min(range(len(loads)), key=loads.__getitem__)
        banks[i].append(idx)
        loads[i] += sqrt(sum(p["rooms"][k]["area"] for k in forms[0]["access"]))
    m = cp.CpModel()

    def var(name, lo=0, hi=10000):
        return m.new_int_var(lo, hi, name)

    widths, heights, scores, choices = [], [], [], []
    for forms in options:
        i = var("form", 0, len(forms) - 1)
        choices.append(i)
        for v, k in [(widths, "width"), (heights, "height"), (scores, "score")]:
            x = var(k, 0, 100000)
            m.add_element(i, [round(s[k]) for s in forms], x)
            v.append(x)
    spans = []
    for bank in banks:
        x = var("span")
        m.add_max_equality(x, [widths[j] for j in bank])
        spans.append(x)
    ox, oy = var("west", -10000), var("south", -10000)
    parcel = Parcel(domain(p), 0.24)

    def fit(r):
        parcel.contain(m, rotate(r, turn))

    sections = []
    x = ox
    for a in range(n):
        if a:
            x = x + round(c["gap"] * 10)
        x = x + spans[2 * a]
        sections.append(x)
        x = x + street + spans[2 * a + 1]
    lobby = p["brief"]["lobby"]
    if n == 1:
        w = max(street + 4, round(sqrt(lobby * 1.35) * 10))
        left = sections[0] - (w - street) // 2
        right = left + w
        d = ceil((lobby * 1.015 + 1) * 100 / (w - 2)) + 2
    else:
        left = sections[0]
        right = sections[-1] + street
        d = max(street, round(sqrt(lobby) * 4))
        m.add((right - left - 2) * (d - 2) >= ceil((lobby * 1.015 + 1) * 100))
    lobby_rect = [left, oy, right, oy + d]
    fit(lobby_rect)
    transforms = {}
    towers = []
    for a, x in enumerate(sections):
        top = var("top", -10000)
        ends = []
        for side in (0, 1):
            y = oy + d
            for j in banks[2 * a + side]:
                x0 = x + street if side else x - widths[j]
                fit([x0, y, x0 + widths[j], y + heights[j]])
                transforms[j] = (x + street if side else x, y, side, a)
                y = y + heights[j]
            ends.append(y)
        m.add_max_equality(top, ends)
        fit([x, oy + d, x + street, top])
        towers.append([x, oy + d, x + street, top])
    length = sum(rect[3] - rect[1] for rect in towers)
    m.minimize(sum(scores) + sum(spans) + length)
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = 1.2
    status = solver.solve(m)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        raise Conflict(
            "envelope / setback",
            solver.status_name(status),
            banks,
            [(min(q["width"] for q in forms), min(q["height"] for q in forms)) for forms in options],
        )
    val = solver.value

    def metric(rect):
        return [v / 10 for v in rotate(rect, turn)]

    boxes = {"$hall": metric(list(map(val, lobby_rect)))}
    access, ports = {}, {}
    links = []
    for a, r in enumerate(towers):
        key = f"$street{a}"
        boxes[key] = metric(list(map(val, r)))
        links.append(["$hall", key])
    for j, (x, y, side, a) in transforms.items():
        s = options[j][val(choices[j])]
        x, y = val(x), val(y)
        for k, (l, b, r, t) in s["boxes"].items():
            if not side:
                l, r = -r, -l
            if k == s["entry"] and k.startswith("$junction") and not s.get("turned"):
                b, t = 0, s["height"]
            boxes[k] = metric([x + l, y + b, x + r, y + t])
        links.extend(s["links"])
        links.append([f"$street{a}", s["entry"]])
        access.update(s["access"])
        ports.update({key: s["entry"] for key in s["services"]})
    plan = materialize(p, boxes, access, links)
    plan.update(
        ports=ports, solver=dict(status=solver.status_name(status), seed=0, deterministic_budget=1.2)
    )
    footprint, fit = openings(p, o, plan, c["pitch"])
    targets = {role: ports[key] for role, key in o["to"].items()}
    arrivals(p, o | dict(targets=targets), plan, footprint, fit, network(plan))
    return resolve_exterior(p, plan)
