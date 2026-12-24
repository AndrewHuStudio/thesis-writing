"""Bounded trials and local redesign; keep failures and rejected alternatives."""

from copy import deepcopy
import networkx as nx
from .assembly import assemble as solve
from .validation import measure, protected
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

    def signature(group, edges):
        return (
            tuple(frozenset(h["rooms"]) for h in group["hubs"]),
            {frozenset(pair) for pair in edges if set(pair) <= members},
        )

    if signature(old, org["direct"]) == signature(replacement, direct):
        raise Conflict(
            "通行关系与原图相同。更名、同一段内换序、反写或重复直通门均无效。必须改变实际分段归属或直连房间对",
            name,
        )
    if len({frozenset(edge) for edge in direct}) != len(direct):
        raise Conflict("duplicate direct door", name)
    return changed


def internal_edges(plan, group):
    ids = {k for k, v in plan["groups"].items() if v == group}
    return sorted(
        sorted([d["a"], d["b"]]) for d in plan["doors"] if d["kind"] != "window" and {d["a"], d["b"]} <= ids
    )


def redesign_check(project, previous, plan, group):
    if protected(previous, group) != protected(plan, group):
        raise Conflict("protected object modified", group)

    def local(p):
        graph = nx.Graph()
        for k, g in p["groups"].items():
            if g == group:
                graph.add_node(k, use=project["rooms"].get(k, {}).get("name", p["kinds"][k]))
        for d in p["doors"]:
            if d["a"] in graph and d["b"] in graph:
                graph.add_edge(d["a"], d["b"], kind=d["kind"])
        return graph

    if nx.is_isomorphic(
        local(previous), local(plan), node_match=lambda a, b: a == b, edge_match=lambda a, b: a == b
    ):
        raise Conflict("unchanged internal graph", group)
    moved = [
        k
        for k in project["rooms"]
        if previous["groups"].get(k) == group and previous["boxes"][k] != plan["boxes"][k]
    ]
    if not moved:
        raise Conflict("unchanged room placement", group)
    return sorted(moved)


def summary(result):
    evidence = "transfer" if "transfer" in result else "reachable"
    return {k: result[k] for k in ("net", "traffic_ratio", "footprint", evidence, "plan_id")}


def study(project, org, controls, previous=None, editable=None, *, reveal=False):
    trials = []
    alternatives = []
    for control in controls:
        trial = dict(control=control)
        trials.append(trial)
        try:
            if "centres" in org:
                from .coordination import readback
                from .skeleton import solve as joint

                trial["trace"] = []
                other = []
                plan = joint(project, org, control, trial["trace"], other)
                if reveal:
                    alternatives.extend((len(trials), control, q) for q in other)
                trial["plan"] = plan
                readback(project, org, trial)
            else:
                plan = solve(project, org, **control, previous=previous, editable=editable)
            if previous:
                trial["moved"] = redesign_check(project, previous, plan, editable)
            check = measure(project, org, plan)
            trial.update(plan=plan, metrics=summary(check), errors=check["errors"])
            if not trial["errors"] and any(
                x.get("metrics", {}).get("plan_id") == check["plan_id"] for x in trials[:-1]
            ):
                trial["errors"].append("duplicate geometry")
        except Conflict as exc:
            trial["errors"] = [str(exc)]
    for src, control, plan in alternatives:
        if len(trials) >= 6:
            break
        row = {"control": control, "plan": plan, "from_trial": src, "trace": []}
        readback(project, org, row)
        if all(row["metrics"]["plan_id"] != x.get("metrics", {}).get("plan_id") for x in trials):
            trials.append(row)
    return trials
