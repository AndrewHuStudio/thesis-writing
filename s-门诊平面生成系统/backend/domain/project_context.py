from itertools import pairwise
from math import dist

from domain.inputs import boundary_from
from domain.topology_coordination import model_summary, requirements_feedback


def measurement_input(source):
    if source.get("boundary"):
        return source
    site = (source.get("floor") or {}).get("site") or {}
    if site.get("pending_footprint_m"):
        return None
    ring = source.get("building_footprint") or (site.get("footprint") or {}).get("ring_m")
    return {"boundary": ring} if ring else None


def measurements(source):
    boundary = boundary_from(measurement_input(source) or {})
    lengths = [dist(a, b) for a, b in pairwise(boundary["local_ring"])]
    return dict(boundary["summary"], perimeter_m=round(sum(lengths), 2),
                edges_m=[round(value, 2) for value in lengths], longest_m=round(max(lengths), 2),
                entrance_selected=not boundary["entrance_suggested"])


def fields(item, *keys):
    return {key: item[key] for key in keys if key in item}


def topology_summary(source):
    graph = source.get("topology") or {}
    return fields(graph, "revision", "scope", "status", "selected", "checksum", "handoff_reason", "questions") | {
        "access_gcn": model_summary(graph), "requirements_feedback": requirements_feedback(source),
        "confirmed": bool(graph.get("checksum") and graph["checksum"] == source.get("confirmed_topology")),
        "can_generate": bool(graph.get("scope") != "floor" and graph.get("checksum")
                             and (graph.get("handoff") or graph.get("scope") == "zone" and not graph.get("design_version"))
                             and not any(row.get("status") == "failed" for row in graph.get("checks", [])))}


def standard_evidence(report):
    return fields(report, "status", "gaps", "topics", "applicability", "search_attempted") | {
        "clauses": [fields(row, "id", "standard", "edition", "article", "topic", "applies_to", "constraint",
                           "kind", "strength", "evidence_status", "review_status") for row in report.get("clauses", [])]}


def plan_review(source):
    report = source.get("report") or {}
    selected = source.get("selected_scheme") or {}
    scheme = selected or report
    evaluation = (scheme.get("evaluation") or {}) if report.get("status") == "completed" and scheme.get("layout") else {}
    review = fields(evaluation, "rooms", "connection_checks", "unreachable_rooms", "scope")
    for key in ("patient_route", "staff_route", "visibility", "flow_overlap"):
        if key in evaluation:
            review[key] = fields(evaluation[key], "status", "endpoints", "target", "length_m", "shared_length_m", "reason")
    if evaluation and (outline := (scheme.get("layout") or {}).get("footprint")):
        review["generated_footprint"] = fields(outline, "source", "area_m2") | {
            "scope": "floor_concept" if report.get("design_scope") == "concept" else "zone"}
        review["placement"] = fields((report.get("boundary") or {}).get("placement") or {},
                                     "role", "setback_verified", "site_area_m2", "buildable_area_m2")
    feedback = []
    if not evaluation:
        for attempt in report.get("attempts", []):
            for issue in attempt.get("issues", []):
                item = dict(issue, owner="generation")
                if item not in feedback:
                    feedback.append(item)
    return dict(status=report.get("status"), scheme=selected.get("id"), evaluation=review, feedback=feedback,
                design_scope=report.get("design_scope"), verification=report.get("verification"),
                geometry_review="available" if evaluation else "pending",
                pending_relations=(report.get("topology") or {}).get("review_items", []),
                topology=(report.get("topology") or {}).get("selected_design"),
                attempts=[fields(row, "attempt", "candidate_index", "passed", "issues", "diagnosis")
                          for row in report.get("attempts", [])])


def inventory(source):
    floor = source.get("floor") or {}
    program = source.get("program") or {}
    analysis = floor.get("agent_analysis") or source.get("analysis") or {}
    spaces = floor.get("spaces") or program.get("rooms", [])
    graph = source.get("topology") or {}
    facts = {"space_count": len(spaces), "project": floor.get("project") or program.get("project_type"),
            "blockers": floor.get("blockers", []),
            "spaces": [{k: r[k] for k in ("id", "name", "department", "functional_zone", "type", "count", "target_net_m2", "min_area_m2", "max_area_m2",
                                          "source") if k in r} for r in spaces],
            "area_account": floor.get("area_account"), "missing": program.get("missing", []),
            "findings": [{k: f[k] for k in ("title", "reading", "source", "quote", "question") if k in f}
                         for f in analysis.get("findings", [])]}
    facts.update(fields(floor, "departments", "route_tasks", "relations", "pending", "design_notes", "cases"))
    if floor.get("standards"):
        facts["standards"] = standard_evidence(floor["standards"])
    if source.get("case_report"):
        facts["prior_case_report"] = source["case_report"]
    if source.get("research"):
        facts["research"] = source["research"]
    facts["entries"] = [fields(row, "id", "name", "description") for row in (floor.get("site") or {}).get("entries", [])]
    if program:
        facts["program"] = fields(program, "required_connections", "forbidden_connections", "patient_route",
                                  "staff_route", "floor_budget")
    if graph:
        facts["topology"] = topology_summary(source) | fields(graph, "checks", "constraints", "assumptions") | {
            "requested_amendments": [fields(row, "owner", "field", "packet_checksum") for row in graph.get("amendments", [])],
            "nodes": [fields(row, "id", "name", "kind", "space_id") for row in graph.get("nodes", [])],
            "edges": [fields(row, "pair", "kind", "source", "modes") for row in graph.get("edges", [])]}
    if source.get("report"):
        facts["plan"] = plan_review(source)
    return facts
