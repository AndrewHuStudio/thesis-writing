"""Joint inference of room cuts, the hierarchy of portals and feasible site transforms."""

from collections import Counter, defaultdict
from random import Random
from time import perf_counter

import numpy as np
import shapely as sh

from core.tools import ToolError
from tools.layout_design import polygon_data
from tools.layout_geometry.audit import fingerprint
from tools.layout_units import service_project
from tools.layout07.fabric import Fabric
from tools.layout07.assembly import oriented_site
from tools.layout07.search import lattice
from tools.layout07.network import compile_patch, review
from tools.layout07 import value
from .clusters import districts, options
from .assembly import combine
from .commons import grow

SEED = 8031


def pose(array, turn):
    x, y = array.T
    return np.stack([(x, y), (-y, x), (-x, -y), (y, -x)][turn], axis=1)


def locate(block, z, domain, bound):
    """Vectorized two-dimensional translation of the actual rectangle tiling, with quarter turns."""
    west, south, east, north = domain.bounds
    plain = domain.equals(domain.envelope)
    arr = np.array([b for _, b in block.parts]) * 0.001
    centers = np.array([np.mean(v, axis=0) for v in block.outside.values()]) * 0.001
    anchors = {v["id"]: v["point"] for v in z.roles.values()}
    targets = np.array([anchors[k] for k in block.outside])
    winner = None
    for turn in range(4):
        u, v = pose(arr[:, :2], turn), pose(arr[:, 2:], turn)
        low, high = np.minimum(u, v), np.maximum(u, v)
        a, b = low.min(axis=0)
        c, d = high.max(axis=0)
        if c - a > east - west or d - b > north - south:
            continue
        desired = targets - pose(centers, turn)
        x, y = desired[0]
        xs = lattice(west - a, east - c, x)
        ys = lattice(south - b, north - d, y)
        x, y = [s.ravel() for s in np.meshgrid(xs, ys)]
        costs = sum(np.hypot(x - i, y - j) * (1 if t == 0 else 0.18) for t, (i, j) in enumerate(desired))
        keep = np.flatnonzero(costs < bound)
        if not plain and len(keep):
            keep = keep[np.argsort(costs[keep])]
            # Try closest placements against the exact setback, progressively discard invalid ones.
            for j in np.argsort(-np.prod(high - low, axis=1)):
                p, q = low[j]
                r, s = high[j]
                mask = sh.covers(domain, sh.box(x[keep] + p, y[keep] + q, x[keep] + r, y[keep] + s))
                keep = keep[mask]
                if not len(keep):
                    break
        if len(keep):
            k = keep[np.argmin(costs[keep])]
            bound = float(costs[k])
            winner = (bound, [float(x[k]), float(y[k])], turn)
    return winner


def build(block, z, origin, rotation, brief):
    f = Fabric(z)
    f.names = block.names
    for a, b in block.links:
        f.connect(a, b)

    def world(points):
        return np.round(pose(np.asarray(points).reshape(-1, 2), rotation) / 1000 + origin, 3)

    units = defaultdict(list)
    for (k, _), poly in zip(block.parts, sh.box(*world([b for _, b in block.parts]).reshape(-1, 4).T)):
        units[k].append(poly)
    for k in sorted(units):
        if not k.startswith("pod"):
            continue
        for service in ("returnway", "work_link"):
            if service in units:
                wall = sh.union_all(units[k]).boundary & sh.union_all(units[service]).boundary
                if any(g.length >= 2 for g in sh.get_parts(wall)):
                    f.connect(k, service)
    union = {}
    rect = {}
    for key, regions in units.items():
        g = sh.union_all(regions).simplify(0)
        if g.geom_type != "Polygon" or g.interiors:
            raise ToolError("disconnected_cell", key)
        if g.equals(g.envelope):
            rect[key] = list(g.bounds)
        else:
            union[key] = dict(polygon=polygon_data(g))
    return dict(
        patch=compile_patch(f, brief),
        boxes=rect,
        unions=union,
        exteriors={k: world(v).tolist() for k, v in block.outside.items()},
        design=block.note | dict(origin=origin, turn=rotation),
    )


def priority(block, z, focus):
    demand = {r.hall.id for r in z.pods}
    centroids = {k: ((x + u) / 2, (y + v) / 2) for k, (x, y, u, v) in block.parts}
    x, y = centroids["foyer"]
    distances = [
        (abs(x - centroids[k][0]) + abs(y - centroids[k][1])) / 1000 + (focus or {}).get(k, 0)
        for k in sorted(demand)
    ]
    a, b, c, d = np.asarray([r for _, r in block.parts]).T
    gross = sum((c - a) * (d - b)) / 1e6
    envelope = (max(c) - min(a)) * (max(d) - min(b)) / 1e6
    return float(
        max(distances)
        + sum(distances) / len(demand) * 0.3
        + 0.012 * gross
        + 46 * (1 - gross / envelope)
        - 3 * sum(bool(v) for v in block.note.get("infill", {}).get("taps", []))
        + 0.24 * sum(v["score"] for v in block.note["cells"].values())
    )


