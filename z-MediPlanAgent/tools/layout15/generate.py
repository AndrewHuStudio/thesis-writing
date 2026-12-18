"""Generate detailed, auditable outpatient plans; retain any failed geometry for review."""

from copy import deepcopy
from statistics import mean

import shapely as sh

from experiments.layout10.clearance import clear
from tools.layout10.doors import opening
from tools.layout10.walls import solids
from tools.layout12.detail import issue
from tools.layout12.furnish import fit
from tools.layout12.generate import options
from tools.layout12.review import audit
from tools.layout14.check import inspect
from tools.layout14.city import move
from tools.layout14.framework import certify
from tools.layout14.generate import lattice
from tools.layout14.paths import clearance_paths
from tools.layout14.resolve import resolve
from tools.layout_geometry.audit import fingerprint

from .city import assemble
from .links import approaches
from .program import prepare


def enrich(plan):
    rooms = {r["id"]: r for r in plan["rooms"]}

    for f in plan["furniture"]:
        r = rooms[f["room_id"]]
        if r.get("use") in {"equipment", "weak_current"}:
            f["kind"] = "equipment"
        if r.get("use") == "specialist" and f["kind"] in {"bed", "cabinet"}:
            f["kind"] = "equipment"
    # Waiting benches on a closed face of the dispensing room. Rotate with the building.
    if "pickup" not in rooms:
        return
    x, y, u, v = rooms["pickup"]["clear"]
    work = next(r for r in rooms.values() if r.get("use") in {"dispensing", "health"})
    a, b, _c, d = work["box"]
    if work["use"] != "dispensing":
        return
    if abs(b - v) < 0.09 or abs(d - y) < 0.09:
        edge = v - 0.8 if b > y else y + 0.2
        boxes = [[a + t, edge, a + t + 1.8, edge + 0.6] for t in [1.25, 3.45]]
    else:
        edge = u - 0.8 if a > x else x + 0.2
        boxes = [[edge, b + t, edge + 0.6, b + t + 1.8] for t in [1.25, 3.45]]
    for box in boxes:
        if sh.box(x, y, u, v).covers(sh.box(*box)):
            plan["furniture"].append(
                {"room_id": "pickup", "kind": "bench", "box": [round(j, 6) for j in box]}
            )


