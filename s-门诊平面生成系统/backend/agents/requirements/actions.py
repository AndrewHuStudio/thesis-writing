"""Execute delegated requirements actions on the coordinator’s working copy."""

import json

from integrations.ai import ask_json
from integrations.execution_events import content_version
from tools.program_draft import draft_program
from domain.construction_scale import allocate_scale, floor_area, ordinary_outpatient_request, room_budget, scale_from_request
from agents.requirements.case_fit import assessed_report, raw_pages
from domain.site_capacity import site_context
from tools.setback_program import propose_from_setback
from agents.requirements.brief_intake import extract_upload, source_identity, upload_relation
from agents.requirements.floor_composition import compose_floor, validate_edit_scope
from agents.requirements.chat import interpret
from tools.floor_cases import recommend_cases
from domain.inputs import DesignError, boundary_from
from domain.floor_draft import fingerprint, site_areas
from agents.requirements.research_evidence import conditions, evidence_query, prior_report, retain_report
from agents.requirements.space_assignment import UnresolvedValue, current_reference, single_row_scope, space_assignment, verify_values
from integrations.resources import read_vocabulary
from domain.project_context import inventory
from agents.requirements.floor_requirements import process as floor_action
from agents.requirements.design_research import case_search_queries, design_research, research_scope, standard_request_topics
from tools.floor_standards import retrieve_standards
from tools.requirements_prompts import EDIT_FLOOR_SPACE, build_prompt


def brief_receipt(state):
    floor = state.get("floor") or {}
    analysis = floor.get("agent_analysis") or state.get("analysis") or {}
    findings = analysis.get("findings") or []
    account = floor.get("area_account") or {}
    return dict(space_count=len(floor.get("spaces") or (state.get("program") or {}).get("rooms", [])),
                finding_count=len(findings),
                findings=[{k: item[k] for k in ("title", "source", "quote", "reading") if k in item} for item in findings[:12]],
                route_count=len(floor.get("route_tasks", [])), scheduled_net_m2=account.get("scheduled_net_m2"),
                blockers=floor.get("blockers", []), pending=floor.get("pending", []), status=floor.get("status"))


