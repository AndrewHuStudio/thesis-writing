"""Search site placement, retaining each real preflight and rejection."""

import numpy as np
import shapely as sh

from tools.layout10.location import domain
from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint

from .compose import compose, transform
from .detail import issue
from .review import audit


def options(case, rows, fitting_slot=False):
    site = case["project"]
    land = domain(site)
    sh.prepare(land)
    anchors = site["layout_site"]["entrance_anchors"]
    origin = next(a for a in anchors if a.get("primary"))
    a, b, c, d = land.bounds
    courts = [polygon(q) for q in site.get("fixed_objects", []) if q["kind"] == "court"]
    candidates = []
    for turn in range(4):
        rotated = transform(rows, turn=turn)
        lookup = {r["id"]: r for r in rotated}
        shell = sh.union_all([sh.box(*r["box"]) for r in rotated]).buffer(0.17, join_style="mitre")
        x, y, u, v = shell.bounds
        if x + c < u + a or y + d < v + b:
            continue
        front = sh.box(*lookup.get("windlock", lookup["lobby"])["box"]).centroid
        offsets = [(i, j) for i in np.linspace(a - x, c - u, 9) for j in np.linspace(b - y, d - v, 9)]
        if fitting_slot:
            for obj in site.get("fixed_objects", []):
                obstacle = polygon(obj)
                for r in rotated:
                    if r["kind"] != "hall":
                        continue
                    index = turn % 2
                    unit = [v for v in rotated if v.get("unit") == r.get("unit")]
                    ends = [min(v["box"][index] for v in unit), max(v["box"][index + 2] for v in unit)]
                    for j, edge in enumerate(ends):
                        shift = obstacle.bounds[index + 2 * (1 - j)] + (0.45 if j == 0 else -0.45) - edge
                        if index == 0 and a - x <= shift <= c - u:
                            offsets.extend((shift, t) for t in np.linspace(b - y, d - v, 15))
                        if index == 1 and b - y <= shift <= d - v:
                            offsets.extend((t, shift) for t in np.linspace(a - x, c - u, 15))
        # Align retained open space with a client courtyard before general translations.
        voids = [sh.Polygon(h) for h in getattr(shell, "interiors", [])]
        for hole in voids:
            for court in courts:
                offsets.append((court.centroid.x - hole.centroid.x, court.centroid.y - hole.centroid.y))
        shifts = np.asarray(offsets)
        normal = [(0, -1), (1, 0), (0, 1), (-1, 0)][turn]
        targets = np.array(origin["point"]) - [front.x, front.y] - shifts
        loss = 2 * np.linalg.norm(targets, axis=1) + 4 * np.maximum(0, -targets @ normal)
        for anchor in anchors:
            if anchor is origin:
                continue
            rooms = [r for r in rotated if r.get("zone") == "back"]
            if anchor["role"] not in ("staff", "logistics", "waste"):
                rooms = [
                    r
                    for r in rotated
                    if r["kind"] == "hall" and (not anchor.get("groups") or r["group"] in anchor["groups"])
                ]
            if rooms:
                centers = np.array([[(r["box"][i] + r["box"][i + 2]) / 2 for i in (0, 1)] for r in rooms])
                factor = 2.8 if anchor.get("groups") else 0.6
                loss += factor * np.linalg.norm(centers[:, None] + shifts - anchor["point"], axis=2).min(
                    axis=0
                )
        for i in np.argsort(loss):
            dx, dy = shifts[i]
            moved = sh.transform(shell, lambda points, delta=shifts[i]: points + delta)
            if not land.covers(moved):
                continue
            value = float(loss[i])
            if courts and any(sh.Polygon(h).covers(q) for q in courts for h in moved.interiors):
                value -= 120
            candidates.append((value, turn, float(dx), float(dy)))
            if not courts or fitting_slot:
                break
    return sorted(candidates)


def trials(case, forms, variant):
    gardens = [polygon(v) for v in case["project"].get("fixed_objects", []) if v["kind"] == "court"]
    reserve = None
    if gardens:
        a, b, c, d = gardens[0].bounds
        reserve = (max(c - a, d - b), min(c - a, d - b))
    for form in forms:
        params = {"form": form, "variant": variant}
        try:
            placements = []
            failures = []
            for style in [variant, 2, 3] if variant < 2 else [variant]:
                try:
                    rooms = compose(case, form, style, reserve)
                except ValueError as exc:
                    failures.append([style, str(exc)])
                    continue
                placements = options(case, rooms)
                if placements:
                    params["fitted_variant"] = style
                    break
                failures.append([style, "site"])
            params["fit_failures"] = failures
            if not placements and form in {"forum", "elbow"}:
                # Open a slot towards a retained core or garden. The public spine stays connected.
                blocks = case["project"].get("fixed_objects", [])
                count = sum(v["count"] for v in case["schedule"] if v["kind"] == "hall")
                for obj in blocks:
                    x, y, u, v = polygon(obj).bounds
                    for i in range(1, (count + 1) // 2):
                        slot = (i, max(u - x, v - y) + 1.0)
                        try:
                            rooms = compose(case, form, variant, reserve, slot)
                        except ValueError as exc:
                            failures.append([i, str(exc)])
                            continue
                        placements = options(case, rooms, True)
                        if placements:
                            params.update(slot=list(slot), fitted_variant=variant)
                            break
                    if placements:
                        break
            if not placements:
                raise ValueError("No admissible composition: " + str(failures))
            if any(a.get("groups") for a in case["project"]["layout_site"]["entrance_anchors"]):
                swap = transform(rooms, turn=2, flip=True)
                alternate = options(case, swap)
                if alternate and (not placements or alternate[0][0] < placements[0][0]):
                    placements, rooms = alternate, swap
                    params["reorient"] = True
                    for r in rooms:
                        if r.get("cross_turn") in (1, 3):
                            r["cross_turn"] = 4 - r["cross_turn"]
            _, turn, dx, dy = placements[0]
            for r in rooms:
                if r["kind"] in {"hall", "lobby", "vestibule"}:
                    angle = (turn + r.get("cross_turn", 2 if r["box"][1] < 0 else 0)) % 4
                    r["axis"] = (1 + angle) % 2
                    r["sign"] = 1 if angle in (0, 3) else -1
            params.update(turn=turn, dx=dx, dy=dy)
            plan = issue(case, transform(rooms, dx, dy, turn), params)
        except ValueError as exc:
            yield params, None, {"ok": False, "issues": [str(exc)]}
            continue
        report = audit(case, plan)
        plan.update(metrics=report["metrics"], issues=report["issues"])
        plan["digest"] = fingerprint(plan)
        yield params, plan, report


def explore(
    case,
    *,
    forms=("forum", "gallery", "pocket", "cross", "court", "elbow", "street"),
    limit=4,
    tries=3,
    seed=0,
    capture=None,
):
    journal, plans, reports = [], [], []
    for variant in range(seed, seed + tries):
        for params, plan, report in trials(case, forms, variant):
            row = {
                "params": params,
                "ok": report["ok"],
                "issues": report["issues"],
                "digest": plan["digest"] if plan else None,
            }
            journal.append(row)
            if capture:
                capture(row, plan, report)
            if report["ok"]:
                plans.append(plan)
                reports.append(report)
        if len(plans) >= limit:
            break
    from .review import rank

    order = rank(reports)[:limit] if reports else []
    return {"journal": journal, "plans": [plans[i] for i in order], "reports": [reports[i] for i in order]}
