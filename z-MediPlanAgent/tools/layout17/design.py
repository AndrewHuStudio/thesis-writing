"""Topology proposals -> precise hospital review -> constrained local or global revision."""

from tools.layout16.generate import search as single
from tools.layout16.topology import organize
from tools.layout_geometry.audit import fingerprint

from .generate import evaluate
from .grow import search
from .measure import distance, distinct, facts, mass, penalty
from .topology import intent, program, zone


def merit(p):
    return p["score"] + 2.3 * max(0, p["spine"] - 42) + 0.05 * p["passage"]


def rank(plans, count=1):
    unique = {}
    for p in sorted(plans, key=merit):
        unique.setdefault(p["signature"], p)
    pool = list(unique.values())
    if count == 1:
        return pool
    # Interleave shape and graph differences, independent of the clinical labels.
    result = []

    def vector(p):
        x, y, u, v = p["bounds"]
        return [
            p["turns"],
            p["branch"],
            p["gardens"] * 2.8,
            p["passage"] / 145,
            min(u - x, v - y) / 16,
            max(u - x, v - y) / 16,
        ]

    while pool:

        def value(t):
            if not result:
                return merit(t)
            variation = min(sum(abs(a - b) for a, b in zip(vector(t), vector(q))) for q in result)
            return merit(t) - 21 * variation

        pick = min(pool, key=value) if len(result) < 18 else pool[0]
        result.append(pick)
        pool.remove(pick)
    return result


def single_unit(c):
    r = single(c, organize(c, "ring"))
    if r["ok"]:
        p = r["plan"]
        for t in p["rooms"]:
            t["function_zone"] = zone(t)
        p["digest"] = fingerprint(p)
        r["facts"] = facts(r)
    return r | {"method": "Layout16 single unit"}


def choose(pool, count):
    selected = []
    for item in sorted(pool, key=lambda r: r["loss"]):
        if len(selected) >= count:
            break
        if all(
            distinct(item["plan"], x["plan"]) and distance(mass(item["plan"]), mass(x["plan"])) >= 0.16
            for x in selected
        ):
            selected.append(item)
    return selected


def design(c, g, count=1, budget=10, limit=10, samples=3, seed=0):
    if c["compact"]:
        r = single_unit(c)
        return ([r] if r["ok"] else []), r["trials"]
    trials = []
    pool = []
    selected = []

    for phase, pitch in enumerate([8.4, 8.1, 8.7]):
        # Retry with a new partition and service orientation when void or access checks fail.
        try:
            plans = search(c, g, budget, seed + phase * budget, pitch, beam=14 + phase * 2)
        except ValueError as e:
            trials.append({"pitch": pitch, "ok": False, "issues": [str(e)], "stage": "partition"})
            continue
        candidates = rank(plans, count)
        if not candidates:
            trials.append(
                {"pitch": pitch, "ok": False, "issues": ["no_buildable_placement"], "stage": "growth"}
            )
            continue
        failed = set()
        rear_cost = {}
        for i in range(min(len(candidates), limit)):

            def risk(p, failed=failed, rear_cost=rear_cost):
                return sum(
                    ((t["key"], t["host"], t["axis"]) in failed) + rear_cost.get((t["key"], t["host"]), 0)
                    for t in p["poses"]
                )

            index = min(range(len(candidates)), key=lambda j: j + 3 * risk(candidates[j]))
            item = candidates.pop(index)
            # Clinical units farther from registration may put the wait at a secondary entrance.
            reverse = [
                t["key"]
                for t in item["poses"]
                if t["key"] in g["clinical"] and t["chain"] and (i + seed + phase) % 3 == 1
            ]
            entry = {
                "phase": phase,
                "pitch": pitch,
                "seed": item["seed"],
                "signature": item["signature"],
                "reverse": reverse,
                "ok": False,
                "stage": "issued",
                "issues": [],
            }
            trials.append(entry)
            try:
                r = evaluate(c, g, item, reverse)
            except ValueError as e:
                entry["issues"] = [str(e)]
            else:
                entry.update(digest=r["plan"]["digest"], issues=r["issues"], ok=r["ok"])
                if r["ok"]:
                    f = facts(r)
                    loss = penalty(f, g)
                    entry.update(
                        loss=loss,
                        summary={
                            k: f[k]
                            for k in [
                                "walks_m",
                                "staff_wait",
                                "waste_public",
                                "circulation",
                                "straight_m",
                                "fissure_m2",
                            ]
                        },
                    )
                    if f["waste_public"]:
                        dirty = r["review"]["journeys"]["routes"]["waste"]
                        ids = {t["id"]: t for t in r["plan"]["rooms"]}
                        exposed = {
                            ids[t["target"]]["group"]
                            for t in dirty
                            if any(ids[k].get("zone") != "back" for k in t["rooms"][1:])
                        }
                        for node in item["poses"]:
                            if node["key"] in exposed:
                                rear_cost[(node["key"], node["host"])] = 2
                        entry["revision"] = {"owner": "topology", "separate_rear": sorted(exposed)}
                    pool.append(r | {"facts": f, "loss": loss, "method": "Layout17"})
                    selected = choose(pool, count)
                    if (
                        len(selected) >= count
                        and len(pool) >= samples
                        and not any(x["facts"]["waste_public"] for x in selected)
                    ):
                        break
            if entry["issues"]:
                for t in item["poses"][1:]:
                    if any(t["key"] in error for error in entry["issues"]) or t["chain"] > 0:
                        failed.add((t["key"], t["host"], t["axis"]))
                entry["feedback"] = {"owner": "topology", "avoid": sorted(failed)}
        if len(selected) >= count and not any(x["facts"]["waste_public"] for x in selected):
            break
    return [r | {"trials": trials} for r in selected], trials


def generate(raw, **kwargs):
    c = program(raw)
    g = intent(c, kwargs.pop("weights", None))
    selected, trials = design(c, g, **kwargs)
    if not selected:
        return {
            "ok": False,
            "case": c,
            "request": raw,
            "plan": None,
            "trials": trials,
            "issues": ["search_exhausted"],
        }
    return selected[0] | {"request": raw}