def evaluate(case, pitch, form):
    rows, points = assemble(case, pitch, form)
    current = certify(case, rows)
    choices = options(current, rows)
    if not choices:
        raise ValueError("Site placement failed")
    main = next(a for a in case["project"]["layout_site"]["entrance_anchors"] if a.get("primary"))

    def site_loss(choice):
        score, angle, x, y = choice
        # Avoid a back-facing door hidden by an otherwise compact mass.
        center = sh.box(*next(r["box"] for r in rows if r["id"] == "windlock")).centroid
        a, b = center.x, center.y
        for _ in range(angle):
            a, b = -b, a
        normal = ((0, -1), (1, 0), (0, 1), (-1, 0))[angle]
        facing = sum(n * (q - p) for n, q, p in zip(normal, main["point"], [x + a, y + b]))
        return (
            score
            + max(0, -facing) * 8
            + 2
            * max(
                0, abs(normal[1] * (main["point"][0] - x - a) - normal[0] * (main["point"][1] - y - b)) - 12
            )
        )

    _, turn, dx, dy = min(choices, key=site_loss)
    rooms, pins = move(rows, points, dx, dy, turn)
    params = {"form": form, "turn": turn, "dx": dx, "dy": dy, "mode": "joint", "pitch": pitch, "variant": 0}
    design = current
    if form == "linked":
        design = deepcopy(current)
        approaches(rooms, design["project"]["layout_site"]["entrance_anchors"])
    plan = issue(design, rooms, params)
    plan["project"] = current["project"]
    plan.update(
        grid=lattice(pins, {"mode": "joint", "pitch": pitch}), centres=current["centres"], version="Layout15"
    )
    enrich(plan)
    resolve(plan)
    rooms = {r["id"]: r for r in plan["rooms"]}
    walls = {w["id"]: w for w in plan["walls"]}
    # Offset the collection threshold from the low street mouths, allowing a turning bay.
    for i, door in enumerate(plan["doors"]):
        if (
            form == "linked"
            and door["kind"] == "open"
            and "lobby" in door["spaces"]
            and any(rooms.get(k, {}).get("kind") == "hall" for k in door["spaces"])
        ):
            wall = walls[door["wall_id"]]
            a = max(0.36, door["offset"])
            b = min(wall["length"] - 0.36, door["offset"] + door["width"])
            if b - a >= 1.7:
                plan["doors"][i] = opening(wall, door["spaces"], "open", a, b - a, "all", door["id"])
        if set(door["spaces"]) != {"lobby", "pickup"}:
            continue
        wall = walls[door["wall_id"]]
        width = min(3.15, wall["length"] - 0.6)
        offset = 0.3 if turn in (1, 2) else wall["length"] - width - 0.3
        plan["doors"][i] = opening(wall, door["spaces"], "open", offset, width, "all", door["id"])
    posts = sh.union_all([sh.box(*p["box"]) for p in plan["grid"]["columns"]])

    def usable(d):
        a, b = d["spaces"]
        if d["id"].startswith("J-") and a.endswith(":side") and rooms[b].get("zone") != "back":
            # Only one controlled entry at the end of each clinical staff lane.
            x, y, u, v = rooms[a]["box"]
            p, q = d["segment"]
            if (u - x < v - y) == (p[0] == q[0]):
                plan["coordination"].append([d["id"], "redundant lateral crossing"])
                return False
        if not d["id"].startswith("B-"):
            return True
        swept = sh.LineString(d["segment"]).buffer(0.21)
        if swept.intersects(posts) or any(
            sh.LineString(a["travel"]).buffer(0.08).intersects(posts) for a in d["sliders"]
        ):
            plan["coordination"].append([d["id"], "secondary slider obstructed by column"])
            return False
        return True

    plan["doors"] = [d for d in plan["doors"] if usable(d)]
    # Move the working face away from a perpendicular exterior swing and refit its storage.
    landings = {e[-1] for e in clear(plan, 0.9) if "throat" in e}
    for i, d in enumerate(plan["doors"]):
        if d["id"] not in landings or not d["id"].startswith("D-"):
            continue
        host = rooms[d["spaces"][0]]
        if host["kind"] != "sterile_supply":
            continue
        wall = walls[d["wall_id"]]
        offset = wall["length"] - d["width"] - 0.29
        replacement = opening(wall, d["spaces"], d["kind"], offset, d["width"], d["role"], d["id"])
        plan["doors"][i] = replacement
        plan["furniture"] = [f for f in plan["furniture"] if f["room_id"] != host["id"]]
        plan["furniture"].extend(fit(host, wall, replacement))
        plan["coordination"].append([d["id"], d["offset"], offset])
    conflicts = {part for issue in clear(plan, 0.9) for part in issue if part.startswith("B-")}
    if conflicts:
        plan["doors"] = [d for d in plan["doors"] if d["id"] not in conflicts]
        plan["coordination"].extend([key, "secondary door landing"] for key in sorted(conflicts))
    plan["solid"] = solids(plan["walls"], plan["doors"])
    report = audit(current, plan)
    check = inspect(current, plan, report)
    issues = list(check["issues"])
    plan.update(metrics=report["metrics"], issues=issues)
    plan["digest"] = fingerprint(plan)
    return {
        "case": current,
        "plan": plan,
        "report": report,
        "check": check,
        "ok": check["ok"],
        "issues": issues,
    }


def generate(raw, form="fold", *, empirical=True, pitches=(8.4, 8.7, 8.1)):
    case = prepare(raw, empirical)
    results = []
    trials = []
    if not pitches:
        trials.append({"ok": False, "issues": ["No pitch candidates"]})
    for pitch in pitches:
        try:
            r = evaluate(case, pitch, form)
        except ValueError as e:
            trials.append({"pitch": pitch, "ok": False, "issues": [str(e)]})
            continue
        m = r["report"]["metrics"]
        drift = mean(abs(a - b) / a for a, b in r["case"]["area_changes"].values())
        score = round(40 * drift + m.get("design_cost", 1000) + 0.12 * m.get("full_m", 1000), 4)
        r.update(score=score, drift=round(drift, 5))
        trials.append(
            {
                "pitch": pitch,
                "ok": r["ok"],
                "issues": r["issues"],
                "score": score,
                "digest": r["plan"]["digest"],
            }
        )
        results.append(r)
    for r in sorted(results, key=lambda r: (not r["ok"], len(r["issues"]), r["score"])):
        if not r["ok"]:
            break
        paths = clearance_paths(r["plan"], r["report"])
        r["clearance"] = paths
        if paths["ok"]:
            return dict(r, trials=trials)
        r["ok"] = False
        r["issues"].extend(paths["issues"])
    if results:
        return dict(min(results, key=lambda r: len(r["issues"])), trials=trials)
    return {
        "case": case,
        "plan": None,
        "ok": False,
        "trials": trials,
        "issues": [i for t in trials for i in t["issues"]],
    }
