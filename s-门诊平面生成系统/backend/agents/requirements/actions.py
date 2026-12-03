"""Execute delegated requirements actions on the coordinator’s working copy."""

import json

from integrations.ai import ask_json
from integrations.execution_events import content_version
from tools.program_draft import draft_program
from agents.requirements.brief_intake import extract_upload, source_identity, upload_relation
from agents.requirements.floor_composition import compose_floor, validate_edit_scope
from agents.requirements.chat import interpret
from tools.floor_cases import recommend_cases
from domain.inputs import DesignError, boundary_from
from domain.floor_draft import fingerprint, site_areas
from agents.requirements.research_evidence import conditions, evidence_query, prior_report, retain_report
from agents.requirements.space_assignment import space_assignment, verify_values
from integrations.resources import read_vocabulary
from domain.project_context import inventory
from agents.requirements.floor_requirements import process as floor_action
from agents.requirements.design_research import case_search_queries, design_research, research_scope
from tools.floor_standards import retrieve_standards
from tools.requirements_prompts import EDIT_FLOOR_SPACE, build_prompt


def execute_action(action, config, state, emit):
    if state.get("execution_events"):
        inputs = state.get("requirements_request") or {k: v for k, v in state.items() if k != "execution_events"}
        emit(dict(kind="stage", stage="task", status="received", specialist_input_version=content_version(inputs)))
    def tool(name):
        emit(dict(kind="stage", stage="task", status="running", tools=[name]))

    if action == "design_research":
        return design_research(config, state, emit)
    if action in {"propose_floor", "revise_floor"}:
        tool(action)
        draft, changes = compose_floor(config, state.pop("requirements_request"))
        changed = draft != state.get("floor")
        state["floor"] = draft
        facts = dict(space_count=len(draft["spaces"]), department_count=len(draft["departments"]),
                     route_count=len(draft["route_tasks"]), area_account=draft["area_account"],
                     pending=draft["pending"], blockers=draft["blockers"], changes=changes)
        if action == "revise_floor":
            modified = {row["name"] for row in changes if row["category"] == "流线"}
            facts["revised_routes"] = [r for r in draft["route_tasks"] if r["name"] in modified]
        return facts, dict(status="floor_update", draft=draft, changes=changes) if changed else None
    if action == "extract":
        relation = state.get("attachment_relation") or upload_relation(state)
        mode = state.get("upload_mode") or ("import" if relation == "first" else "reference")
        unreadable_reference = relation == "unverified" and not source_identity(state["upload"])
        if mode not in {"replace", "import"} and (relation == "same" and mode != "reanalyze" or unreadable_reference):
            facts = inventory(state)
            return dict(space_count=facts["space_count"], findings=facts["findings"]), dict(
                status="reference", source_relation=relation)
        result = extract_upload(dict(state["upload"], report_progress=True,
                                     analysis=None if mode == "reanalyze" else state.get("analysis")), True, emit)
        source = (result.get("draft") or {}).get("source") or source_identity(state["upload"])
        if mode not in {"replace", "import"}:
            reading = result.get("agent_analysis") or (result.get("draft") or {}).get("agent_analysis") or {}
            state["analysis"] = reading
            facts = dict(findings=reading.get("findings", []), space_count=len((state.get("floor") or {}).get("spaces", [])))
            return facts, dict(status="reference", agent_analysis=reading, source=source, source_relation=relation)
        state["brief_source"] = source
        result["source"] = source
        if result["status"] == "floor_draft":
            prior_site = (state.get("floor") or {}).get("site") or {}
            prior_line = prior_site.get("redline") or {}
            site_line = state.get("site_redline") if state.get("explicit_boundary_roles") is True else None
            if site_line is None and prior_line.get("adopted_from") == "architect":
                site_line = prior_line.get("ring_m")
            if site_line or state.get("building_footprint") or state.get("building_setback"):
                try:
                    staged = floor_action({"action": "edit_site", "draft": result["draft"],
                                           "propose_redline_m": site_line, "footprint_m": state.get("building_footprint"),
                                           "setback_m": state.get("building_setback")})
                    result["draft"] = staged["draft"]
                except DesignError:
                    result["site_notice"] = "所选轮廓无法用于这份首层草稿，请核对任务书与 Rhino 坐标。"
            state["floor"] = result["draft"]
            result["source"] = state["brief_source"] = dict(source, draft_version=fingerprint(result["draft"]))
            state["program"] = state["boundary"] = state["brief"] = None
        else:
            state.pop("floor", None)
            if state.pop("example_boundary", False):
                state.update(boundary=None, entrance_edge=None, entrance_point=None)
            if state.get("brief") != result["brief"]:
                state.pop("program", None)
            state.update(brief=result["brief"], analysis=result["agent_analysis"])
            if state.get("boundary") is None and result["design_boundary"].get("status") == "ready":
                state.update({k: result["design_boundary"][k] for k in ("boundary", "entrance_edge", "entrance_point")
                              if k in result["design_boundary"]})
        state.pop("research", None)
        state.pop("case_report", None)
        facts = inventory(state)
        return {"space_count": facts["space_count"], "findings": facts["findings"]}, result
    floor = state.get("floor")
    if action in {"recommend_cases", "retrieve_standards"}:
        tool(action)
        def progress(phase):
            emit(dict(kind="stage", stage="task", status="running", search_phase=phase))
        def preview(case):
            emit(dict(kind="stage", stage="task", status="running", case_preview=case))
        key = "cases" if action == "recommend_cases" else "standards"
        project, topics = research_scope(config, state)
        if floor:
            project = floor.get("project") or project
        context = conditions(project, topics)
        query = evidence_query(key, state, context)
        report = prior_report(state, key, query)
        reused = report is not None
        if not reused:
            if action == "recommend_cases":
                queries = case_search_queries(config, state, project)
                report = recommend_cases(project, queries=queries, progress=progress, on_case=preview)
            else:
                report = retrieve_standards(project, topics)
            retain_report(state, key, report, query, context)
        return report, {key: report, "status": "reference", "reused": reused, "research": state["research"]}
    if action == "propose":
        summary = boundary_from(state)["summary"] if state.get("boundary") else None
        vocab = read_vocabulary()
        tool("draft_program")
        context_data = {"latest_request": state["message"], "previous_user_requests":
                        [turn["user"] for turn in state.get("history", []) if "user" in turn]}
        if state.get("site_redline") or state.get("building_setback"):
            context_data["site_limits"] = site_areas(state.get("site_redline"), state.get("building_setback"))
        if state.get("answered_decision"):
            context_data["answered_decision"] = state["answered_decision"]
        if state.get("case_report"):
            context_data["参考案例（仅作设计建议）"] = state["case_report"]
        if state.get("research"):
            research = state["research"]
            context_data["参考材料（仅作设计建议）"] = {
                key: research[key] for key in ("project", "standards", "reading", "reading_gap") if research.get(key)}
            if not state.get("case_report") and research.get("cases"):
                context_data["参考案例（仅作设计建议）"] = research["cases"]
        context = json.dumps(context_data, ensure_ascii=False)
        draft = draft_program(config, summary, state.get("brief") or "", vocab, context)
        state["program"] = draft
        state["program_confirmed"] = False
        return inventory(state), {"status": "draft", "draft": draft}
    tool("核对清单请求")
    if floor:
        return revise_floor(config, state)
    before = state["program"]
    selected = boundary_from(state) if state.get("boundary") else None
    if state.get("site_redline") or state.get("building_setback"):
        areas = site_areas(state.get("site_redline"), state.get("building_setback"))
        selected = {"summary": (selected or {}).get("summary", {}) | areas}
    result = interpret(config, selected, before, state["message"], read_vocabulary(), lambda _: None)
    facts = {"message": result.get("message"), "action": result["action"]}
    if result["action"] == "revision":
        if before.get("project_type"):
            result["draft"]["project_type"] = before["project_type"]
        state["program"] = result["draft"]
        state["program_confirmed"] = False
        facts["updated"] = inventory(state)
    return facts, result


