"""Bounded role-visible summaries from the authoritative Store, never a second project state."""

from collections import Counter

from agents.commission import handoffs, pending_reason
from core.completion import CompletionContext, READ_STATE
from core.continuity import pending_assignments

from tools.layout18.formal import BRIEF_KEY, LAYOUT_KEY, ORG, REPORT, STUDY
from tools.layout_geometry.audit import fingerprint
from shapely import union_all
from shapely.errors import GEOSException
from core.tools import ToolError
from tools.ground_program import FIELDS
from tools.ground_metrics import floor_counts, indicators, measurement_summary, programme_counts
from tools.layout16.analyst import CANDIDATES
from tools.layout_design import polygon
from tools.reviewer.publication import locations
from tools.reviewer.recheck import comparison, coverage, shared_distance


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


def patient_journeys(report):
    """Keep round trips distinct from entrance-to-clinic segments or service-counter controls."""
    groups = {room["id"]: room["group"] for room in report["rooms"]}
    paths = {}
    for route in report["routes"]:
        if route["role"] == "patient":
            paths.setdefault(groups.get(route["target"], "未分组"), []).append(route)
    results = {}
    for group, rows in paths.items():
        longest = max(rows, key=lambda r: r["indoorM"])
        results[group] = dict(count=len(rows), mean_indoor_m=round(sum(r["indoorM"] for r in rows)/len(rows), 3),
                              longest={k: longest[k] for k in ("id", "target", "indoorM", "entryIds")})
    return results


def study_summary(item):
    method = item["method"]
    prediction = method.get("prediction") or {}
    checks = method.get("model_checks", [])
    rows = []
    for index, candidate in enumerate(item["comparison"]):
        row = {k: candidate[k] for k in ("candidate", "clinics", "area_m2", "outpatient_m", "staff_wait",
                                        "staff_overlap", "clean_pairs", "waste_public", "warnings", "issues",
                                        "main_approach_m", "urgent", "service", "ok") if k in candidate}
        access = checks[index].get("global") if index < len(checks) else None
        row["predicted_access"] = ({k: access[k] for k in ("total", "direct", "adjacent_only", "remote")}
                                   if access else None)
        if index < len(item.get("plans", [])):
            plan = item["plans"][index]
            m = plan.get("metrics", {})
            row["plan_metrics"] = {k: m[k] for k in ("footprint_m2", "reachable", "collisions", "outside_m2",
                                                     "area_error", "seats", "entries", "doors", "traffic_share",
                                                     "fixed_overlap_m2", "lobby_m2", "longest_run") if k in m}
        rows.append(row)
    if len(rows) > 1 and all(r.get("ok", True) for r in rows) and len({r.get("clinics") for r in rows}) == 1:
        comparable = ("outpatient_m", "staff_wait", "clean_pairs", "waste_public")
        minima = {k: min(r[k] for r in rows) for k in comparable
                  if all(type(r.get(k)) in (int, float) for r in rows)}
        for row in rows:
            row["above_minimum"] = {k: round(row[k]-value, 3) for k, value in minima.items()}
    return dict(sources=item["sources"], candidates=len(rows), seed=method["seed"],
                scope="试排对照，非正式审查。staff_overlap 是医患共线长度 m。staff_wait 和 clean_pairs 均按任务条数。",
                model_version=prediction.get("version"), alternatives=rows)


def project_summary(item):
    if not isinstance(item, dict) or not isinstance(item.get("layout_site"), dict):
        return {"site": "unverified"}
    site = item["layout_site"]
    try:
        parcel = polygon(site["boundary"])
        areas = [a["polygon"] for a in site["buildable_areas"]]
        usable = union_all([polygon(a) for a in site["buildable_areas"]]).intersection(parcel)
        boundary = site["boundary"]["polygon"]
    except (ToolError, KeyError, TypeError, ValueError, GEOSException):
        return {"site": "unverified"}
    constraints = ("waiting_units", "prohibited_transit", "fixed_objects", "schedule", "room_area")
    result = dict(project_inputs={k: item[k] for k in FIELDS if k in item},
                  unspecified=sorted(FIELDS.keys()-item.keys()),
                  constraints_to_read=[k for k in constraints if item.get(k)],
                  concept_assumption=item.get("concept_assumption"),
                  site=dict(units=site.get("units"), frame=site.get("frame"),
                            entrances=site.get("entrance_anchors", []), buildable_parts=len(areas),
                            exclusions=sum(len(a.get("holes", [])) for a in areas)))
    if site.get("units") == "m":
        result["site"].update(parcel_m2=round(parcel.area, 2), buildable_m2=round(usable.area, 2))
    if "departments" not in item:
        result["department_vocabulary"] = list(CANDIDATES)
    shapes = [boundary, *areas]
    if sum(len(p.get("exterior", [])) for p in shapes) <= 32:
        result["site"]["outlines"] = [p.get("exterior", []) for p in shapes]
    else:
        result["site"]["boundary_path"] = ["layout_site", "boundary"]
    if result["site"]["exclusions"]:
        result["site"]["holes_path"] = ["layout_site", "buildable_areas"]
    return result


