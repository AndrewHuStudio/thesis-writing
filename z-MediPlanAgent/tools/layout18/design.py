"""Bounded exploration and revision with a ledger shared by every experimental arm."""

from copy import deepcopy

from tools.layout17.design import rank, single_unit
from tools.layout17.measure import distance, distinct, mass
from tools.layout17.topology import intent

from .geometry import issue, exposure, variants, turn_outward
from .growth import growth
from .judgment import compare, diagnose, measure
from .knowledge import apply_priors
from .units import assemble, coordinate, refine_transfer

MODELS = {"frequency": "Frequency", "mlp": "MLP", "gcn": "GCN", "full": "Frequency", "study": "Frequency"}
MODES = {"rules", "stats", "semantic", "reflect", *MODELS}


def preferences(c, mode):
    if mode == "rules":
        base = deepcopy(c)
        for t in base["schedule"]:
            t["desired"] = max(t["min_area"], min(t["max_area"], t["basis"]["load"]))
            t["aspect"] = 1.3
            t["basis"] = {"entry": 0.5, "affinity": {}, "source": "load"}
        return base
    return apply_priors(c)


def proposals(c, mode):
    if mode not in MODELS:
        return {"global": None, "local": {}, "links": []}
    from .relations import predict, predict_local, forces

    model = MODELS[mode]
    receipt = predict(c, model)
    local = {g: predict_local(c, g, model) for g in c["departments"]}
    links = forces(receipt, c)
    scale = max(1, sum(t[2] for t in links))
    return {
        "global": receipt,
        "local": local,
        "links": [(a, b, round(4 * w / scale, 6)) for a, b, w in links],
    }


def match_evidence(pred, p):
    if not pred["global"]:
        return {}
    from .relations import assess, bias

    return {
        "version": pred["global"]["version"],
        "input": pred["global"]["input_sha256"],
        "contact_support": bias(pred["global"], p["rooms"]),
        "global": assess(pred["global"], p),
        "local": {k: assess(q, p) for k, q in pred["local"].items()},
    }


def select(candidates, leader, count):
    if leader is None:
        return []
    chosen = [leader]
    for r in candidates:
        if len(chosen) >= count:
            break
        if all(
            distinct(r["plan"], s["plan"]) and distance(mass(r["plan"]), mass(s["plan"])) >= 0.16
            for s in chosen
        ):
            chosen.append(r)
    return chosen


def case_priority(work, key):
    return work["allocation"]["benefit"][key]


def choose_units(choices, work, revisit):
    result = {}
    for key, available in choices.items():
        profile = work["precedents"][key]
        specialty = work.get("specialties", {}).get(key)
        load = work["departments"][key]
        inside = load >= 6 and (specialty or profile["opposed_rate"] < 0.55)
        if load >= 6 and specialty and len(choices) > 1:
            # Large examination bays call for a shorter reach from the unit entrance.
            inside = case_priority(work, key) < max(case_priority(work, k) for k in choices)
        if revisit:
            inside = not inside
        mode = "middle" if inside and "middle" in available else "front"
        result[key] = available[mode]
    return result


def assess_one(result, pred):
    result["exposure"] = exposure(result["plan"])
    result["objectives"] = measure(result)
    result["feedback"] = diagnose(result)
    result["model_check"] = match_evidence(pred, result["plan"])
    return result


def revise_order(item, base, g):
    """Reorder surviving global ideas according to failures in actual travel, not their labels."""
    extra = 0
    for _, reason, affected in base["feedback"]:
        if reason == "reorient_arrival":
            extra += item["access_cost"] * 2.5
        if reason == "share_or_turn_gallery":
            extra += item["passage"] * 0.22 + max(0, item["spine"] - 40) * 3
        if reason == "separate_handoff":
            old = base["plan"]["growth"]["poses"]
            groups = {t["group"] for t in base["plan"]["rooms"] if t["id"] in affected}
            hosts = {(p["key"], p["host"]) for p in old if p["key"] in groups}
            extra += sum(15 for p in item["poses"] if (p["key"], p["host"]) in hosts)
        if reason == "reverse_exposed_side":
            extra -= 3 * item["projected"]["open_bays"]
    return item["score"] + extra