def revise_floor(config, state):
    floor = state["floor"]
    inputs = space_assignment(state)
    decision = ask_json(config, build_prompt(EDIT_FLOOR_SPACE), inputs, structured_brief=True)
    space = next((row for row in floor["spaces"] if row["id"] == decision.get("space_id")), None)
    values = {key: decision[key] for key in ("count", "target_net_m2") if key in decision}
    scope = inputs["assignment"]
    if not values or space is None or len(scope["space_ids"]) != 1 or not scope["fields"]:
        facts = dict(status="needs_input", message=decision.get("message") or "请指定空间、数量或单处净面积。")
        return facts, facts.copy()
    validate_edit_scope([dict(category="空间", name=space["name"], id=space["id"], after=values)], scope)
    if set(values) != set(scope["fields"]):
        raise DesignError("本轮指定的数量或面积尚未全部处理，请核对后重新修改。")
    verify_values(inputs, space, values, decision.get("operations", {}))
    result = floor_action({"action": "revise_space", "draft": floor, "space_id": space["id"],
                           "count": decision.get("count", space["count"]),
                           "target_net_m2": decision.get("target_net_m2", space["target_net_m2"]),
                           "reason": " ".join(dict.fromkeys((inputs["original_request"], state["message"])))})
    if result["draft"] == floor:
        facts = dict(status="unchanged", space_id=space["id"], values=values, input_version=inputs["input_version"],
                     message="当前清单已经是指定值，保留现有审批和图谱。")
        return facts, facts.copy()
    state["floor"] = result["draft"]
    result["status"] = "floor_update"
    result.update(input_version=inputs["input_version"], output_version=fingerprint(state["floor"]))
    changed = next(row for row in inventory(state)["spaces"] if row["id"] == space["id"])
    return {"updated_space": changed, "blockers": state["floor"]["blockers"]}, result
