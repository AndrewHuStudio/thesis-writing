"""MediPlan chooses one available action at a time and observes its real result."""

from copy import deepcopy
from uuid import uuid4
import json

from orchestration.coordinator_decision import (ANSWERS, FLOOR_REQUIREMENTS_ACTIONS, InvalidDecision,
                                                assignment_for, check_candidate, clean_suggestions, read_decision, validated_plan)

from integrations.ai import ask_json
from integrations.chat_stream import IncompleteModelReply, ModelConnectionError, stream_chat
from integrations.review_trace import observe
from domain.inspect_project import inspect_project
from domain.inputs import DesignError
from domain.project_facts import active_values, fact_record, unapplied
from domain.site_capacity import site_context
from domain.floor_draft import site_areas
from domain.topology_coordination import TOPOLOGY_ACTIONS, topology_assignment
from domain.project_context import measurement_input, measurements, plan_review, topology_summary
from domain.standard_evidence import standards_caption
from agents.requirements.actions import execute_action
from agents.requirements.floor_composition import FloorEditValidationError
from agents.requirements.case_fit import case_receipt
from agents.requirements.design_research import research_briefing
from orchestration.floor_receipt import floor_result_message, prepare_floor_requirements
from orchestration.decision_dispatch import Dispatch
from orchestration.human_decision import REQUEST_DECISION, create_decision, decision_details, decision_input, floor_clarification
from orchestration.coordinator_instructions import DECISION_INSTRUCTION, INSTRUCTION
from orchestration.planning_scope import (advice_only_reply, authorization, available, can_handoff, delivered_floor,
                                           direct_start, geometry_options, project_brief_reply, research_refresh, research_tools, site_draft_request)
from orchestration.task_state import (completed as record_completion, exclude_stale_inputs, refresh_record, remember_focus,
                                      specialist_context, start_record)
from orchestration.task_delivery import MISSING, accept_task_plan, artifact_ready, finish_delivery
from tools.design_prompts import EVALUATION_RECEIPT, GENERATION_RECEIPT, TOPOLOGY_RECEIPT


TOOLS = {"measure": "测量建筑边界", "inspect": "查阅需求资料", "extract": "解读任务书",
         "propose": "拟定空间清单", "revise": "核对清单修改", "recommend_cases": "查找参考案例",
         "retrieve_standards": "本地知识库查询", "design_research": "案例与规范调研",
         "propose_floor": "编制首层需求草稿", "revise_floor": "补全首层需求草稿"}
DELEGATED = set(TOOLS) - {"measure", "inspect"}
LOCAL_ACTIONS = {"pick_boundary", "pick_site_redline", "pick_setback", "attach_brief", "confirm_topology", "generate_plan", "generate_concept",
                 "start_topology", "revise_topology"}


def invoke_action(action, config, state, emit):
    if action == "measure":
        return measurements(state), None, state
    if action == "inspect":
        return inspect_project(state), None, state
    updated = deepcopy(state)
    facts, result = execute_action(action, config, updated, emit)
    if action == "recommend_cases" and (facts.get("options") or "pages" in facts):
        updated["case_report"] = facts
    if action == "design_research" and facts.get("cases", {}).get("status") != "not_requested":
        updated["case_report"] = facts["cases"]
    return facts, result, updated

def coordinate(config, source, emit):
    reply, _ = coordinate_turn(config, source, emit)
    return reply


def coordinate_turn(config, source, emit, *, local_only=False):
    dispatch = Dispatch(source)
    if immediate := dispatch.before_turn():
        reply, state = immediate, dict(source, _task=start_record(source))
    else:
        source = dispatch.source
        api = config() if callable(config) else config
        reply, state = _coordinate_turn(api, source, emit, local_only=local_only, dispatch=dispatch)
    reply = dispatch.finish(reply)
    record = state["_task"]
    finish_delivery(record, state, reply)
    if reply.get("decision"):
        record["remaining"] = [reply["decision"]["question"], *record["remaining"]][:12]
    elif source.get("decision_answer") and not reply.get("decision_acknowledged"):
        record["remaining"] = [source["pending_decision"]["request"] or source["pending_decision"]["question"]]
    elif not record["remaining"] and reply.get("action") in TOPOLOGY_ACTIONS | {"generate_plan", "generate_concept"}:
        record["remaining"] = ["等待专业端返回本次" + reply["action"] + "的实际成果"]
    refresh_record(record, state, blocked=(reply.get("decision") or {}).get("question") or
                   (reply["message"][:300] if reply.get("status") in {"failed", "partial"} else None))
    if source.get("decision_answer"):
        reply["decision_received"] = source["decision_answer"]["id"]
    if (not dispatch.enabled and source.get("site_workflow") and not source.get("building_setback") and source.get("floor") == state.get("floor")
            and not source.get("design_result") and site_draft_request(state.get("message") or "")):
        reply["site_design_request"] = state["message"]
    reply["task_state"] = record
    state["task_state"] = record
    return reply, state


