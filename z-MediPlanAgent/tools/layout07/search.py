"""Multi-scale beam of district proposals, evaluated at the formal service seam."""

from random import Random
from time import perf_counter

import numpy as np
import shapely as sh

from core.tools import ToolError
from tools.layout_geometry.audit import fingerprint
from tools.layout_network.program import Unsupported
from .assembly import oriented_site, turn
from .districts import divide
from .fabric import weave
from .network import compile_patch, review
from .fit_site import dock_positions
from .feedback import revise_fabric

AXES = ((0, 1), (0, -1), (1, 0), (-1, 0))


def orient(pt, axis):
    x, y = pt
    a, b = axis
    return x * b + y * a, -x * a + y * b


def lattice(low, high, anchor):
    return np.unique(
        np.round(
            np.r_[
                np.linspace(low, high, min(31, int((high - low) / 2.5) + 2)), np.clip(anchor, low, high)
            ],
            3,
        )
    )


def locate(f, domain):
    """Filter translations of full width bands then all exact rectangles against the setback."""
    anchors = {r["id"]: r["point"] for r in f.zoning.roles.values()}
    patient = f.zoning.roles["patient"]["id"]
    centers = {k: tuple((a + b) / 2 for a, b in zip(*v)) for k, v in f.exits.items()}
    west, south, east, north = domain.bounds
    arr = sh.bounds(list(f.shapes.values()))
    extent = sh.box(*arr[:, :2].min(axis=0), *arr[:, 2:].max(axis=0))
    best = None
    for axis in AXES:
        a, b, c, d = turn(extent, (0, 0), axis).bounds
        if c - a > east - west or d - b > north - south:
            continue
        offsets = {k: orient(pt, axis) for k, pt in centers.items()}
        x0, y0 = anchors[patient]
        xs = lattice(west - a, east - c, x0 - offsets[patient][0])
        ys = lattice(south - b, north - d, y0 - offsets[patient][1])
        x, y = [r.flatten() for r in np.meshgrid(xs, ys)]
        cost = sum(
            np.hypot(x + u - anchors[k][0], y + v - anchors[k][1]) * (1 if k == patient else 0.35)
            for k, (u, v) in offsets.items()
        )
        if best:
            valid = cost < best[0]
            x, y, cost = x[valid], y[valid], cost[valid]
        if not len(x):
            continue
        # Large rectangles first. Avoid building translated room objects after the domain is certified.
        if not domain.equals(domain.envelope):
            for r in sorted(f.shapes.values(), key=lambda r: -r.area):
                u, v, s, t = turn(r, (0, 0), axis).bounds
                mask = sh.covers(domain, sh.box(x + u, y + v, x + s, y + t))
                x, y, cost = x[mask], y[mask], cost[mask]
                if len(x) == 0:
                    break
        if len(x):
            j = int(np.argmin(cost))
            best = (float(cost[j]), (float(x[j]), float(y[j])), axis)
    if best:
        approx, origin, axis = best
        f.log.update(origin=list(origin), axis=list(axis), estimated_outside=round(approx, 2))
        estimate = max(abs(x) + length * 0.7 for _, x, _, length in f.facade.values()) + approx
        return estimate + sum(f.shapes[k].area for k in f.names) / 60


def materialize(f, brief):
    origin, axis = f.log["origin"], f.log["axis"]

    def world(pt):
        return [round(u + v, 3) for u, v in zip(origin, orient(pt, axis))]

    return dict(
        patch=compile_patch(f, brief),
        boxes={k: list(turn(r, origin, axis).bounds) for k, r in f.shapes.items()},
        unions={},
        exteriors={k: list(map(world, v)) for k, v in f.exits.items()},
        design=f.log,
    )


