"""MediPlan chooses one available action at a time and observes its real result."""

from copy import deepcopy
from uuid import uuid4
import json

from orchestration.coordinator_decision import (ANSWERS, FLOOR_REQUIREMENTS_ACTIONS, InvalidDecision,
                                                assignment_for, clean_suggestions, read_decision)

from integrations.ai import ask_json
from integrations.chat_stream import IncompleteModelReply, ModelConnectionError, stream_chat
from domain.inspect_project import inspect_project
from domain.inputs import DesignError
from domain.floor_draft import site_areas
from domain.topology_coordination import TOPOLOGY_ACTIONS, exploratory_evidence, requirements_feedback, topology_assignment
from domain.project_context import measurement_input, measurements, plan_review, topology_summary
from agents.requirements.actions import execute_action
from agents.requirements.design_research import research_briefing
from orchestration.floor_receipt import floor_result_message
from orchestration.human_decision import REQUEST_DECISION, create_decision, decision_details, decision_input
from orchestration.coordinator_instructions import DECISION_INSTRUCTION, INSTRUCTION
from orchestration.planning_scope import advice_only_reply, authorization, direct_start, hospital_scope, project_brief_reply, reuse_for_draft
from orchestration.task_state import completed as record_completion, refresh_record, start_record, update_plan
from tools.design_prompts import EVALUATION_RECEIPT, GENERATION_RECEIPT, TOPOLOGY_RECEIPT


TOOLS = {"measure": "测量建筑边界", "inspect": "查阅需求资料", "extract": "解读任务书",
         "propose": "拟定空间清单", "revise": "核对清单修改", "recommend_cases": "查找参考案例",
         "retrieve_standards": "检索规范条文", "design_research": "案例与规范调研",
         "propose_floor": "编制首层需求草稿", "revise_floor": "补全首层需求草稿"}
DELEGATED = set(TOOLS) - {"measure", "inspect"}
LOCAL_ACTIONS = {"pick_boundary", "pick_site_redline", "pick_setback", "attach_brief", "confirm_topology", "generate_plan",
                 "start_topology", "revise_topology"}


def invoke_action(action, config, state, emit):
    if action == "measure":
        return measurements(state), None, state
    if action == "inspect":
        return inspect_project(state), None, state
    updated = deepcopy(state)
    facts, result = execute_action(action, config, updated, emit)
    if action == "recommend_cases" and facts.get("options"):
        updated["case_report"] = facts
    return facts, result, updated


def can_handoff(floor):
    if not floor:
        return False
    blockers = floor.get("blockers")
    return isinstance(blockers, list) and (not blockers or blockers == ["请建筑师核对首层配置表并确认交接。"])


def available(state, used):
    options = {"final", "ask"}
    if any(state.get(key) for key in ("program", "floor", "analysis", "topology", "report", "research", "case_report")):
        options.add("inspect")
    if state.get("selection_only"):
        return (options | {"recommend_cases"}) - used
    if measurement_input(state):
        options.add("measure")
    if state.get("upload") and "extract" not in used:
        relation = state.get("attachment_relation")
        if relation is None:
            from agents.requirements.brief_intake import upload_relation
            relation = upload_relation(state)
        if (relation == "first" and state.get("upload_mode") not in {"reference", "skip"}) or state.get("upload_mode") in {"import", "replace", "reanalyze"}:
            return {"extract"}
        if state.get("upload_mode") != "skip":
            options.add("extract")
    if "design_research" not in used:
        options.update({"recommend_cases", "retrieve_standards"})
    if not used & {"recommend_cases", "retrieve_standards", "design_research"}:
        options.add("design_research")
    if advice_only_reply(state) and not state.get("answered_decision"):
        return options - used
    if state.get("client_actions"):
        options.update({"pick_boundary", "pick_site_redline", "pick_setback", "attach_brief"})
        if can_handoff(state.get("floor")) and authorization(state, "confirm_topology"):
            options.add("confirm_topology")
        ready = (topology_summary(state)["can_generate"] if state.get("topology") else direct_start(state.get("message")))
        limits = state.get("boundary") or state.get("building_setback") or state.get("site_redline")
        if (state.get("program_confirmed") is True and limits and state.get("program")
                and not state.get("floor") and ready and (not state.get("topology") or
                    authorization(state, "generate_plan") or direct_start(state.get("message")))):
            # A bare generation request for an unconfirmed graph can only open its confirmation step.
            options.add("generate_plan")
        if state.get("topology_graphs") is True:
            if not (state.get("has_topology") or state.get("topology")) and (not state.get("floor") or state["floor"].get("spaces")):
                options.add("start_topology")
            if state.get("has_topology") or state.get("topology"):
                options.add("revise_topology")
    if state.get("floor"):
        options.add("revise_floor")
    else:
        options.add("propose_floor")
        if not hospital_scope(state):
            options.add("propose")
    if state.get("program") or state.get("floor"):
        options.add("revise")
    drafting = {"propose", "revise"} | FLOOR_REQUIREMENTS_ACTIONS
    if used & drafting:
        options -= drafting
    return options - used


