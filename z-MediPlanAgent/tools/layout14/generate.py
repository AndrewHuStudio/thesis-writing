"""Joint search preserves each rejected candidate and the unchanged Layout12 review."""

from statistics import mean

from tools.layout12.detail import issue
from tools.layout12.generate import options
from tools.layout12.review import audit
from tools.layout_geometry.audit import fingerprint

from .check import inspect
from .city import assemble, move
from .framework import certify, frames, prepare
from .resolve import resolve


def lattice(points, frame):
    cols = [
        {
            "id": f"C{i:03}",
            "box": [round(x - 0.16, 6), round(y - 0.16, 6), round(x + 0.16, 6), round(y + 0.16, 6)],
        }
        for i, (x, y) in enumerate(sorted(set(points)), 1)
    ]
    return {
        **frame,
        "x": sorted({x for x, y in points}),
        "y": sorted({y for x, y in points}),
        "columns": cols,
    }


def evaluate(case, frame, form, stitched):
    rows, points = assemble(case, frame, form, stitched)
    current = certify(case, rows)
    choices = options(current, rows)
    if not choices:
        raise ValueError("site: no feasible translation or quarter-turn")
    _, turn, dx, dy = choices[0]
    rooms, pins = move(rows, points, dx, dy, turn)
    grid = lattice(pins, frame)
    params = {
        "form": form,
        "variant": 0,
        "turn": turn,
        "dx": dx,
        "dy": dy,
        "stitched": stitched,
        "mode": frame["mode"],
    }
    plan = issue(current, rooms, params)
    plan.update(grid=grid, centres=current["centres"])
    resolve(plan)
    report = audit(current, plan)
    check = inspect(current, plan, report)
    plan.update(metrics=report["metrics"], issues=check["issues"])
    plan["digest"] = fingerprint(plan)
    return {
        "case": current,
        "plan": plan,
        "report": report,
        "check": check,
        "ok": check["ok"],
        "issues": check["issues"],
    }


def objective(result):
    if not result["ok"]:
        return None
    m = result["report"]["metrics"]
    q = result["check"]["metrics"]
    drift = mean(abs(a - b) / a for a, b in result["case"]["area_changes"].values())
    return round(
        m["design_cost"]
        + drift * 35
        + q["offsets"] * 0.2
        + q["gap_outer_narrow_m2"]
        + m["patient_max_m"] * 0.06
        + m["full_m"] * 0.13
        + m["staff_wait"] * 0.32
        + m["waste_public"] * 0.25
        + q.get("grid_long_spans", 0) * 1.2
        + q.get("grid_short_spans", 0) * 0.35,
        6,
    )


def generate(request, form="forum", mode="joint", stitched=True, central=False):
    chosen = None
    trials = []
    case = None
    try:
        case = prepare(request, central=central)
        plans = list(frames(case, mode))
        if mode == "joint" and form == "forum":
            if len(case["centres"]) > 1:
                plans.extend(dict(f, inner=True) for f in list(plans)[:1])
            plans.extend(
                dict(
                    f,
                    lounge=True,
                    front=round(f["width"] - 7.65, 6),
                    depth=4.8,
                    aisle=round(f["width"] - 12.45, 6),
                    service=2.85,
                )
                for f in list(plans)[:3]
            )
        for f in plans:
            try:
                result = evaluate(case, f, form, stitched)
            except ValueError as e:
                trials.append({"pitch": f["pitch"], "ok": False, "issues": [str(e)]})
                continue
            cost = objective(result)
            m = result["report"]["metrics"]
            keys = (
                "rooms",
                "patient_m",
                "patient_max_m",
                "full_m",
                "full_max_m",
                "staff_wait",
                "traffic_share",
                "waste_public",
                "design_cost",
            )
            trials.append(
                {
                    "pitch": f["pitch"],
                    "inner": f.get("inner", False),
                    "metrics": {k: m.get(k) for k in keys},
                    "lounge": f.get("lounge", False),
                    "ok": result["ok"],
                    "issues": result["issues"],
                    "cost": cost,
                    "digest": result["plan"]["digest"],
                }
            )
            if chosen is None or (cost is not None and (not chosen["ok"] or cost < chosen["cost"])):
                chosen = dict(result, cost=cost)
    except ValueError as e:
        trials.append({"ok": False, "issues": [str(e)]})
    if chosen is None:
        chosen = {
            "case": case,
            "plan": None,
            "report": None,
            "check": None,
            "ok": False,
            "issues": [e for t in trials for e in t["issues"]],
        }
    return dict(chosen, trials=trials)