def alternatives(project, brief, domain, log):
    rng = Random(2029)
    multi = len(project["layout_site"]["entrance_anchors"]) > 1
    pool = {}
    for policy in ["hybrid", "shared"] if multi else ["hybrid", "shared", "local"]:
        zones = divide(project, brief, policy)
        n = len(zones.pods)
        if n > 16 or len(zones.rooms) + n + len(zones.roles) + 1 > 320:
            raise ToolError("unsupported", "Up to 16 waiting catchments and 320 district instances")
        order = list(range(n))
        for i in range(40):
            rng.shuffle(order)
            split = n if i % 3 == 0 else max(1, n - i % (n // 2 + 2))
            mode = i // 3 % 4
            prefs = [("triage", "direct", "bypass", "gate")[mode] for _ in order]
            rear = policy != "local" and bool(zones.back or multi)
            lateral = min(n - split, 2) if i % 2 and mode != 2 else 0
            if lateral and n > split + lateral:
                lateral = 0
            gap = rng.choice([6.1, 7.5, 10.5] if rear and split > 1 else [6.3, 0, 8])
            depth = rng.choice([5, 4.5, 4.8])
            if mode == 0:
                depth = max(4.8, depth)
            if project.get("fixed_objects") and i % 3 == 0:
                gap = 6.1
            log["tested"] += 1
            try:
                f = weave(zones, order, split, prefs, depth, gap, bool(i % 2), rear, lateral)
                f.log.update(policy=policy, modes=prefs)
                score = dock_positions(f, project, domain) if project.get("fixed_objects") else None
                if score is None:
                    score = locate(f, domain)
            except Unsupported as error:
                log["rejected"].append(str(error))
                continue
            if score is None:
                log["rejected"].append("setback or obstacles")
                continue
            style = (policy, split == n, lateral, mode, "solver" in f.log)
            if style not in pool or score < pool[style][0]:
                pool[style] = (score, f)
    return sorted(pool.values(), key=lambda row: row[0])


def districts(project, brief, pins, decision):
    from . import value
    from tools.layout_units import service_project

    started = perf_counter()
    source = fingerprint([project, brief])
    original = project
    project = service_project(project, brief)
    if not project.get("layout_site", {}).get("buildable_areas"):
        raise ToolError("missing_input", "Need a setback envelope for district search")
    domain = oriented_site(project["layout_site"] | dict(fixed=project.get("fixed_objects", [])))
    if domain.is_empty:
        raise ToolError("no_buildable_area", "No space remains after subtracting fixed objects")
    sh.prepare(domain)
    log = dict(
        tested=0,
        rejected=[],
        attempts=[],
        seed=2029,
        derived=project is not original,
        catchments=project.get("waiting_units"),
    )
    queue = alternatives(project, brief, domain, log)
    log["families"] = len(queue)
    used = set()
    selected = []
    seen = set()
    refined = set()
    size = sum(r["count"]["value"] for r in brief["rooms"])
    budget = 14 if size <= 70 else 10 if size <= 135 else 9
    while queue and len(log["attempts"]) < budget and len(selected) < min(8, budget):

        def family(f):
            return f.log["policy"], f.log["modes"][0], bool(f.log["lateral"])

        if queue[0][1].log.get("feedback"):
            index = 0
        elif not used:
            index = next(
                (
                    j
                    for j, (_, f) in enumerate(queue)
                    if f.log["modes"][0] == "triage" and f.log["rear"] and f.log["split"] == len(f.facade)
                ),
                0,
            )
        else:
            # Reserve one attempt for every distinct service strategy before further refinements.
            policies = {k[0] for k in used}
            index = next((j for j, (_, f) in enumerate(queue) if f.log["policy"] not in policies), None)
            if index is None:
                index = next((j for j, (_, f) in enumerate(queue) if family(f) not in used), 0)
        estimate, f = queue.pop(index)
        used.add(family(f))
        signature = fingerprint([sorted(f.edges), {k: list(v.bounds) for k, v in f.shapes.items()}])
        if signature in seen:
            continue
        seen.add(signature)
        attempt = dict(estimate=round(estimate, 3), design=f.log)
        if "feedback" in f.log:
            attempt["feedback"] = f.log["feedback"]
        log["attempts"].append(attempt)
        try:
            record = materialize(f, brief)
            if blocks := review(record, original, brief, pins):
                attempt.update(status="rejected", issues=blocks)
                continue
        except ToolError as exc:
            attempt.update(status=exc.code, error=str(exc))
            continue
        m = record["metrics"]
        m.update(
            candidate=len(selected) + 1,
            mode=f.modes,
            front=[r.node for r in f.zoning.plaza],
            policy=f.log["policy"],
            facade=f.facade,
        )
        m.update(cost=value(m))
        if "feedback" in f.log:
            parent = f.log["feedback"]
            m["feedback"] = dict(
                parent=parent["parent"],
                kind=parent["kind"],
                delta_longest=round(m["longest_m"] - parent["longest_m"], 3),
                delta_via_wait=m.get("staff", {}).get("via_wait", 0) - (parent["staff_via_wait"] or 0),
            )
            if m["longest_m"] > 1.25 * parent["longest_m"]:
                attempt.update(status="rejected", issues=["patient_detour"], measured=m)
                continue
        selected.append(record)
        attempt.update(status="eligible", candidate=m["candidate"])
        if "feedback" not in f.log:
            for kind in ("reassign", "protected", "allocation", "clinical_loop"):
                if kind in refined:
                    continue
                if kind == "protected" and not m.get("staff", {}).get("via_wait"):
                    continue
                try:
                    result = revise_fabric(f, m, project, domain, locate, kind)
                except Unsupported as e:
                    log["rejected"].append(str(e))
                    continue
                if result:
                    queue.insert(0, result)
                    refined.add(kind)
    log["elapsed_s"] = round(perf_counter() - started, 3)
    return dict(
        **pins,
        source_sha256=source,
        decision=decision,
        alternatives=selected,
        comparison=sorted([r["metrics"] for r in selected], key=lambda m: m["cost"]),
        journal=log,
    )