def programme(item):
    case = item["ground_program"]["case"]
    count, area = Counter(), Counter()
    for row in item["rooms"]:
        group = row["group_id"]
        n = row["count"]["value"]
        count[group] += n
        area[group] += n * row["unit_net_m2"]["value"]
    groups = {g["name"]: [count[g["id"]], round(area[g["id"]], 2)] for g in item["groups"]}
    return dict(kind="ground_program", departments=case["departments"], hospital=case["hospital"],
                vertical=case["vertical"], brief=case["brief"], project_revision=item["project_revision"],
                required=case["required"], group_count_net_m2=groups,
                proposal=item["ground_program"]["proposal"], assumptions=item["open_questions"], published=True)


def summary(key, item, role="lead"):
    if key == "project":
        return project_summary(item)
    if key == BRIEF_KEY and "ground_program" in item:
        info = programme(item)
        if role == "lead":
            info["counts"] = programme_counts(item)
        if role in ("topology", "layout"):
            project = item["ground_program"]["case"]["project"]
            info["waiting"] = project.get("waiting_units", [])
            info["requirements"] = [{k: r[k] for k in ("id", "description", "status", "priority")}
                                    for r in item["requirements"]]
        if role in ("reviewer", "lead"):
            info.pop("group_count_net_m2")
        return info
    if key == ORG:
        intent = item["intent"]
        details = dict(sources=item["sources"], weights=intent["weights"], mode=item["mode"],
                       entrances=dict(Counter(a["role"] for a in intent["entrances"])),
                       proposed=len(intent["proposed"]), geometry="unverified")
        if role in ("topology", "layout"):
            details.update(parts=intent["parts"], links=compact(intent["links"]),
                           adjacency=intent["adjacency"], unresolved=intent["proposed"])
        return details
    if key == STUDY:
        return study_summary(item)
    if key == LAYOUT_KEY and item.get("schema_version") == 2:
        binding = item["delivery"]
        plan = item["plan"]
        openings = Counter(d["kind"] for d in plan["doors"])
        fields = ("footprint_m2", "outside_m2", "fixed_overlap_m2", "collisions", "reachable",
                  "area_error", "entries", "seats", "clean_soiled_doors",
                  "shared_staff_entry", "shared_logistics_entry", "shared_staff_doors")
        return dict(sources=item["sources"], method=binding["method"], study_revision=binding["study_revision"],
                    candidate=binding["candidate"], restored_from=binding.get("restored_from"),
                    compare_from=binding.get("repair_sources", {}).get(LAYOUT_KEY), rooms=len(item["plan"]["rooms"]),
                    doors=len(item["plan"]["doors"]), checks=binding["checks"],
                    opening_kinds=dict(openings), door_count=len(plan["doors"])-openings["window"],
                    plan_metrics={k: plan["metrics"][k] for k in fields if k in plan.get("metrics", {})},
                    clinic_count=floor_counts(item)["consultations"],
                    room_scope="rooms 是空间对象数，含走廊与候诊。footprint_m2 是首层外轮廓占地。",
                    kinds=dict(Counter(r["kind"] for r in plan["rooms"])),
                    decision=binding["decision"][:160])
    if key == REPORT:
        by_code = {}
        for row in locations(item):
            if row["code"] not in by_code:
                by_code[row["code"]] = row
        journeys = {}
        if role in ("lead", "reviewer"):
            journeys = dict(patient_by_group=patient_journeys(item),
                            patient_scope="按患者目标房间所属诊区统计整条任务的室内段，不能用作入口至诊室的单段距离。"
                                          "各组最长路径可按 id 回查 routes。")
        return dict(sources=item["sources"], indoor=item["indoor"], skipped=len(item["skipped"]), **journeys,
                    unit=dict(staff_wait="staff_routes_crossing_waiting",
                              clean_pairs="waste_routes_contacting_logistics", staff_overlap="metres"),
                    metrics={k: item.get("metrics", {}).get(k) for k in
                             ("staff_wait", "staff_overlap", "clean_pairs", "waste_public")},
                    first_issue_by_code=by_code if role in ("reviewer", "layout", "lead") else {},
                    waiting_by_target_first12=waiting_conflicts(item),
                    coverage=coverage(item), shared_m=shared_distance(item),
                    not_evaluated=item["not_evaluated"], findings=dict(Counter(i["code"] for i in item["issues"])),
                    actionable=len(item.get("requests", [])), unverified=item["unverified"])
    return {}


def readiness(store, standard, state):
    """Advisory preflight only. Core still checks the actual evidence at finish."""
    if reason := pending_reason(handoffs(store, state)):
        return dict(ready=False, missing=reason)
    context = CompletionContext(state["completion_scope"], tuple(state.get("evidence", ())),
                                store.read, store.published_history)
    check = standard.check(context)
    return dict(ready=check.reason is None, missing=check.reason)