def prepare_floor_requirements(action, state, history):
    fields = ("boundary", "building_footprint", "building_setback", "site_redline", "explicit_boundary_roles", "entrance_edge",
              "entrance_point", "example_boundary", "brief", "analysis", "research", "case_report", "program",
              "answered_decision", "assignment")
    return dict(action=action, message=state["message"], current_draft=state.get("floor"),
                topology_review=requirements_feedback(state) if action == "revise_floor" else {},
                exploratory_topology=exploratory_evidence(state) if action == "revise_floor" else {},
                previous_user_requests=[turn["user"] for turn in history if "user" in turn],
                **{key: state[key] for key in fields if state.get(key) is not None})


def coordinate(config, source, emit):
    reply, _ = coordinate_turn(config, source, emit)
    return reply


def coordinate_turn(config, source, emit, *, local_only=False):
    reply, state = _coordinate_turn(config, source, emit, local_only=local_only)
    record = state["_task"]
    if reply.get("status") == "completed":
        record["remaining"] = []
    refresh_record(record, state, blocked=(reply.get("decision") or {}).get("question") or
                   (reply["message"][:300] if reply.get("status") in {"failed", "partial"} else None))
    if source.get("decision_answer"):
        reply["decision_received"] = source["decision_answer"]["id"]
    reply["task_state"] = record
    state["task_state"] = record
    return reply, state


