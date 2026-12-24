"""Audit a draft, reopen its room variables, then rebuild all actual openings and walks."""

from copy import deepcopy
from itertools import combinations, product

from shapely import LineString, Polygon, get_parts, union_all

from .boundaries import column_audit, enclosure
from .journeys import STAFF
from .local import neighborhood, reshape
from .openings import detail, resolve_exterior
from .packing import Conflict
from .portals import actual
from .relations import link_report, work_options
from .use import compare_arrivals, inspect
from .validation import geometry_id, measure


def movements(rooms, routes):
    waits = {k for k, r in rooms.items() if r["kind"] == "hall"}
    through = {
        t["id"]: sorted((set(t["cells"]) - set(t["stops"])) & waits) for t in routes if t["role"] in STAFF
    }

    def paths(role):
        return [LineString(t["points"]) for t in routes if t["role"] == role and len(t["points"]) >= 2]

    dirty = paths("waste")
    shared = [a.intersection(b) for a, b in product(dirty, paths("logistics"))]
    shared = [g for g in shared if g.length > 0.1]
    crosses = [a.intersection(b) for a, b in product(dirty, paths("patient")) if a.crosses(b)]
    return {
        "through_wait": {k: v for k, v in through.items() if v},
        "shared_pairs": len(shared),
        "shared_unique_m": round(union_all(shared).length, 3),
        "waste_patient_pairs": len(crosses),
        "waste_patient_points": sum(pt.geom_type == "Point" for g in crosses for pt in get_parts(g)),
    }


def audit(p, o, plan, paths):
    boundary = enclosure(plan)
    gates = {k: v for k, v in plan["entries"].items() if v["target"] != v["space"]}
    return {
        "boundary": boundary,
        "columns": column_audit(plan),
        "movement": movements(p["rooms"], paths),
        "mismatches": gates,
        "links": link_report(o, plan),
        "opportunities": work_options(plan),
    }


def readback(p, o, trial):
    from .study import summary

    plan = trial["plan"]
    check = measure(p, o, plan)
    if check["errors"]:
        raise Conflict("as built", *check["errors"][:6])
    usage, paths = inspect(p, o, plan)
    if usage["errors"]:
        raise Conflict("actual paths", *usage["errors"])
    proof = audit(p, o, plan, paths)
    trial.update(
        metrics=summary(check),
        usage=usage,
        proof=proof,
        errors=[],
        split_comparison=compare_arrivals(p, o, plan, paths),
    )
    return trial


def brief(t):
    proof = t["proof"]
    bd, m = proof["boundary"], proof["movement"]
    return {
        "unassigned_m2": bd["unassigned_m2"],
        "cavities": len(bd["wall_cavities_m2"]),
        "steps": len(bd["short_steps"]),
        "shared_wall_m": bd["shared_m"],
        "work_via_wait": len(m["through_wait"]),
        "shared_pairs": m["shared_pairs"],
        "mismatches": len(proof["mismatches"]),
        "patient_m": t["usage"]["journeys"].get("patient", {}).get("mean"),
        "traffic_ratio": t["metrics"]["traffic_ratio"],
    }


def swap_slots(plan, swaps):
    boxes = plan["boxes"]
    used = set()
    for a, b in swaps:
        if a == b or {a, b} & used or a not in plan["access"] or plan["access"][a] != plan["access"].get(b):
            raise Conflict("swap requires two distinct rooms served by one hub", a, b)
        used.update((a, b))
        boxes[a], boxes[b] = boxes[b], boxes[a]
    return used