def execute_action(action, config, state, emit):
    if state.get("execution_events"):
        inputs = state.get("requirements_request") or {k: v for k, v in state.items() if k != "execution_events"}
        emit(dict(kind="stage", stage="task", status="received", specialist_input_version=content_version(inputs)))
    def tool(name):
        emit(dict(kind="stage", stage="task", status="running", tools=[name]))

    if action == "design_research":
        return design_research(config, state, emit)
    if action in {"propose_floor", "revise_floor"}:
        request = state.pop("requirements_request")
        tool(action)
        def note(text):
            emit(dict(kind="stage", stage="task", status="running", analysis_note=text))
        clarification = None
        try:
            draft, changes = compose_floor(config, request, note=note)
        except UnresolvedValue as error:
            draft, changes = state["floor"], []
            clarification = str(error)
        changed = draft != state.get("floor")
        state["floor"] = draft
        facts = dict(space_count=len(draft["spaces"]), department_count=len(draft["departments"]),
                     route_count=len(draft["route_tasks"]), area_account=draft["area_account"],
                     pending=draft["pending"], blockers=draft["blockers"], changes=changes)
        if draft.get("capacity_study"):
            facts["capacity_options"] = draft["capacity_study"]["options"]
        if action == "revise_floor":
            modified = {row["name"] for row in changes if row["category"] == "流线"}
            facts["revised_routes"] = [r for r in draft["route_tasks"] if r["name"] in modified]
        if clarification:
            note(clarification)
            facts["message"] = clarification
            return facts, dict(status="needs_input", message=clarification, clarification_required=True)
        if changed:
            paragraphs = [f"本版已整理 {facts['department_count']} 个分区、{facts['space_count']} 项空间"
                          f"和 {facts['route_count']} 条流线，下一步按这些关系核对空间配置。"]
            if case := next((row for row in changes if row["basis"]["kind"] == "case"), None):
                paragraphs.append(f"「{case['name']}」采用《{case['basis']['case_name']}》作为参考。{case['basis']['reason']}")
            if facts["pending"]:
                paragraphs.append("仍需核实：" + facts["pending"][0]["question"])
            note("\n\n".join(paragraphs))
            return facts, dict(status="floor_update", draft=draft, changes=changes)
        scope = single_row_scope(request)
        if scope:
            row = next(row for row in draft["spaces"] if row["id"] == scope["space_ids"][0])
            values = {key: row[key] for key in scope["fields"]}
            original = (request.get("answered_decision") or {}).get("request") or request["message"]
            verify_values(dict(message=request["message"], original_request=original, decision=request.get("answered_decision")),
                          row, values, {})
            return facts, dict(status="unchanged", input_version=fingerprint(draft), space_id=row["id"], values=values)
        facts["message"] = "本轮没有形成可核验的修改，请说明要调整的空间、流线或目标值。"
        return facts, dict(status="needs_input", message=facts["message"])
    if action == "extract":
        relation = state.get("attachment_relation") or upload_relation(state)
        mode = state.get("upload_mode") or ("import" if relation == "first" else "reference")
        unreadable_reference = relation == "unverified" and not source_identity(state["upload"])
        if mode not in {"replace", "import"} and (relation == "same" and mode != "reanalyze" or unreadable_reference):
            facts = brief_receipt(state)
            notice = ("当前请求不能核对附件内容，沿用活动草稿中的资料。" if unreadable_reference else
                      "附件内容与现有来源一致，已沿用活动草稿。")
            return dict(facts, notice=notice), dict(
                status="reference", source_relation=relation, message=notice)
        result = extract_upload(dict(state["upload"], report_progress=True,
                                     analysis=None if mode == "reanalyze" else state.get("analysis")), True, emit)
        source = (result.get("draft") or {}).get("source") or result.get("source") or source_identity(state["upload"])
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
        return brief_receipt(state), result
    floor = state.get("floor")
    if action in {"recommend_cases", "retrieve_standards"}:
        def progress(phase):
            emit(dict(kind="stage", stage="task", status="running", search_phase=phase))
        def preview(case):
            emit(dict(kind="stage", stage="task", status="running", case_preview=case))
        key = "cases" if action == "recommend_cases" else "standards"
        checking_scope = action == "recommend_cases" and state.get("site_analysis") is True
        if checking_scope:
            tool("research_scope")
            progress("正在核对场地与案例检索范围")
        project, topics = research_scope(config, state)
        if key == "standards":
            topics = standard_request_topics(state, topics)
        site = site_context(state)
        if site:
            project = dict(project, site=site)
        context = conditions(project, topics)
        query = evidence_query(key, state, context)
        report = prior_report(state, key, query, context)
        reused = report is not None
        if not reused:
            decisions = []
            if action == "recommend_cases":
                prior = state.get("research") or {}
                old = prior.get("cases") or state.get("case_report") or {}
                changed_conditions = (prior.get("context") or {}) != context
                pages = raw_pages(old) if changed_conditions and not state.get("refresh_evidence") else []
                if not pages:
                    tool(action)
                    queries = case_search_queries(config, state, project)
                    report = recommend_cases(project, queries=queries, progress=progress, on_case=None if site else preview)
                    pages = raw_pages(report)
                    decisions.append(dict(action="search", reason="按当前委托检索案例网页。", queries=list(queries),
                                          pages=len(pages), input_version=fingerprint(query)))
                    if pages and site:
                        emit(dict(kind="stage", stage="task", status="completed", tool=action, research_context=context,
                                  cases=dict(status="pending", options=[], pages=pages, gaps=report.get("gaps", []))))
                if pages and (site or changed_conditions):
                    if not decisions:
                        emit(dict(kind="stage", stage="task", status="completed", tool=action, reused=True,
                                  cases=dict(status="pending", pages=pages, options=[], gaps=[]), research_context=context))
                    tool("interpret_cases")
                    report = assessed_report(config, project, state.get("message"), pages, (report or {}).get("gaps", []))
                    decisions.append(dict(action="assess", reason="对照本次场地条件评价已取得的网页。",
                                          input_version=fingerprint([query, pages]), offered=len(report["options"]),
                                          rejected=len(report["rejected"])))
                    for row in report["options"]:
                        preview(row)
            else:
                tool(action)
                report = retrieve_standards(project, topics)
                decisions.append(dict(action="standards", reason="核对委托专题及适用条件。", input_version=fingerprint(query),
                                      status=report.get("status"), clauses=len(report["clauses"])))
            retain_report(state, key, report, query, context)
            state["research"]["decisions"] = decisions
        else:
            emit(dict(kind="stage", stage="task", status="completed", tool=action, reused=True,
                      research_context=context, **{key: report}, activity="已核对项目条件与资料版本，沿用已保存的检索结果。"))
        return report, {key: report, "status": "reference", "reused": reused, "research": state["research"]}
    if action == "propose":
        if ordinary_outpatient_request(state):
            tool("draft_program")
            draft = propose_from_setback(state, scale_from_request(state), read_vocabulary())
            state.update(program=draft, program_confirmed=False)
            return inventory(state), dict(status="draft", draft=draft)
        summary = boundary_from(state)["summary"] if state.get("boundary") else None
        vocab = read_vocabulary()
        tool("draft_program")
        context_data = {"latest_request": state["message"], "previous_user_requests":
                        [turn["user"] for turn in state.get("history", []) if "user" in turn]}
        task = state.get("project_task") or state.get("_task") or state.get("task_state") or {}
        context_data["project_task"] = {k: task[k] for k in ("goal", "scope", "remaining", "decisions", "focus") if task.get(k)}
        if state.get("site_redline") or state.get("building_setback"):
            context_data["site_limits"] = site_areas(state.get("site_redline"), state.get("building_setback"))
        scale = scale_from_request(state) if state.get("building_setback") and not state.get("brief") else None
        if scale:
            limit = context_data["site_limits"]["buildable_area_m2"]
            scale = allocate_scale(scale, limit)
            gross = floor_area(scale, limit)
            context_data["首层面积预算"] = dict(建设规模=scale, 首层建面=gross, 建议房间净面积=gross * .64,
                                             走廊暂留=gross * .28, 墙体及机动暂留=gross * .08)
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
        if scale:
            draft["floor_budget"] = room_budget(scale, context_data["site_limits"], draft["rooms"],
                                               round(gross * .28, 2), round(gross * .08, 2))
            if note := scale.get("allocation_note"):
                draft["assumptions"].append(note)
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
        if budget := before.get("floor_budget"):
            limits = site_areas(state.get("site_redline"), state.get("building_setback"))
            if limits["buildable_area_m2"] is None:
                raise DesignError("请重新选择编制这份清单所用的建筑退线。")
            result["draft"]["floor_budget"] = room_budget(
                budget["scale"], limits, result["draft"]["rooms"], budget["circulation_allowance_m2"], budget["wall_reserve_m2"])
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
    focus = inputs.get("current_focus")
    reference = decision.get("space_reference")
    if not scope["space_ids"] and focus and current_reference(state["message"], reference):
        scope = dict(scope, space_ids=[focus["space_id"]])
    if not values or space is None or len(scope["space_ids"]) != 1 or not scope["fields"]:
        facts = dict(status="needs_input", message=decision.get("message") or "请指定空间、数量或单处净面积。")
        return facts, facts.copy()
    validate_edit_scope([dict(category="空间", name=space["name"], id=space["id"], after=values)], scope)
    if set(values) != set(scope["fields"]):
        raise DesignError("本轮指定的数量或面积尚未全部处理，请核对后重新修改。")
    try:
        verify_values(inputs, space, values, decision.get("operations", {}))
    except UnresolvedValue as exc:
        facts = dict(status="needs_input", message=str(exc))
        return facts, facts.copy()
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
