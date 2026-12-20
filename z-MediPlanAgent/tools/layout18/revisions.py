"""Turn Reviewer evidence into a version-pinned Topology brief and bounded Layout trials."""

from core.tools import ToolError
from tools.layout10.agents import current
from tools.layout10.agents_design import PRE
from tools.layout_geometry.audit import fingerprint
from tools.reviewer.changes import requests, signature
from tools.reviewer.scene import validate

from .design import assess_one
from .judgment import compare
from .repair import rebuild


def organize_revision(args, read):
    versions, _, program, org, study, selection, review = current(read, *PRE, "study", "selection", "review")
    if versions["review"] != args["repair_review"] or review["verdict"] != "revise":
        raise ToolError("stale_review", "需要当前退回版本。")
    i = selection["candidate"] - 1
    view = review["metrics"].get("scene")
    changes = review["metrics"].get("requests")
    if not view or not changes:
        raise ToolError("missing_evidence", "缺少穿候诊或洁污接触证据，请先复核。")
    validate(view)
    if (view["planId"] != selection["digest"] or review["selected"] != view["planId"]
            or fingerprint(study["plans"][i]) != view["planId"] or view["sources"] != review["sources"]
            or view["briefId"] != fingerprint(program["case"]) or changes != requests(view)):
        raise ToolError("stale_review", "退回的空间和路径与选案不一致。")
    if args["forms"] != org["forms"] or args["weights"] != org["options"][org["forms"][0]]["weights"]:
        raise ToolError("changed_intent", "定向改案需保留原构思和权重。")
    repair = repair_targets(view, changes, versions)
    return org | dict(decision=args["decision"], options=org["options"] | {"repair": repair})


def repair_targets(view, changes, versions):
    routes = {r["id"]: r for r in view["routes"]}
    lanes, transfers = {}, []
    for q in changes:
        ev = q["evidence"]
        first = routes[ev["routeIds"][0]]
        if q["code"] == "staff_wait":
            for hall in ev["roomIds"]:
                lanes.setdefault(hall, []).append(first["target"])
        else:
            transfers.append(dict(target=first["target"], exit=first["doorIds"][-1]))
    repair = dict(versions=versions, planId=view["planId"], sceneId=view["sceneId"],
                  issues=[q["issue_id"] for q in changes], lanes=lanes, transfers=transfers)
    return repair


def baseline(read, sources, repair):
    refs = repair["versions"]
    archived = read(["study", "selection", "review"])
    versions = sources | {k: v[0] for k, v in archived.items()}
    if versions != refs | {"organization": refs["organization"] + 1}:
        raise ToolError("stale_review", "任务、原选案或退回版本已变动。")
    i = archived["selection"][1]["candidate"] - 1
    p = archived["study"][1]["plans"][i]
    scene = archived["review"][1]["metrics"]["scene"]
    if fingerprint(p) != repair["planId"] or scene["sceneId"] != repair["sceneId"]:
        raise ToolError("stale_review", "原方案或复核几何已变动。")
    return p, scene


def refine(read, sources, approved, options, form):
    repair = options["repair"]
    p, before = baseline(read, sources, repair)
    return refine_plan(approved, options, form, p, before)


def refine_plan(approved, options, form, p, before):
    repair = options["repair"]
    base = before["metrics"]
    history = []
    valid = []
    # Split outwards first, then reclaim depth within the original envelope.
    trials = [(2.7, 0, 0), (2.1, 1.35, 1.05), (2.1, 1.35, .30)] if repair["lanes"] else [(0, 0, 0)]
    connect = []
    for index, (width, inset, trim) in enumerate(trials, 1):
        if connect:
            trim = 1.05
        row = dict(index=index, width=width, inset=inset, trim=trim, ok=False, issues=[], selected=False)
        history.append(row)
        try:
            r = rebuild(approved, options[form], p, repair["lanes"], repair["transfers"],
                        width, inset, trim, connect)
        except ValueError as exc:
            row["issues"] = [str(exc)]
            continue
        if not r["ok"]:
            row["issues"] = r["issues"]
            continue
        trips = [dict(role=k, target=t["target"]) for k, rows in r["review"]["journeys"]["routes"].items()
                 for t in rows]
        if signature(before) != signature({"routes": trips}):
            row["issues"] = ["changed_route_coverage"]
            continue
        assess_one(r, options.get("evidence", {"global": None}))
        m = r["objectives"]
        vote = compare(base, m)
        row.update(ok=True, objectives=m, decision=vote, patientM=r["facts"]["walks_m"])
        if vote["veto"] or any(m[k] > base[k] for k in ("staff_wait", "clean_pairs", "waste_public", "blind")):
            continue
        remaining = m["staff_wait"] + m["clean_pairs"]
        if m["staff_wait"] and index == 2:
            row["through"] = [dict(target=t["target"], rooms=t["rooms"], doors=t["doors"])
                              for t in r["review"]["journeys"]["routes"]["staff"]
                              if set(t["rooms"]).intersection(repair["lanes"])]
            connect = sorted({k for t in row["through"] for k in t["rooms"] if k in repair["lanes"]})
        if remaining < base["staff_wait"] + base["clean_pairs"]:
            valid.append(((remaining, row["patientM"], index), r, row))
            if index >= 2 and not remaining:
                break
    if not valid:
        reasons = [t["issues"][:3] or t["decision"]["losses"] for t in history]
        raise ToolError("revision_failed", f"未得到可复验的改案，保留原案并返回组织阶段。{reasons}")
    _, chosen, record = min(valid, key=lambda item: item[0])
    record["selected"] = True
    return [chosen], dict(trials=history, repair=repair, edits=chosen["edits"])


def recheck(read, repair, plan, scene):
    from tools.reviewer.changes import verify

    rev, prior = read(["review"])["review"]
    if (rev != repair["versions"]["review"] or prior["verdict"] != "revise"
            or prior["metrics"]["scene"]["sceneId"] != repair["sceneId"]
            or plan.get("parent") != repair["planId"] or scene["planId"] == repair["planId"]):
        raise ToolError("stale_review", "改案未对应原退回版本。")
    return verify(prior["metrics"]["scene"], scene, prior["metrics"]["requests"])