def revise(p, o, parent, control):
    """Always return an evidence row. Never overwrite the caller's baseline."""
    trace = []
    before = parent["plan"]
    trial = {"control": control, "trace": trace, "prior": geometry_id(before), "before": brief(parent)}
    plan = deepcopy(before)
    try:
        from .skeleton import check_program

        check_program(p, o)
        if parent["errors"] or trial["prior"] != parent["metrics"]["plan_id"]:
            raise Conflict("invalid draft")
        active = set()
        if control["mode"] == "local":
            focus = {actual(k) for k in control["focus"]}
            focus |= swap_slots(plan, control["swap"])
            contacts = list(control["align"])
            for k, dest in o.get("work_doors", {}).items():
                if dest not in work_options(plan).get(k, []):
                    contacts.append([k, dest])
            focus.update(actual(k) for row in contacts for k in row)
            active = neighborhood(plan, enclosure(plan), focus, control["rings"])
            if control["swap"]:
                plan["doors"] = [d for d in plan["doors"] if d["kind"] == "open"]
            plan["boxes"] = reshape(
                p,
                o,
                plan,
                active,
                contacts,
                control["radius"],
                control["seed"],
                trace,
                preserve_open="allow" not in o,
                focus=focus,
            )
        elif control["mode"] != "access":
            raise Conflict("expected local or access revision")
        changed = {k: [before["boxes"][k], r] for k, r in plan["boxes"].items() if r != before["boxes"][k]}
        trial["changes"] = changed
        if changed.keys() - active:
            raise Conflict("changed a locked room")
        placement = o
        if "allow" not in o:
            placement = o | {"allow": parent["proof"]["links"]["additional"]}
        detail(p, placement, plan, before["pitch"], before)
        resolve_exterior(p, plan)

        def fixed(draft):
            return [
                d
                for d in draft["doors"]
                if d["kind"] not in ("open", "entry")
                and not {d["a"], d["b"]} & (active | set(o.get("work_doors", {})))
                and d["b"] == before["access"].get(d["a"])
            ]

        if fixed(before) != fixed(plan) or before["grid"] != plan["grid"] or before["court"] != plan["court"]:
            raise Conflict("changed a protected service door, reference grid or court")
        trial["plan"] = plan
        readback(p, o, trial)
        if "allow" not in o and trial["proof"]["links"] != parent["proof"]["links"]:
            raise Conflict("fixed organization lost an existing interface")
        trial["after"] = brief(trial)
        if trial["metrics"]["plan_id"] == trial["prior"] and parent["usage"] == trial["usage"]:
            raise Conflict("no observed change")
        if trial["after"]["cavities"] > trial["before"]["cavities"]:
            raise Conflict("additional wall cavity")
    except Conflict as exc:
        trial["errors"] = [str(exc)]
    return trial


def local_pass(p, o, t):
    """Fixed topology experiment. Only accept a verified reduction of the targeted defect."""
    rows = []
    failed = set()
    for _ in range(min(8, 2 + len(t["proof"]["boundary"]["voids"]))):
        defects = t["proof"]["boundary"]["voids"]
        remaining = [r for r in reversed(defects) if tuple(r["spaces"]) not in failed]
        if defects and not remaining:
            break
        focus = remaining[0]["spaces"] if remaining else []
        changed = adjust_one(p, o, t, focus, rows)
        if not focus:
            return changed, rows
        if changed is t:
            failed.add(tuple(focus))
        t = changed
        if not t["proof"]["boundary"]["voids"]:
            break
    return t, rows


def seam_contacts(void, boxes):
    """Pair opposing faces across the short dimension of one measured residual."""
    shape = Polygon(void["outline"], void["holes"]).buffer(1e-6)
    x, y, u, v = void["bounds"]
    axis = int((u - x) > (v - y))
    across = 1 - axis
    pairs = []
    for a, b in combinations(void["spaces"], 2):
        r, s = sorted((boxes[a], boxes[b]), key=lambda cell: cell[axis])
        lo = max(r[across], s[across])
        hi = min(r[across + 2], s[across + 2])
        if hi - lo < 0.6 or s[axis] <= r[axis + 2]:
            continue
        mid = (lo + hi) / 2
        ray = [(mid, z) if axis else (z, mid) for z in (r[axis + 2], s[axis])]
        if shape.covers(LineString(ray)):
            pairs.append([a, b])
    return pairs


def adjust_one(p, o, t, focus, rows):
    original = brief(t)
    target = "unassigned_m2" if focus else "steps"
    if not original[target]:
        return t
    steps = [(i, r, []) for i, r in enumerate([1, 3, 7])]
    if focus and o.get("programme"):
        defect = next(v for v in t["proof"]["boundary"]["voids"] if v["spaces"] == focus)
        align = seam_contacts(defect, t["plan"]["boxes"])
        if align:
            steps.append((2, 7, align))
    for rings, radius, align in steps:
        control = {
            "mode": "local",
            "focus": focus,
            "align": align,
            "swap": [],
            "rings": rings,
            "radius": radius,
            "seed": t["control"].get("seed", 0),
        }
        trial = revise(p, o, t, control)
        rows.append(trial)
        if trial["errors"]:
            continue
        now = trial["after"]
        if (
            now[target] < original[target]
            and now["unassigned_m2"] <= original["unassigned_m2"]
            and now["work_via_wait"] <= original["work_via_wait"]
            and now["mismatches"] <= original["mismatches"]
        ):
            trial["accepted"] = True
            return trial
        trial["accepted"] = False
    return t