def _coordinate_turn(config, source, emit, *, local_only):
    pending, answer = decision_input(source)
    message = answer["text"] if answer else source.get("message")
    if not isinstance(source.get("selection_only", False), bool):
        raise DesignError("选界事件标记必须为布尔值。")
    selected_geometry = measurements(source) if source.get("selection_only") else None
    if not (selected_geometry is not None and message is None) and (
            not isinstance(message, str) or not message.strip() or len(message) > 2000):
        raise DesignError("请输入不超过 2,000 字的请求。")
    state = dict(source)
    design_result = source.get("design_result")
    if design_result is not None and (not isinstance(design_result, dict) or
            design_result.get("action") not in ("start_topology", "confirm_topology", "revise_topology", "generate_plan") or
            design_result.get("status") not in ("已完成", "待确认拓扑", "待补资料", "初始假设", "硬约束冲突", "未完成")):
        raise DesignError("专业阶段回执缺少可识别的动作或状态。")
    if answer:
        state.update(message=message, answered_decision={"question": pending["question"],
                     "request": pending["request"], "answer": message})
    record = start_record(state)
    state["_task"] = record
    if state.get("upload"):
        from agents.requirements.brief_intake import upload_relation
        from orchestration.upload_intent import upload_intent
        state["attachment_relation"] = upload_relation(state)
        state["upload_mode"] = upload_intent(state)
        if state["upload_mode"] == "undecided":
            return dict(action="ask", status="waiting", suggestions=[], message=(
                "这份附件与活动草稿的来源不同。要仅作参考，还是明确替换当前项目？当前草稿已保留。")), state
    checked_reads = set()
    used, observations = set(), []
    if design_result:
        record["handoffs"] += 1
        record_completion(record, design_result["action"], design_result["status"], (state.get("topology") or {}).get("checksum"))
    for event in record["completed"]:
        if design_result and event.get("action") in FLOOR_REQUIREMENTS_ACTIONS | {"propose", "revise"} and (
                event.get("version") in {record["artifacts"].get("floor"), record["artifacts"].get("program")}):
            used.add(event["action"])
        if event.get("action") == "generate_plan" and event.get("status") == "已完成" and state.get("report") and (
                event.get("version") == (state.get("topology") or {}).get("checksum")):
            used.add("generate_plan")
    refresh_record(record, state)
    history = source.get("history") or []
    if (not isinstance(history, list) or len(history) > 6 or
        any(not isinstance(t, dict) or not isinstance(t.get("assistant"), str) or len(t["assistant"]) > 2000
            or not (isinstance(t.get("user"), str) and len(t["user"]) <= 2000
                    or "user" not in t and t.get("event") == "boundary_selected") for t in history)):
        raise DesignError("最近对话格式异常。")
    failed = bool(design_result and design_result["status"] == "未完成")
    planning = bool(not local_only and not source.get("floor") and reuse_for_draft(state))
    unmet = None
    has_result = bool(design_result and not failed)
    decision_applied = False
    bare_start = direct_start(message) and not source.get("selection_only") and not design_result
    clarify = bare_start and not (history or any(state.get(k) for k in
                                 ("upload", "boundary", "building_setback", "site_redline", "floor", "brief", "program", "research", "case_report")))

    def stage(event, **fields):
        emit(dict(kind="stage", stage="coordinator", event=event, **fields))

    def child_event(item):
        nonlocal has_result
        if item.get("analysis_checkpoint") or item.get("verified_findings") or item.get("cases") or item.get("standards"):
            has_result = True
            for key in ("cases", "standards"):
                if item.get(key):
                    context = item.get("research_context")
                    prior = state.get("research") or {}
                    checkpoint = prior if prior.get("partial") and prior.get("context") == context else {}
                    state["research"] = dict(checkpoint, context=context, partial=True, **{key: item[key]})
            if item.get("analysis_checkpoint"):
                state["analysis"] = item["analysis_checkpoint"]
            elif item.get("verified_findings"):
                old = (state.get("analysis") or {}).get("findings", [])
                state["analysis"] = {"partial": True, "findings": old + [f for f in item["verified_findings"] if f not in old]}
        emit(item)

    # Reads can be repeated against a changed draft. Never replay a write within one turn.
    for _ in range(2 * len(TOOLS) + 1):
        allowed = available(state, used)
        if failed:
            allowed &= ANSWERS | {"measure", "inspect", "recommend_cases", "retrieve_standards"}
            if "design_research" in used:
                partial = state.get("research") or {}
                for tool, key in (("recommend_cases", "cases"), ("retrieve_standards", "standards")):
                    if tool not in used and not partial.get(key):
                        allowed.add(tool)
        waiting_for_floor = False
        if pending and not answer:
            allowed.discard(pending["blocked_action"])
            if pending["blocked_action"] in FLOOR_REQUIREMENTS_ACTIONS:
                waiting_for_floor = True
                allowed -= {"revise", "propose", "confirm_topology", "start_topology", "revise_topology", "generate_plan"} | FLOOR_REQUIREMENTS_ACTIONS
            if pending["blocked_action"] in {"confirm_topology", "start_topology", "revise_topology"}:
                allowed -= {"confirm_topology", "start_topology", "revise_topology", "generate_plan"}
        elif not failed and source.get("decision_cards") is True and allowed & ANSWERS:
            allowed.add(REQUEST_DECISION)
        if design_result:
            allowed.discard(design_result["action"])
            if design_result["action"] == "generate_plan" or design_result["status"] in {"待补资料", "硬约束冲突"}:
                allowed &= ANSWERS | {"measure", "inspect", "recommend_cases", "retrieve_standards", REQUEST_DECISION}
            elif state.get("topology") == source.get("topology"):
                # Redesigning the received graph requires a new architect instruction.
                allowed -= {"start_topology", "revise_topology", "confirm_topology", "propose"}
        if record["handoffs"] >= 6:
            allowed &= ANSWERS | {"inspect", "measure"}
        if unmet:
            allowed &= ANSWERS | {"measure", "inspect"}
        floor = state.get("floor")
        has_boundary = bool(measurement_input(state) or state.get("site_redline") or state.get("building_setback") or
                            ((floor or {}).get("site", {}).get("redline") or {}).get("ring_m"))
        has_brief = bool(state.get("brief") or floor)
        handoff_ready = can_handoff(floor) and not waiting_for_floor
        data = dict(message=message, history=history, observations=observations, available=sorted(allowed),
                    boundary_selected=has_boundary, brief_available=has_brief,
                    attachment_confirmed=bool(state.get("upload")), selection_only=bool(state.get("selection_only")),
                    has_requirements=bool(state.get("program") or floor or state.get("analysis")))
        if not state.get("selection_only"):
            data["current_draft_scope"] = "floor" if floor else "zone" if state.get("program") else None
            if source.get("awaiting_research_scope"):
                data["awaiting_research_scope"] = True
            if state.get("case_report"):
                data["prior_case_report"] = state["case_report"]
        site = (floor or {}).get("site") or {}
        data["geometry"] = {"building_footprint": bool(state.get("boundary") or (site.get("footprint") or {}).get("ring_m")),
                            "site_redline": bool((site.get("redline") or {}).get("ring_m") or state.get("site_redline")),
                            "example_only": state.get("example_boundary") is True}
        data["geometry"].update(site_areas(state.get("site_redline") or (site.get("redline") or {}).get("ring_m"),
                                           state.get("building_setback") or (site.get("setback") or {}).get("ring_m")))
        if floor:
            data["floor_release_ready"] = handoff_ready
            data["project"] = {k: floor.get("project", {}).get(k) for k in ("hospital_type", "beds", "floor", "location")}
            data["saved_floor"] = dict(status=floor.get("status"), cases=len((floor.get("cases") or {}).get("options", [])),
                                       pending=floor.get("pending", []), footprint_choice_pending=bool(site.get("pending_footprint_m")))
            data["saved_floor"]["space_index"] = [[r.get("id"), r.get("name")] for r in floor.get("spaces", [])]
            data["saved_floor"]["route_names"] = [r.get("name") for r in floor.get("route_tasks", [])]
        if state.get("topology"):
            data["current_topology"] = topology_summary(state)
            data["zone_generation_ready"] = data["current_topology"]["can_generate"]
            data["generation_authorized"] = bool(authorization(state, "generate_plan"))
        data["program_confirmed"] = state.get("program_confirmed") is True
        if state.get("report"):
            data["plan_status"] = state["report"].get("status")
            data["geometry"]["generated_zone_footprint"] = plan_review(state)["evaluation"].get("generated_footprint")
        if state.get("has_topology") is True:
            data["topology_available"] = True
        if state.get("research") and "design_research" not in used:
            data["prior_research"] = state["research"]
        data["task_state"] = record
        instruction = INSTRUCTION
        if design_result:
            data["design_result"] = {k: v for k, v in design_result.items() if k != "attempts" and v is not None}
            if design_result["action"] == "generate_plan":
                if failed:
                    attempts = design_result.get("attempts") or []
                    if not isinstance(attempts, list) or any(not isinstance(a, dict) or
                            not isinstance(a.get("issues", []), list) or
                            not all(isinstance(i, dict) for i in a.get("issues", [])) for a in attempts):
                        raise DesignError("生成回执的布局检查记录格式异常。")
                    data["review"] = plan_review({"report": {"status": "no_layout_found" if attempts else "failed", "attempts": attempts}})
                else:
                    data["review"] = plan_review(state)
                instruction += "\n\n" + GENERATION_RECEIPT + "\n\n" + EVALUATION_RECEIPT
            else:
                instruction += "\n\n" + TOPOLOGY_RECEIPT
        if "review" not in data and any(item["action"] == "inspect" and item["result"].get("plan")
                                        for item in observations):
            instruction += "\n\n" + EVALUATION_RECEIPT
        if source.get("decision_cards") is True:
            instruction += DECISION_INSTRUCTION
            if answer:
                data["answered_decision"] = state["answered_decision"]
            elif pending:
                data["pending_decision"] = pending
        if selected_geometry is not None:
            data["selected_geometry"] = selected_geometry
            instruction += ("\n这是 Rhino 的建筑外边界选定事件，历史中的 boundary_selected 也只记录选界动作。"
                            "selected_geometry 描述建筑首层的外轮廓，跨度沿轮廓局部轴计算。"
                            "建筑外轮廓不能确定用地红线、临路方向、入口或医院规模。尚缺窗高、开窗或朝向时，"
                            "采光只作定性判断；性能数值与规范结论须有依据。"
                            "先承接 history 中最近的设计目标：要分析就分析已知几何对该问题的影响；要找案例就调用案例工具。"
                            "如果只有这次选界，从轮廓的尺度或形状选一项，直接说明它对门诊首层空间组织的具体影响，"
                            "再问一个能推进设计的问题。尺寸已在卡片显示。避免复述整张卡或罗列下一步菜单；"
                            "只有具体判断需要任务书里的信息时才提及上传。")
        stage("thinking")
        started = False

        def start(action):
            nonlocal started
            started = True
            stage("speaking", action=action)

        def decide():
            if allowed == {"extract"}:
                start("extract")
                return dict(action="extract", message="正在读取任务书。")
            if planning and not failed and "propose_floor" in allowed:
                start("propose_floor")
                return dict(action="propose_floor", message="沿用同一项目规模的已有调研编制首层草稿。")
            if "confirm_topology" in allowed and authorization(state, "confirm_topology"):
                start("confirm_topology")
                return dict(action="confirm_topology", message="按已确认的当前配置校验正式交接。")
            if "generate_plan" in allowed and authorization(state, "generate_plan"):
                start("generate_plan")
                return dict(action="generate_plan", message="使用已核对的当前单区拓扑启动生成。")
            if bare_start and pending and not answer and pending["blocked_action"] == "generate_plan":
                start("ask")
                return {"action": "ask", "message": "请先回答输入框上方的待决问题，再继续生成平面。"}
            if clarify:
                start("ask")
                return {"action": "ask", "message": "我会先找可参考的门诊案例，再核对项目知识库的规范。"
                        "你要做哪类门诊？大致面积、床位或日门诊量，知道一项就可以。规模未定也可以先调研。",
                        "suggestions": ["规模还没定，先做案例和规范调研。"]}
            if source.get("topology_graphs") is True and isinstance(message, str):
                command = message.strip().rstrip("。！! ")
                if command in {"进入平面拓扑", "按这版进入拓扑", "开始平面拓扑"}:
                    action = "start_topology"
                    if action in allowed:
                        start(action)
                        return dict(action=action, message="我请平面拓扑智能体基于现有设计条件推理空间组织。")
                if "revise_topology" in allowed and command.startswith(("修改拓扑：", "修改拓扑:")):
                    start("revise_topology")
                    return dict(action="revise_topology", message="我会把修改意见交给拓扑智能体，并重新核对图谱。")
            opted_research = message == "规模还没定，先做案例和规范调研。"
            if (not local_only and message == "用示例建筑轮廓拟单区清单"
                    and state.get("example_boundary") and "propose" in allowed):
                start("propose")
                text = "我先请需求分析智能体按示例建筑轮廓和已收集的资料拟定单区清单。"
                emit(dict(kind="text_delta", text=text))
                return dict(action="propose", message=text)
            confirmed = data.get("current_topology", {}).get("confirmed")
            if bare_start and "generate_plan" in allowed and (not state.get("has_topology") or local_only):
                start("generate_plan")
                message_text = "我会使用已确认的单区清单和本次试排范围，开始拓扑预测、平面生成和质检。"
                if source.get("topology_graphs") is True and not confirmed:
                    message_text = ("请先审阅并确认当前拓扑版本。" if state.get("has_topology") else
                                    "我会先准备拓扑图谱。你核对当前图谱后，就可以生成平面。")
                return dict(action="generate_plan", message=message_text)
            if local_only:
                raise DesignError("此请求需要模型或外部调研。请授权外部服务，或使用明确的拓扑与出图操作。")
            if opted_research and "design_research" in allowed and not state.get("research"):
                start("design_research")
                text = "我先请需求分析智能体检索建筑案例网页、核对规范，再结合现有条件建议下一步。"
                emit(dict(kind="text_delta", text=text))
                return {"action": "design_research", "message": text}
            options = "、".join(sorted(allowed))
            prompt = instruction + f"\n当前这一步第一行允许的动作：{options}。"
            if len(allowed) == 1:
                prompt += f"本次第一行必须逐字写 {options}，换行后用中文解释你准备做什么。"
            elif allowed == {"final", "ask"} and observations:
                prompt += "工具已经返回，请使用 observations 的结果。能答复就把 final 单独写在第一行，第二行起直接回答。"
            return stream_chat(config, prompt, data, lambda text: emit(dict(kind="text_delta", text=text)),
                               reader=lambda chunks, publish: read_decision(
                                   chunks, publish, allowed, start))

        def decide_with_recovery():
            try:
                try:
                    return decide()
                except ModelConnectionError as error:
                    if started:
                        raise IncompleteModelReply(str(error)) from error
                    stage("retry", reason="连接中断，正在重新连接模型。")
                    return decide()
            except (IncompleteModelReply, InvalidDecision):
                stage("retry", reason="动作回复不完整或无法执行，正在重新确认。")
                prompt = (instruction + "\n本轮改用 JSON 对象格式，输出 action、message 和可选 suggestions 字段。"
                          "action 必须是当前 available 列表中的一个原样英文名称。message 是面向用户的中文正文。")
                if REQUEST_DECISION in allowed:
                    prompt += "选择 request_decision 时额外输出 decision 对象，字段和单行格式要求一致。"
                reply = ask_json(config, prompt, data, structured_brief=True)
                if (not isinstance(reply.get("action"), str) or reply["action"] not in allowed or
                        not isinstance(reply.get("message"), str) or not reply["message"].strip()):
                    raise InvalidDecision("主助手未给出可执行的下一步，已保留本轮记录。")
                if reply["action"] == REQUEST_DECISION:
                    reply["decision"] = decision_details(reply.get("decision"))
                if "assignment" in reply:
                    reply["assignment"] = assignment_for(reply["action"], reply["assignment"])
                start(reply["action"])
                if reply["action"] not in FLOOR_REQUIREMENTS_ACTIONS:
                    emit(dict(kind="text_delta", text=reply["message"]))
                return reply

        try:
            reply = decide_with_recovery()
        except DesignError as error:
            if not has_result and not failed:
                raise
            completed = "；".join(TOOLS[o["action"]] for o in observations if "error" not in o["result"])
            saved = "首层需求草稿已保存。" if any("draft_summary" in o["result"] for o in observations) else None
            if not saved and all((state.get("research") or {}).get(k) for k in ("cases", "standards")) and "design_research" in used:
                saved = research_briefing(state["research"])
            if not saved:
                saved = f"已完成：{completed}。" if completed else "本轮没有返回完整成果。"
                if design_result:
                    saved = f"专业阶段{design_result['status']}。{design_result.get('detail') or ''}"
                partial = state.get("research") or {}
                if partial.get("partial") and "design_research" in used:
                    saved = "调研已保留" + "、".join(name for key, name in (("cases", "案例报告"), ("standards", "规范报告"))
                                               if partial.get(key)) + "。"
            errors = [f"{TOOLS[o['action']]}未完成：{o['result']['error']}" for o in observations if "error" in o["result"]]
            saved = "\n".join([saved] + errors)
            confirmed = {"decision_acknowledged": answer["id"]} if answer and decision_applied else {}
            return dict(status="partial" if has_result else "failed", action="final", suggestions=[],
                        message=f"{saved}\n\n后续答复中断：{error}", **confirmed), state
        action = reply["action"]
        if "task" in reply:
            update_plan(record, reply["task"])
        acknowledged = {"decision_acknowledged": answer["id"]} if answer and decision_applied else {}
        if action == REQUEST_DECISION:
            decision = create_decision(reply["decision"], message or (history[-1].get("user") if history else None))
            return dict(status="awaiting_decision", action=action, message=reply["message"], suggestions=[],
                        decision=decision, **acknowledged), state
        if action in ANSWERS | LOCAL_ACTIONS:
            status = "completed" if action == "final" else "waiting"
            if failed:
                status = "partial" if has_result else "failed"
            suggestions = clean_suggestions(reply.get("suggestions")) if action in ANSWERS else []
            if not handoff_ready and "start_topology" not in allowed:
                suggestions = [item for item in suggestions if not any(word in
                               (item["text"] if isinstance(item, dict) else item)
                               for word in ("进入平面拓扑", "进入拓扑", "开始拓扑"))]
            if action in ANSWERS and not suggestions and state.get("client_actions"):
                if handoff_ready and used & (FLOOR_REQUIREMENTS_ACTIONS | {"revise", "extract"}):
                    suggestions = ["进入平面拓扑"]
                elif action == "ask" and not has_boundary and not has_brief:
                    suggestions = [{"text": "选择用地红线", "action": "pick_site_redline"},
                                   {"text": "上传任务书", "action": "attach_brief"}, "请推荐医院设计案例。"]
            if ("design_research" in used and not failed and state.get("client_actions")
                    and not (has_boundary or has_brief or advice_only_reply(state))):
                suggestions = ["按调研编制门诊首层草稿" if hospital_scope(state) else "用示例建筑轮廓拟单区清单",
                               {"text": "选择用地红线", "action": "pick_site_redline"},
                               {"text": "上传任务书", "action": "attach_brief"}]
            body = reply["message"]
            for observation in observations:
                reason = observation["result"].get("error")
                if reason and reason not in body:
                    body += f"\n\n{TOOLS[observation['action']]}未完成：{reason}"
            transfer = {}
            if action in TOPOLOGY_ACTIONS:
                task = topology_assignment(action, message, reply.get("assignment"), state.get("answered_decision"))
                transfer["topology_task"] = task
                if task["focus"]:
                    transfer["assignment"] = {"focus": task["focus"]}
            if unmet:
                body = unmet
                status, action = "waiting", "ask"
            proof = authorization(state, action)
            if proof:
                transfer["execution_authorization"] = proof
            return dict(status=status, message=body, action=action, suggestions=suggestions, **transfer,
                        awaiting_research_scope=clarify, **acknowledged), state
        used.add(action)
        delegated = action in DELEGATED
        call_id = uuid4().hex if delegated else None
        handoff = {"handoff": {"id": action, "invocation_id": call_id, "from": "mediplan", "to": "requirements"}} if delegated else {}
        receipt_handoff = {"handoff": {"id": action, "invocation_id": call_id, "from": "requirements", "to": "mediplan"}} if delegated else {}
        stage("call", action=action, name=TOOLS[action], delegated=delegated, **handoff)
        try:
            assignment = assignment_for(action, reply["assignment"]) if "assignment" in reply else {}
            inputs = state | {"assignment": assignment, "reference_only": True,
                              "refresh_evidence": assignment.get("refresh") is True}
            if action == "inspect":
                read_key = json.dumps(assignment, sort_keys=True)
                if read_key in checked_reads:
                    raise DesignError("该版本和范围已经核对，请沿用已有回执。")
                checked_reads.add(read_key)
            if action in FLOOR_REQUIREMENTS_ACTIONS:
                inputs["requirements_request"] = prepare_floor_requirements(action, inputs, history)
                if action == "propose_floor" and project_brief_reply(state):
                    inputs["requirements_request"]["exploratory_outline"] = True
            facts, result, state = invoke_action(action, config, inputs, child_event)
        except (ValueError, RuntimeError, OSError) as exc:
            facts = {"error": str(exc)}
            stage("failed", action=action, reason=str(exc), **receipt_handoff)
            failed = True
        else:
            has_result = True
            if action == "inspect" and (reply.get("assignment") or facts.get("available_sections")):
                used.discard("inspect")
                receipt = "已查阅当前版本的指定资料。"
            elif action == "measure":
                receipt = f"{facts['area_m2']:g} m² · 最长边 {facts['longest_m']:g} m"
            elif action == "inspect":
                if facts.get("topology"):
                    graph = facts["topology"]
                    receipt = f"图谱第 {graph.get('revision', '—')} 版 · {len(graph['edges'])} 条关系"
                else:
                    receipt = f"{facts['space_count']} 项空间 · {len(facts['findings'])} 项解读"
            elif action == "propose":
                receipt = f"已拟定 {facts['space_count']} 项空间配置，待设计者核对"
            elif action in FLOOR_REQUIREMENTS_ACTIONS:
                receipt = f"首层共有 {facts['department_count']} 个分区、{facts['space_count']} 项空间"
            elif action == "extract":
                receipt = f"已整理 {facts['space_count']} 项空间 · {len(facts['findings'])} 项解读"
            elif action == "recommend_cases":
                count = len(facts.get("options", []))
                gaps = facts.get("gaps") or []
                receipt = f"已返回 {count} 个参考案例" if count else next(iter(gaps), "本次未找到可核对的案例")
            elif action == "retrieve_standards":
                count = len(facts.get("clauses", []))
                receipt = f"已返回 {count} 条规范依据" if count else "本次未找到可核对的条文"
            elif action == "design_research":
                receipt = f"已保留 {len(facts['cases']['options'])} 个案例、{len(facts['standards']['clauses'])} 条规范依据"
                if facts.get("reading_gap"):
                    receipt += "。案例解读待补。"
                    # A missing interpretation does not invalidate the verified pages or site inputs.
                    failed |= not bool(facts["cases"].get("options"))
            else:
                receipt = "已返回需求分析结果"
            if result and result.get("status") == "needs_input":
                unmet = facts.get("message") or "尚缺少完成本次修改的资料。"
            if result and (result.get("draft") is not None or result.get("status") == "unchanged") and answer and action == pending["blocked_action"]:
                decision_applied = True
            if result and result.get("draft") is not None:
                used.discard("inspect")
                checked_reads.clear()
                if action in FLOOR_REQUIREMENTS_ACTIONS | {"propose", "revise", "extract"} or state.get("floor") != source.get("floor"):
                    facts["invalidated"] = [key for key in ("topology", "report") if state.get(key)]
                    for key in ("has_topology", "topology", "confirmed_topology", "report", "selected_scheme"):
                        state.pop(key, None)
            state["_task"] = record
            refresh_record(record, state, blocked=unmet)
            if not unmet:
                record_completion(record, action, (result or {}).get("status", "read"),
                          record["artifacts"].get("floor") or record["artifacts"].get("program"))
            stage("returned", action=action, summary=receipt, result=result, task_state=deepcopy(record), **receipt_handoff,
                  **({"decision_acknowledged": answer["id"]} if decision_applied and answer and action == pending["blocked_action"] else {}))
            if action in FLOOR_REQUIREMENTS_ACTIONS:
                facts = dict(facts, draft_summary=floor_result_message(action, facts))
        observations.append(dict(action=action, result=facts))
    raise DesignError("本次调度已达到可用步骤上限。")