def continuation_summary(state, role, current):
    """A continuation keeps its original scope and permissions even under a new assignment."""
    rows = []
    for entry in pending_assignments(state, role.delegates):
        original = state["continuations"][entry["task_id"]]
        scope = original["scope"]
        row = dict(task_id=entry["task_id"], scope=scope, read_only=original.get("read_only", False))
        if "floor_revision" in scope:
            floor = current.get(LAYOUT_KEY, {})
            row["matches_current_floor"] = (floor.get("revision") == scope["floor_revision"]
                                            and floor.get("stale") is False)
            row["can_resume_report"] = row["matches_current_floor"] and not row["read_only"]
            if not row["can_resume_report"] and floor.get("revision") and not floor.get("stale"):
                row["new_review_scope"] = dict(floor_revision=floor["revision"])
        rows.append(row)
    return rows


def project_context(store, roles, state, *, standards=None):
    role = roles[state["agent"]]
    scope = state.get("completion_scope", {})
    if (state.get("completion_type") not in ("ground_delivery", "floor_review")
            and scope.get("operation") not in ("program", "organize", "compose")
            and "floor_revision" not in scope
            and not {BRIEF_KEY, LAYOUT_KEY, REPORT}.intersection(scope.get("keys", []))):
        return {}
    keys = [k for k in ("project", BRIEF_KEY, ORG, STUDY, LAYOUT_KEY, REPORT) if k in role.read_keys]
    if "keys" in scope:
        keys = [k for k in keys if k in scope["keys"]]
    elif state["agent"] == "topology" and scope.get("operation") == "organize":
        keys = [k for k in keys if k != REPORT]
    result = {}
    snapshot = store.describe(keys)
    query = state.get("completion_type") == "read_state"
    report_query = query and REPORT in snapshot
    if query and snapshot:
        # A previous answer or the live snapshot alone cannot satisfy a new read-only commission.
        check = readiness(store, READ_STATE, state)
        if not check["ready"]:
            refs = {k: dict(revision=r, stale=s) for k, (r, _, s) in snapshot.items()}
            return refs | {"completion_check": check,
                           "reading": "本轮尚无有效读取回执。按 scope.keys 调用 read_state，核对版本后按摘要回答。"}
    for key, (revision, item, stale) in snapshot.items():
        row = dict(revision=revision, stale=stale)
        if revision and not stale:
            row.update(summary(key, item, state["agent"]))
            if key == REPORT and revision > 1 and state["agent"] in ("lead", "layout", "reviewer"):
                history = store.published_history(REPORT, LAYOUT_KEY, item["sources"][LAYOUT_KEY])
                if history:
                    prior, previous = history[0]
                    delta = comparison(previous, item)
                    row["historical_comparison"] = dict(previous_revision=prior, **{
                        k: delta[k] for k in ("status", "deltaM", "reasons", "open") if k in delta
                    })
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
    if state["agent"] == "lead" and state.get("completion_type") in ("ground_delivery", "floor_review"):
        if state.get("completion_type") == "ground_delivery":
            org = result.get(ORG, {})
            if org.get("revision") and not org.get("stale"):
                result["ground_layout_scope"] = dict(operation="compose", organization_revision=org["revision"])
        pending = continuation_summary(state, role, result)
        if pending:
            result["continuations"] = pending
            result["resume_rules"] = ("resume_from 沿用原范围和权限，不能升级只读任务或切换平面版本。"
                                      "需要发布现行审查报告且原委派只读或版本不符时，"
                                      "可单独新委派 Reviewer，使用当前 floor_revision，省略 resume_from。")
    reads = [r for r in state.get("evidence", []) if r.get("agent") == state["agent"]]
    successes = Counter(r["tool"] for r in reads if r["receipt"]["ok"])
    if successes:
        result["successful_actions"] = dict(successes)
    if standards and state.get("evidence"):
        name = state.get("completion_type")
        standard = READ_STATE if name == "read_state" else standards.get(name)
        if standard:
            result["completion_check"] = readiness(store, standard, state)
            if state["agent"] == "lead" and result["completion_check"]["ready"]:
                if name == "ground_delivery" and not scope["review"]:
                    snapshot = {k: v for k, v in snapshot.items() if k != REPORT}
                elif name == "floor_review":
                    snapshot = {REPORT: snapshot[REPORT]}
                if text := measurement_summary(indicators(snapshot)):
                    result["measurement_summary"] = text
    if report_query and not result.get(REPORT, {}).get("stale") and REPORT in result:
        result["reading"] = ("区分患者路径数 indoor.patient.count 和全部路径总数 coverage.all_tasks（含对照）。"
                             "未限定角色的总数应分列两者。main_counter_controls 是主服务台对照任务数。"
                             "staff_wait 计穿过候诊区的医护路径条数，clean_pairs 计接触净物的污物路径条数。"
                             "均程只计整条任务室内段，共线以米计，不能据此判断拥堵或规范违规。")
    if (prior := result.get(LAYOUT_KEY, {}).get("compare_from")) and not query:
        result["comparison_query"] = dict(before=prior, after=result[LAYOUT_KEY]["revision"])
    return result
