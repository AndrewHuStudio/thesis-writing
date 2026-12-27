"""Single-run coordination. A failed global trial cannot publish its partial geometry."""

from time import perf_counter
from .coordination_graph import coordinate
from .front_options import inventory, shortlist
from .unit_fit import split
from .traffic import validate_graph
from .edge_refit import revise
from .floor_check import assemble

REFIT_STEPS = 6


def linked_units(g, gaps):
    def owner(k):
        u = g["nodes"][k]["group"]
        return k if u in ("public", "back") else u

    hit = {owner(k) for gap in gaps for k in gap["spaces"]}
    expanded = set(hit)
    for e in g["relations"]:
        if e["type"] in {"door", "open", "window"} and e["level"] == "must":
            pair = {owner(e["a"]), owner(e["b"])}
            if hit & pair:
                expanded.update(pair)
    return expanded


def refit(p, g, s, position, first, control, seed, *, constrain=None, evaluate=assemble, concept=None, pressure=False):
    # Try the conflict footprint first, then its interface neighbours.
    # A broader metric solve preserves all existing edge orientations and incidences.
    from .floor_observation import compare, delta, measured
    from .refit_bounds import boundary_move
    from .traffic_refit import active, feedback, improve, observed as traffic_measure
    from .floor_concept import owner

    base, best = position, first
    joint=active(p,g) and concept is None
    if joint and not first["errors"]:
        return first,[]
    if first.get("plan") and first["plan"]["boxes"] != base["boxes"]:
        from .layer_patch import schedule
        base = base | dict(boxes=first["plan"]["boxes"], gates=schedule(first["plan"]))
    records = []
    touched = set()
    for step in range(REFIT_STEPS):
        gaps = best.get("gaps", [])
        if not gaps and not (joint and best.get("plan")):
            break
        scope = (step-1 if joint else step) % 3
        if not gaps and scope!=2:
            continue
        if scope == 0:
            extra = ()
        elif scope == 1:
            extra = linked_units(g, gaps)
        else:
            extra = {owner(g,k) for k in g["nodes"]} if joint else position["state"].keys()
        radius = (
            round(10 * (control["clearance"] or control["pitch"] / 2))
            if step < 3
            else round(10 * control["pitch"])
        )
        observed = measured(p, g, concept, best) if concept is not None else None
        boundary = None
        if observed and observed["protected_gap_m2"]:
            if not observed["unexplained_m2"]:
                break
            if scope == 0:
                boundary = boundary_move(g, s, base, gaps, observed, radius)
        key = (observed["pose"] if observed else None, tuple(tuple(x["bounds"]) for x in gaps),
               tuple(boundary["moving"] if boundary else sorted(extra)), radius)
        if key in touched:
            continue
        touched.add(key)
        if joint:
            base=base | dict(strip_risk=feedback(best) if scope==2 else {})
        trial = revise(
            p,
            g,
            s,
            base,
            gaps,
            control["local"],
            seed + step,
            radius,
            extra,
            control["pitch"],
            constrain=constrain,
            target=observed if pressure or (observed and observed["protected_gap_m2"]) else None,
            boundary=boundary,
        )
        rec = dict(position=trial, scope=scope, source_gaps=gaps)
        if joint:
            rec["strip_risk"]=base["strip_risk"]
        if observed:
            rec.update(source=observed["pose"], boundary=boundary)
            if "boxes" in trial:
                rec["delta"] = delta(base, trial)
        records.append(rec)
        if "boxes" not in trial or (trial["boxes"] == base["boxes"] and not trial.get("reference_grid")):
            continue
        row = evaluate(p, g, s, trial, control["pitch"], seed + step)
        rec.update(review=row)
        if concept is not None:
            if not compare(p, g, concept, best, row, rec):
                continue
            rec["accepted"] = True
            if not row["errors"]:
                return row, records
            best, base = row, trial
            if row["plan"]["boxes"] != trial["boxes"]:
                from .layer_patch import schedule
                base = trial | dict(boxes=row["plan"]["boxes"], gates=schedule(row["plan"]))
            continue
        if not row["errors"]:
            rec["accepted"] = True
            return row, records
        if joint:
            if row.get("plan"):
                old=traffic_measure(best,p,g,s)
                new=traffic_measure(row,p,g,s)
                rec.update(previous=old,measurement=new)
                if improve(old,new):
                    rec["accepted"]=True
                    best,base=row,trial
            continue
        if (
            row.get("gaps")
            and row["enclosure"]["unassigned_m2"] < best["enclosure"]["unassigned_m2"]
        ):
            best, base = row, trial
            rec["accepted"] = True
    return best, records


def solve(p, g, s, control, *, trace=None):
    validate_graph(g)
    start = perf_counter()
    offers = {}
    events = []

    def finish(row):
        return row | dict(
            offers=offers,
            events=events,
            seconds=perf_counter() - start,
            control=control,
        )

    for k in sorted(split(g).keys() - {"public", "back"}):
        offers[k] = inventory(g, s, k, control)
        if trace:
            trace("local", k, offers[k])
        if not shortlist(offers[k], 0):
            return finish(
                dict(errors=["missing_embedding", k, offers[k][-1]["result"]["status"]])
            )
    seen = set()
    previous = {}
    for turn in range(control["rounds"]):
        seed = control["seed"] + turn
        variant = turn // 2
        selected = {u: shortlist(opts, variant) for u, opts in offers.items()}
        pool = {k: [offers[k][i] for i in indices] for k, indices in selected.items()}
        sig = tuple(tuple(indices) for indices in selected.values())
        excluded = previous.setdefault(sig, [])
        q = coordinate(
            p,
            g,
            s,
            pool,
            budget=control["global"],
            workers=1,
            seed=seed,
            excluded=excluded,
            clearance=control["clearance"] if turn % 2 == 0 else 0,
        )
        event = dict(position=q, inventory=selected)
        events.append(event)
        row = None
        if "boxes" in q:
            excluded.append(q["state"])
            token = tuple((k, tuple(v)) for k, v in sorted(q["boxes"].items())) + tuple(
                tuple(x) for x in q["gates"].values()
            )
            if token in seen:
                event["errors"] = ["repeat"]
            else:
                seen.add(token)
                row = assemble(p, g, s, q, control["pitch"], seed)
                event.update(review=row, gaps=row.get("gaps", []), errors=row["errors"])
                if event["gaps"]:
                    row, repairs = refit(p, g, s, q, row, control, seed)
                    event["repairs"] = repairs
                    event["recomputed"] = sorted(
                        {k for r in repairs for k in r["position"]["affected"]}
                    )
        if trace:
            trace("global", turn, event)
        if row is not None and not row["errors"]:
            return finish(row)
    return finish(
        dict(
            errors=["budget exhausted"]
            + (events[-1].get("errors") or [events[-1]["position"]["status"]])
        )
    )
