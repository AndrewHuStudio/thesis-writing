"""Opt-in, site-led geometry service. No fallback to the archived rectangular engine."""

from collections import Counter
from copy import deepcopy
from math import dist

from shapely.geometry import shape

from tools.layout10.doors import conflicts
from tools.layout10.location import domain, place
from tools.layout10.partition import instances
from tools.layout10.review import audit
from tools.layout10.search import score
from tools.layout_geometry.audit import fingerprint

from . import VERSION, growth, slicing
from .detail import change, detail
from .structure import profile, value


def checked(project, plan, required):
    # Reuse the frozen 10.2.1 post-issue door coordinator and its moving square.
    # Registration is limited to this research profile.
    from experiments.layout10.clearance import clear
    from experiments.layout10.refine import adjust

    if not plan["issues"]:
        faults = clear(plan, 0.9)
        if faults:
            updated = adjust(plan)
            if updated["doors"] != plan["doors"]:
                plan = updated
                m, issues, _ = audit(project, plan, required)
                clash = conflicts(plan["doors"], plan["solid"], plan["furniture"])
                m.update(wall_m2=round(shape(plan["solid"]).area, 5), collisions=len(clash))
                plan["metrics"].update(m)
                plan["metrics"]["score"] = score(plan["metrics"], plan["params"]["strategy"])
                plan["issues"] = issues + clash
                faults = clear(plan, 0.9)
            plan["issues"].extend("clearance:" + "/".join(problem) for problem in faults)
    plan["version"] = VERSION
    if not plan["issues"]:
        m = plan["metrics"]
        m.update(profile(plan))
        m["design_cost"] = value(plan)
    plan.pop("digest")
    plan["digest"] = fingerprint(plan)
    return plan


def priority(rows, meta, project):
    anchor = project["layout_site"]["entrance_anchors"][0]["point"]

    def center(r):
        x, y, u, v = r["box"]
        return (x + u) / 2, (y + v) / 2

    waiting = [dist(center(r), anchor) for r in rows if r["kind"] == "hall"]
    metric = sum(waiting) / max(1, len(waiting))
    traffic = sum(
        (r["box"][2] - r["box"][0]) * (r["box"][3] - r["box"][1]) for r in rows if r["kind"] == "corridor"
    )
    return metric + 0.019 * traffic - (100 if meta.get("court") else 0)


def shortlist(stream, project, limit):
    # Round-robin across different branch counts, orientations and waiting partitions.
    buckets = Counter()
    rows = sorted(stream, key=lambda q: priority(*q, project))
    ranked = []
    for i, (rooms, meta) in enumerate(rows):
        key = (
            sum(r["kind"] == "corridor" for r in rooms),
            sum(bool(r.get("through")) for r in rooms),
            sum(step["side"] % 2 for step in meta.get("steps", [])),
            meta.get("court"),
        )
        ranked.append((i + buckets[key] * len(rows), i))
        buckets[key] += 1
    return len(rows), [rows[i] for _, i in sorted(ranked)[:limit]]


def solve(
    project,
    schedule,
    required=(),
    strategy="balanced",
    seed=11,
    *,
    inner=0.16,
    outer=0.24,
    journal=None,
    intent=None,
):
    if strategy not in {"balanced", "compact", "flow", "daylight"}:
        raise ValueError("Unknown strategy")
    if not 0.06 <= inner <= outer <= 0.6:
        raise ValueError("Invalid wall thicknesses")
    land = domain(project)
    rooms = instances(schedule)
    intent = deepcopy(intent or {})
    method = intent.get("method", "auto")
    sources = {"growth": growth, "slicing": slicing}
    if method != "auto" and method not in sources:
        raise ValueError("Unknown method")
    log = journal if journal is not None else {}
    log.update(seed=seed, frames={}, attempts=[])
    if sum(r["target"] for r in rooms) >= land.area:
        log["failure"] = "net_capacity"
        return []
    source = fingerprint([project, schedule, required])
    results = []
    for name, engine in sources.items():
        if method not in (name, "auto"):
            continue
        stream = engine.candidates(project, rooms, required, seed, inner, outer, intent)
        count, ranked = shortlist(stream, project, 6 if name == "growth" else 4)
        log["frames"][name] = count
        for raw, meta in ranked:
            params = {
                "inner": inner,
                "outer": outer,
                "strategy": strategy,
                "source": source,
                "seed": seed,
                "method": name,
                "intent": intent,
                "construction": meta,
            }
            row = {"method": name, "proposal": meta}
            log["attempts"].append(row)
            placed = place({"rooms": raw}, (0, 0, 0, False, False), inner / 2)
            if sorted(r["id"] for r in placed if r["kind"] != "corridor") != sorted(
                r["id"] for r in rooms
            ):
                raise ArithmeticError("Generation changed the room inventory")
            try:
                p = checked(project, detail(project, placed, params, required), required)
            except ValueError as exc:
                row["issues"] = [str(exc)]
                continue
            row.update(issues=p["issues"], digest=p["digest"], metrics=p["metrics"])
            if not p["issues"]:
                results.append(p)
    if not results:
        log["failure"] = "no_valid_detail" if log["attempts"] else "no_frontage"
    keep = []
    seen = set()
    for p in sorted(results, key=lambda r: r["metrics"]["design_cost"]):
        sig = p["metrics"]["structure"]
        if sig not in seen:
            seen.add(sig)
            keep.append(p)
    log["eligible"] = len(results)
    log["distinct"] = len(keep)
    if len(keep) <= 4:
        return keep
    # Preserve other feasible tradeoffs even if all four cheapest have one anatomy.
    remaining = keep[1:]
    archive = keep[:1]
    for objective in (
        lambda p: p["params"]["method"] == keep[0]["params"]["method"],
        lambda p: -p["metrics"]["holes"],
        lambda p: p["metrics"]["patient_max_m"] or 0,
    ):
        pick = min(remaining, key=objective)
        archive.append(pick)
        remaining.remove(pick)
    return archive


def revise(project, plan, room_id, action, required=()):
    if plan["version"] != VERSION:
        raise ValueError("Incompatible plan")
    return checked(project, change(project, plan, room_id, action, required), required)
