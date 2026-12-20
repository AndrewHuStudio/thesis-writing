"""Versioned Reviewer feedback, measured from the doors of the building."""

from collections import Counter
from statistics import mean

from core.feedback import issue_id
from tools.layout_geometry.audit import fingerprint

PRIORITIES = ("staff_wait", "clean_soiled_contact")


def requests(view):
    routes = {r["id"]: r for r in view["routes"]}
    changes = []
    for finding in view["issues"]:
        code = finding["code"]
        if code not in PRIORITIES:
            continue
        trips = [routes[key] for key in finding["routeIds"]]
        targets = [t["target"] for t in trips]
        spaces = sorted(set(finding["roomIds"] + targets))
        doors = list(dict.fromkeys(d for t in trips for d in t["doorIds"]))
        evidence = dict(sceneId=view["sceneId"], planId=view["planId"], finding=finding["id"],
                        routeIds=finding["routeIds"], roomIds=finding["roomIds"], targets=targets,
                        doorIds=doors, bounds=finding["bounds"], geometry=finding["geometry"])
        if code == "staff_wait":
            evidence["request"] = "调整诊室接入廊和开门位置，保留患者到诊路径与候诊席位。"
            evidence["goal"] = "原医护任务仍可达且不穿候诊。"
        else:
            evidence["request"] = "重排后勤廊两端的洁污服务关系，让污物间优先靠近外运门。"
            evidence["goal"] = "保持全部配送和外运任务，消除两类室内中心线的交点与共线。"
        changes.append(dict(
            issue_id=issue_id("selection", code, [view["planId"], *spaces, *finding["routeIds"]]),
            source_agent="reviewer", suggested_agent=finding["owner"], severity="warning", status="open",
            artifact_refs=[dict(key=k, revision=v) for k, v in view["sources"].items() if k in ("study", "selection")],
            affected_entities=spaces, affected_count=len(spaces), evidence=evidence, code=code,
        ))
    return changes


def signature(view):
    return Counter((r["role"], r["target"]) for r in view["routes"])


def verify(before, after, feedback):
    if before["briefId"] != after["briefId"] or before["frame"] != after["frame"]:
        raise ValueError("different_commission")
    if signature(before) != signature(after):
        raise ValueError("changed_route_coverage")
    if fingerprint(feedback) != fingerprint(requests(before)):
        raise ValueError("stale_review_requests")
    now = requests(after)
    # IDs are local to a scene. Re-match the same task by role and destination, not list position.
    current = {(q["code"], q["evidence"]["targets"][0]): q for q in now}
    rows = []
    for q in feedback:
        ev = q["evidence"]
        target = ev["targets"][0]
        hit = current.get((q["code"], target))
        role = "staff" if q["code"] == "staff_wait" else "waste"
        routes = [r["id"] for r in after["routes"] if r["role"] == role and r["target"] == target]
        if not routes:
            raise ValueError("missing_rechecked_route:" + target)
        rows.append(dict(issueId=q["issue_id"], before=ev["finding"], status="open" if hit else "resolved",
                         after=hit["evidence"]["finding"] if hit else None, routeIds=routes))
    prior = {(q["code"], q["evidence"]["targets"][0]) for q in feedback}
    new = [q["evidence"]["finding"] for k, q in current.items() if k not in prior]
    return dict(before=before["sceneId"], after=after["sceneId"], checks=rows, new=new,
                open=len(now), status="remaining" if now else "resolved")


def indoor_stats(view):
    return {
        role: dict(count=len(paths), meanM=round(mean(paths), 2), maxM=round(max(paths), 2))
        for role in view["flows"]
        if (paths := [r["indoorM"] for r in view["routes"] if r["role"] == role])
    }