def _coordinate_turn(config, source, emit, *, local_only, dispatch):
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
            design_result.get("action") not in ("start_topology", "confirm_topology", "revise_topology", "generate_plan", "generate_concept") or
            design_result.get("status") not in ("已完成", "待确认拓扑", "待补资料", "初始假设", "硬约束冲突", "未完成")):
        raise DesignError("专业阶段回执缺少可识别的动作或状态。")
    if answer:
        state.update(message=message, answered_decision={"question": pending["question"],
                     "request": pending["request"], "answer": message,
                     **{k: answer[k] for k in ("option_id", "option_effect") if k in answer}})
    record = start_record(state)
    state["_task"] = record
    exclude_stale_inputs(record, state)
    if state.get("upload"):
        from agents.requirements.brief_intake import upload_relation
        from orchestration.upload_intent import upload_intent
        state["attachment_relation"] = upload_relation(state)
        state["upload_mode"] = upload_intent(state)
        if state["upload_mode"] == "undecided":
            return dict(action="ask", status="completed", attachment_status="awaiting_choice", suggestions=[], message=(
                "这份附件与活动草稿的来源不同。要仅作参考，还是明确替换当前项目？当前草稿已保留。")), state
    checked_reads = set()
    reconsidered = False
    used, observations = set(), []
    if design_result:
        if design_result.get("version") and design_result["version"] != (state.get("topology") or {}).get("checksum"):
            raise DesignError("专业回执对应的图谱版本已过期。")
        record["handoffs"] += 1
        record_completion(record, design_result["action"], design_result["status"], (state.get("topology") or {}).get("checksum"))
    for event in record["completed"]:
        if design_result and event.get("action") in FLOOR_REQUIREMENTS_ACTIONS | {"propose", "revise"} and (
                event.get("version") in {record["artifacts"].get("floor"), record["artifacts"].get("program")}):
            used.add(event["action"])
        if event.get("action") in {"generate_plan", "generate_concept"} and event.get("status") == "已完成" and state.get("report") and (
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
    site_analysis = (source.get("site_analysis") is True and bool(site_context(state)) and
                     not local_only and not pending and not design_result)
    unmet = None
    has_result = bool(design_result and not failed)
    decision_applied = False
    bare_start = direct_start(message) and not source.get("selection_only") and not design_result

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
        allowed -= dispatch.blocked_actions(state)
        waiting_for_floor = False
        if pending and not answer:
            allowed.discard(pending["blocked_action"])
            if pending["blocked_action"] in FLOOR_REQUIREMENTS_ACTIONS:
                waiting_for_floor = True
                allowed -= {"revise", "propose", "confirm_topology", "start_topology", "revise_topology", "generate_plan", "generate_concept"} | FLOOR_REQUIREMENTS_ACTIONS
            if pending["blocked_action"] in {"confirm_topology", "start_topology", "revise_topology"}:
                allowed -= {"confirm_topology", "start_topology", "revise_topology", "generate_plan", "generate_concept"}
        elif not failed and not dispatch.pending and (not pending or decision_applied) and source.get("decision_cards") is True and allowed & ANSWERS:
            allowed.add(REQUEST_DECISION)
        if design_result:
            allowed.discard(design_result["action"])
            if design_result["action"] in {"generate_plan", "generate_concept"} and not failed:
                allowed &= ANSWERS | {"measure", "inspect", "recommend_cases", "retrieve_standards", REQUEST_DECISION}
            elif state.get("topology") == source.get("topology") and not failed:
                # Redesigning the received graph requires a new architect instruction.
                allowed -= {"start_topology", "confirm_topology", "propose"}
                selected = (state.get("topology") or {}).get("selected")
                if not any(r.get("finding") and r["candidate_id"] == selected for r in geometry_options(state)):
                    allowed.discard("revise_topology")
        if record["handoffs"] >= 6:
            allowed &= ANSWERS | {"inspect", "measure"}
        if unmet:
            return dict(action="ask", status="completed", message=unmet, suggestions=[]), state
        floor = state.get("floor")
        has_boundary = bool(measurement_input(state) or state.get("site_redline") or state.get("building_setback") or
                            ((floor or {}).get("site", {}).get("redline") or {}).get("ring_m"))
        has_brief = bool(state.get("brief") or floor)
        handoff_ready = can_handoff(floor) and not waiting_for_floor
        data = dict(message=message, history=history, observations=observations, available=sorted(allowed),
                    boundary_selected=has_boundary, brief_available=has_brief,
                    attachment_confirmed=bool(state.get("upload")), selection_only=bool(state.get("selection_only")),
                    has_requirements=bool(state.get("program") or floor or state.get("analysis")))
        dispatch.describe(data)
        if dispatch.answers:
            record["decisions"] = (record["decisions"] + [
                dict(id=row["id"], action=row["action"], question=row["question"], answer=row["text"])
                for row in dispatch.answers if not any(d.get("id") == row["id"] for d in record["decisions"])
            ])[-12:]
        if isinstance(state.get("brief"), str) and state["brief"]:
            data["brief_excerpt"] = state["brief"][:1200]
        if state.get("analysis"):
            data["brief_findings"] = [
                {key: row[key] for key in ("title", "reading", "source", "quote") if key in row}
                for row in state["analysis"].get("findings", [])[:5] if isinstance(row, dict)
            ]
        if state.get("site_entry_selection"):
            data["marked_entrances"] = state["site_entry_selection"]
        data["collect_site"] = bool(state.get("site_workflow") and not state.get("building_setback") and not floor)
        if not state.get("selection_only"):
            data["current_draft_scope"] = "floor" if floor else "zone" if state.get("program") else None
            if state.get("case_report"):
                data["prior_case_report"] = state["case_report"]
        site = (floor or {}).get("site") or {}
        data["geometry"] = {"building_footprint": bool(state.get("boundary") or (site.get("footprint") or {}).get("ring_m")),
                            "site_redline": bool((site.get("redline") or {}).get("ring_m") or state.get("site_redline")),
                            "example_only": state.get("example_boundary") is True}
        data["geometry"].update(site_context(state) or site_areas(None, None))
        if floor:
            data["floor_release_ready"] = handoff_ready
            data["project"] = {k: floor.get("project", {}).get(k) for k in ("hospital_type", "beds", "floor", "location")}
            data["project"].update(active_values(state))
            data["saved_floor"] = dict(status=floor.get("status"), cases=len((floor.get("cases") or {}).get("options", [])),
                                       pending=floor.get("pending", []), footprint_choice_pending=bool(site.get("pending_footprint_m")))
            data["saved_floor"]["space_index"] = [[r.get("id"), r.get("name")] for r in floor.get("spaces", [])]
            data["saved_floor"]["route_names"] = [r.get("name") for r in floor.get("route_tasks", [])]
        candidate_ids = []
        if state.get("topology"):
            data["current_topology"] = topology_summary(state)
            data["concept_candidates"] = geometry_options(state)
            options = data["concept_candidates"]
            if (record.get("deliverable") == "plan" and any(not row["supported"] and
                    row["candidate_id"] == state["topology"].get("selected") for row in options)):
                candidate_ids = [row["candidate_id"] for row in options if row["supported"]]
                data["required_candidate_ids_for_generation_or_repair"] = candidate_ids
            if review := state["topology"].get("requirements_review"):
                data["topology_requirements_review"] = review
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
        data.update(concept_authorized=state.get("concept_draft") is True,
                    site_analysis_requested=site_analysis)
        instruction = INSTRUCTION
        if design_result:
            data["design_result"] = {k: v for k, v in design_result.items() if k != "attempts" and v is not None}
            if design_result["action"] in {"generate_plan", "generate_concept"}:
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
            if answer and not decision_applied and not failed and pending["blocked_action"] in allowed & FLOOR_REQUIREMENTS_ACTIONS:
                action = pending["blocked_action"]
                start(action)
                return dict(action=action, message="按已确认的选择更新首层需求。")
            if allowed == {"extract"}:
                start("extract")
                return dict(action="extract", message="正在读取任务书。")
            if not pending and authorization(state, "confirm_topology") and delivered_floor(state):
                start("final")
                return dict(action="final", message=f"当前配置已经正式交接，可继续审阅第 {state['topology'].get('revision', 1)} 版整层图谱。")
            if "confirm_topology" in allowed and authorization(state, "confirm_topology"):
                start("confirm_topology")
                return dict(action="confirm_topology", message="按已确认的当前配置校验正式交接。")
            if "generate_plan" in allowed and authorization(state, "generate_plan"):
                start("generate_plan")
                return dict(action="generate_plan", message="使用已核对的当前单区拓扑启动生成。")
            if bare_start and pending and not answer and pending["blocked_action"] == "generate_plan":
                start("ask")
                return {"action": "ask", "message": "请先回答输入框上方的待决问题，再继续生成平面。"}
            confirmed = data.get("current_topology", {}).get("confirmed")
            if bare_start and "generate_plan" in allowed and (not state.get("has_topology") or local_only):
                start("generate_plan")
                message_text = "我会使用已确认的单区清单和本次试排范围，开始拓扑预测、平面生成和质检。"
                if source.get("topology_graphs") is True and not confirmed:
                    message_text = ("请先审阅并确认当前拓扑版本。" if state.get("has_topology") else
                                    "我会先准备拓扑图谱。你核对当前图谱后，就可以生成平面。")
                return dict(action="generate_plan", message=message_text)
            if local_only and design_result:
                start("final")
                return dict(action="final", message=design_result.get("detail") or design_result["status"])
            if local_only:
                raise DesignError("此请求需要模型或外部调研。请授权外部服务，或使用明确的拓扑与出图操作。")
            options = "、".join(sorted(allowed))
            prompt = instruction + f"\n当前这一步第一行允许的动作：{options}。"
            if len(allowed) == 1:
                prompt += f"本次第一行必须逐字写 {options}，换行后用中文解释你准备做什么。"
            elif allowed == {"final", "ask"} and observations:
                prompt += "工具已经返回，请使用 observations 的结果。能答复就把 final 单独写在第一行，第二行起直接回答。"
            return stream_chat(config, prompt, data, lambda text: emit(dict(kind="text_delta", text=text)),
                               reader=lambda chunks, publish: read_decision(
                                   chunks, publish, allowed, start, candidate_ids=candidate_ids))

        def decide_with_recovery():
            try:
                try:
                    return decide()
                except ModelConnectionError as error:
                    if started:
                        raise IncompleteModelReply(str(error)) from error
                    stage("retry", reason="连接中断，正在重新连接模型。")
                    return decide()
            except (IncompleteModelReply, InvalidDecision) as error:
                observe("coordinator_retry", reason=type(error).__name__)
                stage("retry", reason="正在重新整理下一步操作。")
                prompt = (instruction + "\n本轮改用 JSON 对象格式，输出 action、message 和可选 suggestions 字段。"
                          "action 必须是当前 available 列表中的一个原样英文名称。message 是面向用户的中文正文。")
                if candidate_ids:
                    prompt += f"\n落位或返修必须输出 assignment 对象，candidate_id 选自 {candidate_ids}，reason 说明与首选的差别。"
                if REQUEST_DECISION in allowed:
                    prompt += "选择 request_decision 时额外输出 decision 对象，字段和单行格式要求一致。"
                reply = ask_json(config, prompt, data, structured_brief=True)
                if (not isinstance(reply.get("action"), str) or reply["action"] not in allowed or
                        not isinstance(reply.get("message"), str) or not reply["message"].strip()):
                    raise InvalidDecision("主助手未给出可执行的下一步，已保留本轮记录。")
                if candidate_ids and reply["action"] in {"generate_concept", "revise_topology"}:
                    if "assignment" not in reply and "candidate_id" in reply:
                        reply["assignment"] = {k: reply.get(k) for k in ("candidate_id", "reason")}
                    check_candidate(reply["action"], reply.get("assignment"), candidate_ids)
                if "task" in reply:
                    reply["task"] = validated_plan(reply["task"], reply["action"])
                if reply["action"] == REQUEST_DECISION:
                    reply["decision"] = decision_details(reply.get("decision"))
                if "assignment" in reply:
                    reply["assignment"] = assignment_for(reply["action"], reply["assignment"])
                start(reply["action"])
                emit(dict(kind="text_delta", text=reply["message"]))
                return reply

        try:
            reply = decide_with_recovery()
        except DesignError as error:
            if not has_result and not failed:
                raise
            completed = "；".join(TOOLS[o["action"]] for o in observations if o["action"] in TOOLS and "error" not in o["result"])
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
            plan = dict(reply["task"])
            facts = plan.pop("facts", {})
            if facts and not design_result and not advice_only_reply(state):
                record["project_facts"] = fact_record(record["project_facts"], facts, message)
            accept_task_plan(record, plan)
            state["task_state"] = record
        acknowledged = {"decision_acknowledged": answer["id"]} if answer and decision_applied else {}
        target = record.get("deliverable")
        if (action == "final" and not failed and not local_only and not reconsidered and target in MISSING
                and not artifact_ready(target, state) and allowed & (LOCAL_ACTIONS | FLOOR_REQUIREMENTS_ACTIONS)
                and not (pending or dispatch.pending)):
            reconsidered = True
            observations.append(dict(action="delivery_check", result=dict(reason=MISSING[target],
                                     instruction="如可继续请委派下一步。若条件不足，请说明具体阻塞或提交待决问题。")))
            continue
        if action in TOPOLOGY_ACTIONS | {"generate_plan", "generate_concept"} and unapplied(state):
            return dict(action="final", status="partial", suggestions=[], message="项目条件已更正，请先更新首层草稿，再按新版重建图谱。"), state
        if wait := dispatch.intercept(action, message, reply["message"]):
            return wait, state
        if action == REQUEST_DECISION:
            if (decision_applied and pending and pending["blocked_action"] in FLOOR_REQUIREMENTS_ACTIONS
                    and reply["decision"].get("question", "").strip() == pending["question"]):
                saved = next((o["result"]["draft_summary"] for o in reversed(observations)
                              if "draft_summary" in o["result"]), "已应用本轮决定。")
                return dict(status="completed", action="final", message=saved, suggestions=[], **acknowledged), state
            decision = create_decision(reply["decision"], message or (history[-1].get("user") if history else None))
            return dict(status="awaiting_decision", action=action, message=reply["message"], suggestions=[],
                        decision=decision, **acknowledged), state
        if action in ANSWERS | LOCAL_ACTIONS:
            status = "completed" if action in ANSWERS else "waiting"
            if failed and action in ANSWERS:
                status = "partial" if has_result else "failed"
            suggestions = clean_suggestions(reply.get("suggestions")) if action in ANSWERS else []
            if not handoff_ready and "start_topology" not in allowed:
                suggestions = [item for item in suggestions if not any(word in
                               (item["text"] if isinstance(item, dict) else item)
                               for word in ("进入平面拓扑", "进入拓扑", "开始拓扑"))]
            if not data["collect_site"]:
                suggestions = [s for s in suggestions if not isinstance(s, dict) or s.get("action") != "collect_site"]
            body = reply["message"]
            research = state.get("research") or {}
            if "design_research" in used and research.get("failures"):
                body += "\n\n" + research_briefing(research)
                if not used & FLOOR_REQUIREMENTS_ACTIONS:
                    status = "partial"
            if answer and not decision_applied and action == "final" and not failed:
                status = "awaiting_decision"
                body = f"已收到「{answer['text']}」。{TOOLS.get(pending['blocked_action'], '对应专业任务')}仍待完成，原决定卡已保留。"
            for observation in observations:
                reason = observation["result"].get("error")
                if reason and reason not in body:
                    body += f"\n\n{TOOLS[observation['action']]}未完成：{reason}"
            transfer = {}
            if action in TOPOLOGY_ACTIONS:
                task = topology_assignment(action, message, reply.get("assignment"), state.get("answered_decision"))
                transfer["topology_task"] = task
                assignment = reply.get("assignment") or {}
                if action == "revise_topology" and "candidate_id" in assignment:
                    choices = {r["candidate_id"]: r for r in geometry_options(state)}
                    graph = state.get("topology") or {}
                    if not (choices.get(graph.get("selected"), {}).get("finding")
                            and choices.get(assignment["candidate_id"], {}).get("supported")):
                        return dict(action="final", status="partial", message="当前图谱缺少可执行的候选返修。", suggestions=[]), state
                    task["candidate_repair"] = dict(assignment, base_checksum=graph["checksum"])
                if task["focus"]:
                    transfer["assignment"] = {"focus": task["focus"]}
            proof = authorization(state, action, reply.get("assignment"))
            if action == "generate_concept":
                if not proof:
                    return dict(action="final", status="partial", suggestions=[],
                                message="本次委派没有选定可落位的候选，已保留当前图谱。"), state
                if reason := (reply.get("assignment") or {}).get("reason"):
                    body = f"{body}\n\n采用 {proof['candidate_id']}。{reason}"
                    transfer["candidate_reason"] = reason
            if proof:
                transfer["execution_authorization"] = proof
            return dict(status=status, message=body, action=action, suggestions=suggestions, **transfer,
                        **acknowledged), state
        if action == "inspect" and json.dumps(reply.get("assignment") or {}, sort_keys=True) in checked_reads:
            used.add("inspect")
            observations.append(dict(action="inspect", result={"notice": "当前范围已经查阅，请沿用上一次查阅结果。"}))
            continue
        used.add(action)
        delegated = action in DELEGATED
        call_id = uuid4().hex if delegated else None
        handoff = {"handoff": {"id": action, "invocation_id": call_id, "from": "mediplan", "to": "requirements"}} if delegated else {}
        receipt_handoff = {"handoff": {"id": action, "invocation_id": call_id, "from": "requirements", "to": "mediplan"}} if delegated else {}
        stage("call", action=action, name=TOOLS[action], delegated=delegated, **handoff)
        try:
            assignment = assignment_for(action, reply["assignment"]) if "assignment" in reply else {}
            refresh = action in research_tools(state) and research_refresh(message)
            assignment.pop("refresh", None)
            inputs = state | {"assignment": assignment, "project_task": specialist_context(record), "reference_only": True,
                              "refresh_evidence": refresh}
            if action == "inspect":
                read_key = json.dumps(assignment, sort_keys=True)
                checked_reads.add(read_key)
            if action in FLOOR_REQUIREMENTS_ACTIONS:
                inputs["requirements_request"] = prepare_floor_requirements(action, inputs, history)
                if action == "propose_floor" and (project_brief_reply(state) or state.get("concept_draft")):
                    inputs["requirements_request"]["exploratory_outline"] = True
            facts, result, state = invoke_action(action, config, inputs, child_event)
        except FloorEditValidationError as error:
            observe("floor_edit_validation_failed", action=action, detail=str(error))
            reason = "首层需求修改未通过校验，已保存的草稿可继续使用。"
            stage("failed", action=action, reason=str(error), **receipt_handoff)
            if answer and action == pending["blocked_action"]:
                return dict(status="partial" if has_result else "failed", action="final", suggestions=[],
                            message="本次首层需求修改尚未保存。已收到你的选择，可继续应用这项决定。"), state
            facts = {"error": reason}
            failed = True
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
                count = facts.get("finding_count", len(facts["findings"]))
                receipt = facts.get("notice") or f"已整理 {facts['space_count']} 项空间 · {count} 项解读"
            elif action == "recommend_cases":
                receipt = case_receipt(facts)
            elif action == "retrieve_standards":
                receipt = standards_caption(facts)
                if facts.get("applicability") == "pending" and facts.get("clauses"):
                    receipt += " · 适用性待核对"
            elif action == "design_research":
                standard = facts["standards"]
                receipt = case_receipt(facts["cases"]) + "；" + standards_caption(standard)
                if facts.get("partial"):
                    receipt += "。调研部分完成，详情见工具回执。"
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
            remember_focus(record, facts, assignment)
            if decision_applied and answer and action == pending["blocked_action"]:
                choice = dict(id=answer["id"], action=action, question=pending["question"],
                              answer=answer["text"], version=record["artifacts"].get("floor") or record["artifacts"].get("program"))
                record["decisions"] = [d for d in record["decisions"] if d["id"] != choice["id"]][-11:] + [choice]
            if not unmet:
                record_completion(record, action, (result or {}).get("status", "read"),
                          record["artifacts"].get("floor") or record["artifacts"].get("program"))
            stage("returned", action=action, summary=receipt, result=result, task_state=deepcopy(record), **receipt_handoff,
                  **({"decision_acknowledged": answer["id"]} if decision_applied and answer and action == pending["blocked_action"] else {}))
            if (unmet and action in FLOOR_REQUIREMENTS_ACTIONS and result.get("clarification_required") is True
                    and source.get("decision_cards") is True and not dispatch.pending):
                next_decision = floor_clarification(action, unmet, pending["request"] if pending else message, answer)
                return dict(status="awaiting_decision", action=REQUEST_DECISION, message="需要补充一项首层需求。",
                            suggestions=[], decision=next_decision), state
            if action in FLOOR_REQUIREMENTS_ACTIONS:
                facts = dict(facts, draft_summary=floor_result_message(action, facts))
        observations.append(dict(action=action, result=facts))
    raise DesignError("本次调度已达到可用步骤上限。")
