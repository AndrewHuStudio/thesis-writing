"""Single graph-to-floor search. Residuals and incomplete subproblems remain auditable."""

from time import perf_counter
from .unit_fit import proposal, split
from .coordination_graph import coordinate
from .yard_fit import assess, feedback
from .fit_detail import detail
from .building_review import audit
from .packing import Conflict
from .traffic import validate_graph


def make_offers(g, sizes, control, previous=None):
    offers = {}
    for k in sorted(split(g).keys() - {"public", "back"}):
        offers[k] = list((previous or {}).get(k, []))
        if any(
            d["result"]["status"] == "verified" and d.get("stretch") == control["stretch"]
            for d in offers[k]
        ):
            continue
        for second, stretch, cover in [(None, control["stretch"], False), ("N", 1.2, False)]:
            d = proposal(
                g,
                sizes,
                k,
                stretch,
                second,
                budget=control["local"],
                cover=cover,
                workers=8,
                first=True,
            )
            d["stretch"] = stretch
            offers[k].append(d)
            if d["result"]["status"] == "verified":
                break
    return offers


def replace_fit(offers, g, sizes, key, bound, second, budget, cover=True):
    if any(
        d["site"]["size"] == bound
        and d["site"].get("cover") == cover
        and list(d["ports"].values())[-1:] == [second]
        for d in offers[key]
    ):
        return
    row = proposal(
        g, sizes, key, second=second, bound=bound, budget=budget, cover=cover, workers=8, first=True
    )
    offers[key].append(row)


def assemble(p, g, sizes, result, pitch):
    yards, env = assess(g, result)
    if env["axis_holes"] or env["wall_cavities_m2"] or env["unassigned_m2"]:
        return dict(errors=["enclosure"], gaps=env["voids"], courts=yards)
    try:
        plan = detail(p, g, result, pitch)
    except Conflict as exc:
        return dict(errors=[str(exc)])
    plan["courts"] = yards
    check = audit(p, g, sizes, plan)
    return dict(plan=plan, check=check, errors=check["errors"])


def reembed(p, g, sizes, offers, retain, key, bound, budget):
    # Compare the actual finite inventory with the expanded inventory at an unchanged limit.
    trial = dict(limits={key: bound}, exact=True, retain=retain, budget=budget)
    before = coordinate(p, g, sizes, offers, **trial)
    steps = [before]
    if before["status"] != "INFEASIBLE":
        return steps
    for limits in [bound, bound[::-1]]:
        replace_fit(offers, g, sizes, key, limits, "E", budget)
        steps.append(offers[key][-1]["result"])
        if steps[-1]["status"] == "verified":
            steps.append(coordinate(p, g, sizes, offers, **trial))
            if "boxes" in steps[-1]:
                break
    return steps


def solve(p, g, sizes, control, previous=None):
    validate_graph(g)
    start = perf_counter()
    offers = make_offers(g, sizes, control, previous)
    events = []

    def finish(row):
        return row | dict(offers=offers, events=events, seconds=perf_counter() - start, control=control)

    for unit, items in offers.items():
        if not any(d["result"]["status"] == "verified" for d in items):
            return finish(dict(errors=[unit + " " + items[-1]["result"]["status"]]))
    wide = set()
    hint = None
    seen = set()
    excluded = []
    exact = False
    changed = set()
    regenerated = False
    for turn in range(control["rounds"]):
        result = coordinate(
            p,
            g,
            sizes,
            offers,
            budget=control["global"],
            workers=8,
            seed=control["seed"] + turn,
            exact=exact,
            clearance=control["clearance"] if not exact else 0,
            wide=wide if not exact else (),
            hint=hint,
            excluded=excluded,
        )
        event = dict(position=result)
        events.append(event)
        if "boxes" not in result:
            if not exact:
                exact = True
                hint = None
                continue
            if not regenerated:
                # When no position exists even on occupied contours, reopen units
                # with coupled receiving faces before requesting a topology edit.
                event["recomputed"] = {}
                for key, items in sorted(offers.items()):
                    if len(items[0]["ports"]) < 2:
                        continue
                    event["recomputed"][key] = len(items)
                    for f in ("N", "E"):
                        items.append(
                            proposal(
                                g,
                                sizes,
                                key,
                                1.22 if f == "N" else 1,
                                f,
                                cover=True,
                                workers=8,
                                first=True,
                                budget=control["local"],
                            )
                        )
                regenerated = True
                exact = False
                wide.clear()
                continue
            if result["status"] == "INFEASIBLE":
                return finish(dict(errors=["finite options exhausted"]))
            exact = False
            wide.clear()
            continue
        state = result["state"]
        token = tuple(tuple(r) for r in state.values())
        if token in seen:
            event["repeat"] = True
            excluded.append(state)
            continue
        seen.add(token)
        row = assemble(p, g, sizes, result, control["pitch"])
        event["errors"] = row["errors"]
        if not row["errors"]:
            return finish(row)
        gaps = event["gaps"] = row.get("gaps", [])
        conflicts = feedback(g, result, dict(voids=gaps))
        event["feedback"] = conflicts
        wide.update(conflicts)
        targets = {g["nodes"][k]["group"] for v in gaps for k in v["spaces"]} & offers.keys()
        updates = {}
        for key in sorted(targets - changed):
            updates[key] = len(offers[key])
            for direction, stretch in [("N", control["stretch"]), ("E", 1.2)]:
                d = proposal(
                    g,
                    sizes,
                    key,
                    stretch,
                    direction,
                    cover=True,
                    workers=8,
                    first=True,
                    budget=control["local"],
                )
                offers[key].append(d)
            changed.add(key)
        if updates:
            event["recomputed"] = updates
        hint = state if conflicts else None
        excluded.append(state)
        exact = turn == control["rounds"] - 2 and not changed
    return finish(
        dict(
            errors=["budget exhausted"]
            + (events[-1].get("errors") or [events[-1]["position"]["status"]])
        )
    )
