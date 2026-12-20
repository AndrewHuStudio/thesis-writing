"""Match issues by actual service targets. Never infer improvements on lost coverage."""

from collections import Counter, defaultdict

from core.feedback import issue_id
from tools.reviewer.changes import signature


def coverage(report):
    total = len(report["routes"])
    controls = sum(r["role"] == "main_counter" for r in report["routes"])
    return dict(all_tasks=total, main_counter_controls=controls, excluding_controls=total-controls,
                skipped=len(report["skipped"]))


def shared_distance(report):
    counts = Counter(r["role"] for r in report["routes"])
    return [dict(roles=row["roles"], metres=round(row["sharedM"], 3),
                 tasks_by_role={role: counts[role] for role in row["roles"]},
                 scope="两类各自全部室内任务的路径先分别求并集，再取交集长度。统计覆盖全楼层，不限于候诊区或穿候诊任务。")
            for row in report["contacts"]]


def comparison(before, after):
    def rooms(view):
        return {(r["id"], r["group"], r["kind"], r["name"]) for r in view["rooms"]}

    def tasks(view):
        return Counter((r["role"], r["target"], tuple(s for s in r["stops"] if s not in r["entryIds"]))
                       for r in view["routes"])

    result = dict(before=before["sources"], after=after["sources"],
                  beforePlan=before["planId"], afterPlan=after["planId"])
    reasons = []
    if before["method"] != after["method"] or before["frame"] != after["frame"]:
        reasons.append("changed_frame_or_method")
    if before["sources"].get("design_brief") != after["sources"].get("design_brief"):
        reasons.append("changed_commission")
    if rooms(before) - rooms(after):
        reasons.append("lost_or_reassigned_rooms")
    if signature(before) != signature(after) or tasks(before) != tasks(after):
        reasons.append("changed_services")
    if before["skipped"] or after["skipped"] or not after["routes"]:
        reasons.append("incomplete_coverage")
    if reasons:
        return result | dict(status="not_comparable", reasons=reasons)

    def issues(view):
        routes = {r["id"]: r for r in view["routes"]}
        groups = defaultdict(list)
        for issue in view["issues"]:
            targets = [(routes[k]["role"], routes[k]["target"]) for k in issue["routeIds"]]
            identity = (issue["code"], tuple(sorted(targets or issue["roomIds"])))
            groups[identity].append(issue["id"])
        return groups

    prior, current = issues(before), issues(after)
    checked = []
    for k, group in prior.items():
        for old in group:
            hit = current[k].pop(0) if current[k] else None
            checked.append(dict(before=old, after=hit, status="open" if hit else "resolved"))
    delta = {}
    for role, row in after["indoor"].items():
        for field in ("meanM", "maxM"):
            delta[f"{role}.{field}"] = round(row[field] - before["indoor"][role][field], 3)
    for row in after["contacts"]:
        old = next((v for v in before["contacts"] if v["roles"] == row["roles"]), None)
        if old:
            delta[".".join(row["roles"]) + ".sharedM"] = round(row["sharedM"] - old["sharedM"], 3)
    return result | dict(status="unchanged" if before["planId"] == after["planId"] else "compared",
                         checks=checked, new=[item for group in current.values() for item in group],
                         open=len(after["issues"]), deltaM=delta,
                         shorter=[k for k, v in delta.items() if v < 0],
                         longer=[k for k, v in delta.items() if v > 0])


def feedback(report, ref):
    routes = {r["id"]: r for r in report["routes"]}
    for row in report["issues"]:
        trips = [routes[k] for k in row["routeIds"]]
        targets = [r["target"] for r in trips]
        spaces = sorted(set(row["roomIds"] + targets))
        yield dict(issue_id=issue_id("floor_layout", row["code"], [report["planId"], row["id"], *spaces]),
                   source_agent="reviewer", suggested_agent=row["owner"], status="open",
                   severity="info" if row["severity"] == "notice" else row["severity"],
                   artifact_refs=[ref, dict(key="floor_layout", revision=report["sources"]["floor_layout"])],
                   affected_entities=spaces, affected_count=len(spaces),
                   evidence=dict(code=row["code"], finding=row["id"], title=row["title"],
                                 routeIds=row["routeIds"], targets=targets, entryIds=row["entryIds"],
                                 doorIds=sorted({k for r in trips for k in r["doorIds"]}),
                                 bounds=row["bounds"], request=row["suggestion"], method=report["method"]))
