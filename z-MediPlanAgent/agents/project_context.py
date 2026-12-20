"""Bounded role-visible summaries from the authoritative Store, never a second project state."""

from collections import Counter

from tools.layout18.formal import BRIEF_KEY, LAYOUT_KEY, ORG, REPORT, STUDY
from tools.layout_geometry.audit import fingerprint
from tools.reviewer.recheck import coverage, shared_distance


def compact(value):
    if len(value) <= 12:
        return value
    return {"count": len(value), "sample": dict(list(value.items())[:6])}


def waiting_conflicts(report):
    names = {r["id"]: r["name"] for r in report["rooms"]}
    targets = {r["id"]: r["target"] for r in report["routes"]}
    crossings = Counter()
    for issue in report["issues"]:
        if issue["code"] == "staff_wait":
            halls = tuple(names[k] for k in issue["roomIds"])
            for key in issue["routeIds"]:
                target = targets[key]
                crossings[("、".join(halls), names.get(target, target))] += 1
    return [dict(hall=h, target=t, count=n) for (h, t), n in crossings.most_common(12)]


def study_summary(item):
    method = item["method"]
    prediction = method.get("prediction") or {}
    checks = method.get("model_checks", [])
    rows = []
    for index, candidate in enumerate(item["comparison"]):
        row = {k: candidate[k] for k in ("candidate", "clinics", "area_m2", "outpatient_m", "staff_wait",
                                        "staff_overlap", "clean_pairs", "waste_public") if k in candidate}
        access = checks[index].get("global") if index < len(checks) else None
        row["predicted_access"] = ({k: access[k] for k in ("total", "direct", "adjacent_only", "remote")}
                                   if access else None)
        rows.append(row)
    return dict(sources=item["sources"], candidates=len(rows), seed=method["seed"],
                model_version=prediction.get("version"), alternatives=rows)


def summary(key, item):
    if key == BRIEF_KEY and "ground_program" in item:
        case = item["ground_program"]["case"]
        return dict(kind="ground_program", departments=compact(case["departments"]),
                    hospital=compact(case["hospital"]), brief=case["brief"], project_revision=item["project_revision"],
                    assumptions=item["open_questions"][:3], published=True)
    if key == ORG:
        intent = item["intent"]
        return dict(sources=item["sources"], weights=intent["weights"], mode=item["mode"],
                    entrances=dict(Counter(a["role"] for a in intent["entrances"])),
                    proposed=len(intent["proposed"]), geometry="unverified")
    if key == STUDY:
        return study_summary(item)
    if key == LAYOUT_KEY and item.get("schema_version") == 2:
        binding = item["delivery"]
        return dict(sources=item["sources"], method=binding["method"], study_revision=binding["study_revision"],
                    candidate=binding["candidate"], rooms=len(item["plan"]["rooms"]),
                    doors=len(item["plan"]["doors"]), decision=binding["decision"][:160])
    if key == REPORT:
        return dict(sources=item["sources"], indoor=item["indoor"], skipped=len(item["skipped"]),
                    waiting_by_target_first12=waiting_conflicts(item),
                    coverage=coverage(item), shared_m=shared_distance(item),
                    not_evaluated=list(item["not_evaluated"]), findings=dict(Counter(i["code"] for i in item["issues"])),
                    actionable=len(item.get("requests", [])), unverified=item["unverified"])
    return {}


def project_context(store, roles, state):
    role = roles[state["agent"]]
    scope = state.get("completion_scope", {})
    if (state.get("completion_type") not in ("ground_delivery", "floor_review")
            and scope.get("operation") not in ("program", "organize", "compose")
            and "floor_revision" not in scope and REPORT not in scope.get("keys", [])):
        return {}
    keys = [k for k in (BRIEF_KEY, ORG, STUDY, LAYOUT_KEY, REPORT) if k in role.read_keys]
    result = {}
    snapshot = store.describe(keys)
    for key, (revision, item, stale) in snapshot.items():
        row = dict(revision=revision, stale=stale)
        if revision and not stale:
            row.update(summary(key, item))
        result[key] = row
    if state["agent"] in ("lead", "layout") and role.read_keys and REPORT in snapshot and LAYOUT_KEY in snapshot:
        rev, report, stale = snapshot[REPORT]
        version, floor, obsolete = snapshot[LAYOUT_KEY]
        if (not stale and not obsolete and report and report.get("requests") and floor
                and floor.get("schema_version") == 2 and report["sources"][LAYOUT_KEY] == version
                and report["planId"] == fingerprint(floor["plan"])):
            from tools.layout18.repair import eligible_repairs
            from tools.layout18.revisions import repair_targets

            edits = eligible_repairs(floor["plan"], repair_targets(report, report["requests"], report["sources"]))
            result["local_revision"] = dict(
                repair_report=rev, entrances_to_review=edits["transfers"][:4],
                affected_halls=list(edits["lanes"])[:8], deferred=edits["deferred"][:6],
                admissible=bool(edits["transfers"] or edits["lanes"]),
                scope="Existing floor only. study_ground_floor with repair_report reads all source geometry. "
                      "Do not enumerate doors or routes. Retain deferred findings for independent review.",
            )
    reads = [r for r in state.get("evidence", []) if r.get("agent") == state["agent"]]
    if len(reads) >= 4 and all(r["tool"] in ("read_state", "read_artifact") for r in reads[-4:]):
        result["reading"] = "已连续读取四次。利用现有证据采取行动，或交代尚缺的条件，避免重复查询。"
    return result
