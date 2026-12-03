"""Execute delegated requirements actions on the coordinator’s working copy."""

import json

from integrations.ai import ask_json
from tools.program_draft import draft_program
from agents.requirements.brief_intake import extract_upload
from agents.requirements.floor_composition import compose_floor
from agents.requirements.chat import interpret
from tools.floor_cases import recommend_cases
from domain.inputs import DesignError, boundary_from
from integrations.resources import read_vocabulary
from domain.project_context import inventory
from agents.requirements.floor_requirements import process as floor_action
from agents.requirements.design_research import case_search_queries, design_research, research_scope
from tools.floor_standards import retrieve_standards


def execute_action(action, config, state, emit):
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
        result = extract_upload(dict(state["upload"], report_progress=True), True, emit)
        if result["status"] == "floor_draft":
            prior_site = (state.get("floor") or {}).get("site") or {}
            prior_line = prior_site.get("redline") or {}
            site_line = state.get("site_redline") if state.get("explicit_boundary_roles") is True else None
            if site_line is None and prior_line.get("adopted_from") == "architect":
                site_line = prior_line.get("ring_m")
            if site_line or state.get("building_footprint"):
                try:
                    staged = floor_action({"action": "edit_site", "draft": result["draft"],
                                           "propose_redline_m": site_line, "footprint_m": state.get("building_footprint")})
                    result["draft"] = staged["draft"]
                except DesignError:
                    result["site_notice"] = "所选轮廓无法用于这份首层草稿，请核对任务书与 Rhino 坐标。"
            state["floor"] = result["draft"]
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
        saved_cases = (floor or {}).get("cases") or {}
        preserve_choices = action == "recommend_cases" and (
            saved_cases.get("options") or saved_cases.get("status") in {"selected", "skipped"})
        if action == "recommend_cases":
            project = floor["project"] if floor else research_scope(config, state)[0]
            queries = case_search_queries(config, state, project)
        if floor and not state.get("selection_only") and not state.get("reference_only") and not preserve_choices:
            result = floor_action({"action": action, "draft": floor}, case_progress=progress, case_preview=preview,
                                  case_queries=queries if action == "recommend_cases" else ())
            state["floor"] = result["draft"]
            report = result["draft"][key]
            result["status"] = "floor_update"
        else:
            if action == "recommend_cases":
                report = recommend_cases(project, queries=queries, progress=progress, on_case=preview)
            else:
                project, topics = research_scope(config, state)
                report = retrieve_standards(project, topics)
            result = {key: report}
        return report, result
    if action == "propose":
        summary = boundary_from(state)["summary"] if state.get("boundary") else None
        vocab = read_vocabulary()
        tool("draft_program")
        context_data = {"latest_request": state["message"], "previous_user_requests":
                        [turn["user"] for turn in state.get("history", []) if "user" in turn]}
        if state.get("answered_decision"):
            context_data["answered_decision"] = state["answered_decision"]
        if state.get("case_report"):
            context_data["参考案例（仅作设计建议）"] = state["case_report"]
        context = json.dumps(context_data, ensure_ascii=False)
        if state.get("research"):
            context += "\n参考材料，仅作设计建议：" + json.dumps(state["research"], ensure_ascii=False)
        draft = draft_program(config, summary, state.get("brief") or "", vocab, context)
        state["program"] = draft
        state["program_confirmed"] = False
        return inventory(state), {"status": "draft", "draft": draft}
    tool("核对清单请求")
    if floor:
        return revise_floor(config, state)
    before = state["program"]
    selected = boundary_from(state) if state.get("boundary") else None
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
    decision = ask_json(config, """只解释用户最新消息中明确指定的一项空间修改。输出 JSON。
字段为 space_id、count、target_net_m2。只复制用户明确给出的正整数数量或单处净面积，省略未提及字段，
space_id 必须匹配现有清单。用户只是提问、空间有歧义、或要求同时改多个空间时，只返回 message 澄清。""",
                        {"message": state["message"], "spaces": inventory(state)["spaces"]}, structured_brief=True)
    space = next((row for row in floor["spaces"] if row["id"] == decision.get("space_id")), None)
    if space is None or not ({"count", "target_net_m2"} & decision.keys()):
        return {"message": decision.get("message") or "请指定要修改的空间、数量或单处净面积。"}, None
    result = floor_action({"action": "revise_space", "draft": floor, "space_id": space["id"],
                           "count": decision.get("count", space["count"]),
                           "target_net_m2": decision.get("target_net_m2", space["target_net_m2"]),
                           "reason": state["message"]})
    state["floor"] = result["draft"]
    result["status"] = "floor_update"
    changed = next(row for row in inventory(state)["spaces"] if row["id"] == space["id"])
    return {"updated_space": changed, "blockers": state["floor"]["blockers"]}, result