def candidates(z, pools, domain, rng, stats, focus=None):
    queue = []
    for j in range(104 if len(pools) <= 4 else 64):
        chosen = [rng.choice(pool[: min(len(pool), 6)]) for pool in pools]
        block = grow(z, chosen, rng) if j % 4 else combine(z, chosen, rng, (j % 5) / 4)
        if not block:
            continue
        queue.append((priority(block, z, focus), block))
    ranked = []
    stats["tested"] += len(queue)
    for e, block in sorted(queue, key=lambda p: p[0]):
        mass = sh.union_all(sh.box(*np.asarray([b for _, b in block.parts]).T))
        if mass.geom_type != "Polygon" or any(
            sh.Polygon(r).buffer(-2990).is_empty for r in mass.interiors
        ):
            stats["rejected"]["disconnected_or_sliver"] += 1
            continue
        result = locate(block, z, domain, 1e6)
        if not result:
            stats["rejected"]["setback"] += 1
            continue
        approach, origin, turn = result
        ranked.append((e + approach, block, origin, turn))
        if len(ranked) >= 18:
            break
    ranked.sort(key=lambda p: p[0])
    # Preserve an alternative access topology in the expensive verification budget.
    if len(z.pods) <= 4 and ranked:
        angled = next(
            (
                i
                for i, (_, b, _, _) in enumerate(ranked)
                if any("elbow" in c for c in b.note["cells"].values())
            ),
            None,
        )
        if angled:
            ranked.insert(1, ranked.pop(angled))
    return ranked


def explore(project, brief, pins, decision):
    started = perf_counter()
    service = service_project(project, brief)
    if not service.get("layout_site", {}).get("buildable_areas"):
        raise ToolError("missing_input", "Need a setback envelope for Layout08")
    domain = oriented_site(service["layout_site"] | dict(fixed=project.get("fixed_objects", [])))
    if domain.is_empty:
        raise ToolError("no_buildable_area", "Empty site after fixed objects")
    sh.prepare(domain)
    rng = Random(SEED)
    z = districts(service, brief)
    stats = dict(generator="layout08", seed=SEED, attempts=[], tested=0, rejected=Counter(), cells={})
    pools = []
    for i, p in enumerate(z.pods):
        choices = options(i, p)
        from .portals import capacity

        unit = next(u for u in service["waiting_units"] if u["hall"] == p.hall.id)
        preferred = []
        other = []
        for choice in choices:
            n = capacity(choice, p, unit)
            (preferred if n >= unit["minimum_seats"] else other).append(choice)
            if len(preferred) >= 6:
                break
        stats["cells"][p.hall.id] = dict(
            found=len(choices), screened=len(preferred) + len(other), ready=len(preferred)
        )
        pools.append(preferred or other)
    queue = candidates(z, pools, domain, rng, stats) if all(pools) else []
    if not all(pools):
        stats["rejected"]["local_partition"] += 1
    selected = []
    tried = set()
    limit = 14 if len(z.rooms) <= 70 else 9
    while queue and len(stats["attempts"]) < limit and len(selected) < min(limit, 6):
        estimate, block, origin, turn = queue.pop(0)
        sign = fingerprint([block.parts, origin, turn])
        if sign in tried:
            continue
        tried.add(sign)
        attempt = dict(design=block.note, estimate=round(estimate, 2))
        stats["attempts"].append(attempt)
        try:
            record = build(block, z, origin, turn, brief)
            if issues := review(record, project, brief, pins):
                attempt.update(status="rejected", issues=issues)
                continue
        except ToolError as err:
            attempt.update(status=err.code, error=str(err))
            continue
        m = record["metrics"]
        m.update(candidate=len(selected) + 1, cost=value(m), policy="layout08")
        m["preference"] = round(
            m["cost"]
            - 1.15 * m["exterior_approach_m"]
            + 62 * (1 - m["fill"])
            + 0.6 * m.get("staff", {}).get("via_wait", 0),
            3,
        )
        if "feedback" in block.note:
            m["feedback"] = dict(
                parent=1, delta_longest=round(m["longest_m"] - selected[0]["metrics"]["longest_m"], 3)
            )
        selected.append(record)
        attempt.update(status="eligible", candidate=m["candidate"])
        if len(selected) == 1:
            updated = candidates(z, pools, domain, rng, stats, m["internal_max"])
            for _, new, _, _ in updated[:2]:
                new.note["feedback"] = dict(parent=1, load=m["internal_max"])
            queue[:0] = updated[:2]
    stats["elapsed_s"] = round(perf_counter() - started, 3)
    return dict(
        **pins,
        source_sha256=fingerprint([project, brief]),
        decision=decision,
        alternatives=selected,
        comparison=sorted([r["metrics"] for r in selected], key=lambda m: m["preference"]),
        journal=stats,
    )