def explore(
    c, *, mode="full", seed=0, budget=8, limit=5, count=1, weights=None, keep=None, prediction=None
):
    if mode not in MODES or min(budget, limit, count) < 1:
        raise ValueError("Unsupported mode or empty exploration budget")
    if c["compact"]:
        r = single_unit(c)
        if r["ok"]:
            assess_one(r, {"global": None})
        return ([r] if r["ok"] else []), {"trials": r["trials"], "bypass": "Layout16 compact unit"}
    work = preferences(c, mode)
    g = intent(c, weights)
    informed = mode not in ("rules", "stats")
    revision = mode in ("reflect", "full", "study")
    pref = g if informed else g | {"links": {}}
    pred = proposals(c, mode)
    if prediction is not None:
        from tools.layout_geometry.audit import fingerprint

        if fingerprint(pred) != fingerprint(prediction):
            raise ValueError("Stale or unauthorised topology evidence")
    trials, pool = [], []
    log = {"trials": trials, "prediction": pred, "mode": mode, "phases": [], "organization": g}
    leader = None
    for phase, pitch in enumerate([8.4, 8.1, 8.7]):
        try:
            pods, setup = assemble(work, g, pitch)
            setup["rear"] = coordinate(pods, c, g)
            if informed:
                setup["transfer"] = refine_transfer(pods, c)
            choices = variants(pods, work, g, pred["local"]) if informed else {}
        except ValueError as exc:
            trials.append({"ok": False, "stage": "partition", "pitch": pitch, "issues": [str(exc)]})
            continue
        ideas = growth(c, pref, pods, pitch, seed + phase * budget, budget, pred["links"], informed)
        if not ideas:
            trials.append(
                {"ok": False, "stage": "growth", "pitch": pitch, "issues": ["no_buildable_placement"]}
            )
            continue
        candidates = (
            rank(ideas, count) if count > 1 else list({t["signature"]: t for t in reversed(ideas)}.values())
        )
        if count == 1:
            candidates.sort(key=lambda x: x["score"])
        log["phases"].append({"pitch": pitch, "setup": setup, "candidates": candidates.copy()})
        local = None
        for i in range(limit):
            if not candidates and local is None:
                break
            revisit = local is not None
            if revisit:
                item, local = local, None
            else:
                if leader and revision and count == 1:
                    candidates.sort(key=lambda p: revise_order(p, leader, g))
                item = candidates.pop(0)
            choice = choose_units(choices, work, revisit)
            if informed:
                choice = turn_outward(pods, item, choice)
            detail = {k: t[1] for k, t in choice.items()}
            index = len(trials) + 1
            step = {
                "index": index,
                "stage": "local" if revisit else "growth_issue",
                "parent": leader["plan"]["digest"] if leader else None,
                "item": item,
                "changes": detail,
                "ok": False,
                "issues": [],
            }
            trials.append(step)
            try:
                result = issue(c, g, pods, item, choice)
            except ValueError as e:
                step.update(issues=[str(e)], decision=compare(None, None))
                continue
            step.update(issues=result["issues"], ok=result["ok"], digest=result["plan"]["digest"])
            if not result["ok"]:
                step["decision"] = compare(None, None)
                if keep:
                    keep(index, result)
                continue
            assess_one(result, pred)
            result.update(
                method="Layout18/" + mode, index=index, decisions={"units": detail, "setup": setup}
            )
            decision = compare(leader["objectives"] if leader else None, result["objectives"])
            if leader and not revision:
                decision = {"adopt": False, "reason": "fixed_first_feasible"}
            step.update(decision=decision, objectives=result["objectives"], feedback=result["feedback"])
            if keep:
                keep(index, result)
            pool.append(result)
            if decision["adopt"]:
                leader = result
            if (
                revision
                and not revisit
                and result is leader
                and result["feedback"]
                and len(pool) == 1
                and any("middle" in modes for modes in choices.values())
            ):
                local = item
        if leader:
            break
    selected = select(pool, leader, count)
    log["selection"] = [r["index"] for r in selected]
    log["termination"] = "budget_or_pool" if selected else "exhausted"
    if not selected:
        log["feedback"] = {
            "owner": "analyst" if all(t["stage"] == "partition" for t in trials) else "topology",
            "action": "recheck_capacity_or_relationships",
            "relaxed": [],
        }
    return selected, log
