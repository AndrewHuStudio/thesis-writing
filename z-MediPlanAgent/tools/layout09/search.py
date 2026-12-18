"""Bidirectional perimeter and catchment search under the existing V2 adoption contract."""

from collections import Counter
from random import Random
from time import perf_counter
import shapely as sh
from core.tools import ToolError
from tools.layout07 import value
from tools.layout07.assembly import oriented_site
from tools.layout07.network import review
from tools.layout08.clusters import districts
from tools.layout08.search import build
from .site import fit
from tools.layout_geometry.audit import fingerprint
from tools.layout_units import service_project
from .frame import preliminary, partition, geometry, loss
from .services import staff
from .response import pools

SEED = 91031


def focus(z, pools, winner, step):
    """Return a measured long journey to its department. Re-open the two opposite banks."""
    hall = winner["worst_hall"]
    i = next(k for k, p in enumerate(z.pods) if p.hall.id == hall)
    pod = z.pods[i]
    ids = {r.id for r in pod.members if r.kind == "consultation"}

    def radius(p):
        x, _, u, _ = dict(p.parts)[hall]
        return max(
            (abs(x + u - s - t) * 0.5 + (a + b) * 0.5) / 1000 for k, (s, a, t, b) in p.parts if k in ids
        )

    updated = pools.copy()
    updated[i] = sorted(pools[i], key=radius)[:3]
    step.update(
        hall=hall,
        candidate=winner["candidate"],
        from_m=winner["internal_max"][hall],
        frontages=[p.width for p in updated[i]],
    )
    return updated


def queue(z, choices, rear, domain, log, rng, service, cycle=0):
    from .shoulder import overhead

    samples = [[], []]
    for j, method in enumerate([partition, overhead]):
        if j and len(choices) < 3:
            continue
        for i in range((330 if not j else 440) if cycle else (950 if not j else 1350)):
            block = method(z, choices, rear, rng, cycle)
            if block:
                samples[j].append((preliminary(block, z), block))
    log["tested"] = sum(map(len, samples))
    log["distributions"] = list(map(len, samples))
    ranked = []
    for _, b in [
        t for batch in samples for t in sorted(batch, key=lambda t: t[0])[: (26 if cycle else 85)]
    ]:
        m = geometry(b, z)
        if not m:
            log["rejected"]["hole_or_overlap"] += 1
            continue
        b.note["outline"] = m
        ranked.append((loss(m) - 7 * int("controlled_side" in b.note), b))
    placed = []
    for score, b in sorted(ranked, key=lambda t: t[0]):
        place = fit(b, z, service, domain)
        if not place:
            log["rejected"]["site"] += 1
            continue
        penalty, origin, rotation = place
        placed.append((score + penalty * 0.62, b, origin, rotation))
        if len(placed) >= (6 if cycle else 20):
            break
    if not cycle and len(placed) < 5 and service.get("fixed_objects"):
        from .reserve import around

        placed.extend(around(z, choices, rear, service, domain, log))
    return sorted(placed, key=lambda r: r[0])


def preference(m, s):
    return round(
        0.5 * m["median_m"]
        + 0.9 * m["longest_m"]
        + 0.23 * m["exterior_approach_m"]
        + 0.65 * m.get("staff", {}).get("via_wait", 0)
        + 1.55 * (m["clinics"] - m["external_clinics"])
        + 150 * m["traffic_share"]
        + 135 * s["setback_fraction"]
        + 62 * s["excess"]
        + 1.2 * s["slit8"]
        + 3 * s["slit1"]
        + 0.14 * s.get("unassigned", 0)
        + 1.8 * s["steps"]
        + 0.2 * (m["extended"]["longest_m"] if m.get("extended") else 0),
        3,
    )


def explore(project, brief, pins, decision):
    start = perf_counter()
    service = service_project(project, brief)
    if not service.get("layout_site", {}).get("buildable_areas"):
        raise ToolError("missing_input", "Setback envelope required for Layout09")
    domain = oriented_site(service["layout_site"] | dict(fixed=project.get("fixed_objects", [])))
    if domain.is_empty:
        raise ToolError("no_buildable_area", "Empty site after fixed objects")
    sh.prepare(domain)
    z = districts(service, brief)
    log = dict(generator="layout09", seed=SEED, tested=0, attempts=[], rejected=Counter(), response={})
    rear = staff(z)
    choices = pools(z, service["waiting_units"], rear, log["response"])
    log["sections"] = len(rear)
    rng = Random(SEED)
    candidates = queue(z, choices, rear, domain, log, rng, service) if all(choices) and rear else []
    selected = []
    seen = set()
    limit = 14 if len(z.rooms) <= 70 else 9
    while candidates and len(log["attempts"]) < limit and len(selected) < 7:
        priority, block, origin, rot = candidates.pop(0)
        sig = fingerprint([block.parts, origin, rot])
        if sig in seen:
            continue
        seen.add(sig)
        attempt = dict(design=block.note, priority=priority)
        log["attempts"].append(attempt)
        try:
            record = build(block, z, origin, rot, brief)
            if issues := review(record, project, brief, pins):
                attempt.update(status="rejected", issues=issues)
                continue
        except ToolError as err:
            attempt.update(status=err.code, error=str(err))
            continue
        m = record["metrics"]
        m.update(
            cost=value(m),
            preference=preference(m, block.note["outline"]),
            policy="layout09",
            candidate=len(selected) + 1,
        )
        attempt.update(status="eligible", candidate=m["candidate"])
        selected.append(record)
        if len(selected) == 3 and not service.get("fixed_objects"):
            best = min((r["metrics"] for r in selected), key=lambda v: v["preference"])
            step = log["feedback"] = dict(rejected=Counter())
            revised = focus(z, choices, best, step)
            fresh = queue(z, revised, rear, domain, step, rng, service, cycle=1)
            candidates = fresh[:2] + candidates + fresh[2:]
    log["elapsed_s"] = round(perf_counter() - start, 3)
    return dict(
        **pins,
        source_sha256=fingerprint([project, brief]),
        decision=decision,
        alternatives=selected,
        comparison=sorted([r["metrics"] for r in selected], key=lambda m: m["preference"]),
        journal=log,
    )
