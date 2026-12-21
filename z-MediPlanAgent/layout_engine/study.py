"""Bounded trials and local redesign; keep failures and rejected alternatives."""

from copy import deepcopy
from .floor import solve
from .review import measure, protected, geometry_id
from .packing import Conflict


def replace_group(org, replacement, direct):
    changed = deepcopy(org)
    name = replacement["name"]

    def roomset(group):
        return {k for h in group["hubs"] for k in h["rooms"]}

    groups = {g["name"]: g for g in org["groups"]}
    if name not in groups:
        raise Conflict("unknown group", name)
    old = groups[name]
    members = roomset(old)
    if roomset(replacement) != members or any(a not in members or b not in members for a, b in direct):
        raise Conflict("local membership must remain unchanged", name, *sorted(members))
    fixed = [edge for edge in org["direct"] if not set(edge) & members]
    changed["groups"] = [g if g["name"] != name else replacement for g in org["groups"]]
    changed["direct"] = fixed + direct
    if changed == org:
        raise Conflict("identical intent", name)
    return changed


def internal_edges(plan, group):
    ids = {k for k, v in plan["groups"].items() if v == group}
    return sorted(
        sorted([d["a"], d["b"]]) for d in plan["doors"] if d["kind"] != "window" and {d["a"], d["b"]} <= ids
    )


def summary(result):
    return {k: result[k] for k in ("net", "traffic_ratio", "footprint", "indoor", "issues", "plan_id")}


def study(project, org, controls, previous=None, editable=None):
    trials = []
    for control in controls:
        trial = dict(control=control)
        trials.append(trial)
        try:
            plan = solve(project, org, **control, previous=previous, editable=editable)
            if previous:
                if protected(previous, editable) != protected(plan, editable):
                    raise Conflict("protected object modified", editable)
                if geometry_id(previous) == geometry_id(plan) or internal_edges(
                    previous, editable
                ) == internal_edges(plan, editable):
                    raise Conflict("unchanged internal graph", editable)
            check = measure(project, org, plan)
            trial.update(plan=plan, metrics=summary(check), errors=check["errors"])
            if not trial["errors"] and any(
                x.get("metrics", {}).get("plan_id") == check["plan_id"] for x in trials[:-1]
            ):
                trial["errors"].append("duplicate geometry")
        except Conflict as exc:
            trial["errors"] = [str(exc)]
    return trials
