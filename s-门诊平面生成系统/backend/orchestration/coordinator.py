"""MediPlan chooses one available action at a time and observes its real result."""

from copy import deepcopy
import json

from integrations.ai import ask_json
from integrations.chat_stream import IncompleteModelReply, ModelConnectionError, publish_text, stream_chat
from domain.inputs import DesignError
from domain.topology_coordination import TOPOLOGY_ACTIONS, requirements_feedback, topology_assignment
from domain.project_context import inventory, measurement_input, measurements, plan_review, topology_summary
from agents.requirements.actions import execute_action
from agents.requirements.design_research import research_briefing
from orchestration.human_decision import REQUEST_DECISION, create_decision, decision_details, decision_input
from orchestration.coordinator_instructions import DECISION_INSTRUCTION, INSTRUCTION


TOOLS = {"measure": "测量建筑边界", "inspect": "查阅需求资料", "extract": "解读任务书",
         "propose": "拟定空间清单", "revise": "核对清单修改", "recommend_cases": "查找参考案例",
         "retrieve_standards": "检索规范条文", "design_research": "案例与规范调研",
         "propose_floor": "编制首层需求草稿", "revise_floor": "补全首层需求草稿"}
DELEGATED = set(TOOLS) - {"measure", "inspect"}
FLOOR_REQUIREMENTS_ACTIONS = {"propose_floor", "revise_floor"}
ANSWERS = {"final", "ask"}
LOCAL_ACTIONS = {"pick_boundary", "pick_site_redline", "attach_brief", "confirm_topology", "generate_plan",
                 "start_topology", "revise_topology"}


class InvalidDecision(DesignError):
    pass


def clean_suggestions(items):
    if not isinstance(items, list):
        return []
    clean = {}
    for item in items:
        text = item.get("text") if isinstance(item, dict) else item
        if not isinstance(text, str):
            continue
        text = text.strip()
        if not text or len(text) > 64 or any(ord(ch) < 32 for ch in text):
            continue
        action = item.get("action") if isinstance(item, dict) else None
        if action in ("pick_boundary", "pick_site_redline", "attach_brief"):
            clean[text] = {"text": text, "action": action}
        else:
            clean.setdefault(text, text)
    return list(clean.values())[:3]


def read_decision(chunks, publish, allowed, start):
    header = ""
    chunks = iter(chunks)
    for chunk in chunks:
        first, separator, rest = chunk.partition("\n")
        header += first
        if len(header) > 2400:
            break
        if separator:
            parts = header.strip().split(maxsplit=1)
            action = parts[0].lower() if parts else ""
            if action not in allowed or len(parts) > 1 and action not in ANSWERS | TOPOLOGY_ACTIONS | {REQUEST_DECISION, "recommend_cases", "revise_floor", "design_research"}:
                break
            suggestions = []
            payload = {}
            if action == REQUEST_DECISION:
                try:
                    payload["decision"] = decision_details(json.loads(parts[1] if len(parts) > 1 else "null"))
                except ValueError as error:
                    raise InvalidDecision(str(error)) from error
            elif len(parts) > 1 and action not in ANSWERS:
                try:
                    payload["assignment"] = assignment_for(action, json.loads(parts[1]))
                except ValueError as error:
                    raise InvalidDecision("委派的资料缺口或修改范围格式无效。") from error
            elif len(parts) > 1:
                try:
                    suggestions = clean_suggestions(json.loads(parts[1]))
                except json.JSONDecodeError:
                    pass
            start(action)
            body = publish_text(rest.lstrip(), chunks,
                                (lambda _: None) if action in FLOOR_REQUIREMENTS_ACTIONS else publish,
                                trim_end=True)
            return {"action": action, "message": body["message"], "suggestions": suggestions, **payload}
    raise InvalidDecision("主助手返回了未开放的动作或格式不完整的回复。")


def assignment_for(action, value):
    if not isinstance(value, dict):
        raise InvalidDecision("委派说明须为对象。")
    if action == "design_research" and set(value) == {"resume"} and value["resume"] is True:
        return value
    if action in TOPOLOGY_ACTIONS | {"recommend_cases"} and set(value) == {"focus"}:
        focus = value["focus"]
        if isinstance(focus, str) and 0 < len(focus.strip()) <= 300:
            return {"focus": focus.strip()}
    if action == "revise_floor" and value and not value.keys() - {"space_ids", "routes"}:
        if all(isinstance(items, list) and len(items) <= 100 and
               all(isinstance(s, str) and 0 < len(s) <= 120 for s in items) for items in value.values()):
            return value
    raise InvalidDecision("无法识别本次委派范围。")


def invoke_action(action, config, state, emit):
    if action == "measure":
        return measurements(state), None, state
    if action == "inspect":
        return inventory(state), None, state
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
        return {"extract"}
    if "design_research" not in used:
        options.update({"recommend_cases", "retrieve_standards"})
    if not used & {"recommend_cases", "retrieve_standards", "design_research"}:
        options.add("design_research")
    if state.get("client_actions"):
        options.update({"pick_boundary", "pick_site_redline", "attach_brief"})
        if can_handoff(state.get("floor")):
            options.add("confirm_topology")
        ready = (topology_summary(state)["can_generate"] if state.get("topology") else direct_start(state.get("message")))
        if (state.get("program_confirmed") is True and state.get("boundary") and state.get("program")
                and not state.get("floor") and ready):
            options.add("generate_plan")
        if state.get("topology_graphs") is True:
            if not state.get("has_topology") and (not state.get("floor") or state["floor"].get("spaces")):
                options.add("start_topology")
            if state.get("has_topology") is True:
                options.add("revise_topology")
    if state.get("floor"):
        options.add("revise_floor")
    else:
        options.update({"propose", "propose_floor"})
    if state.get("program") or state.get("floor"):
        options.add("revise")
    drafting = {"propose", "revise"} | FLOOR_REQUIREMENTS_ACTIONS
    if used & drafting:
        options -= drafting
    return options - used


def direct_start(message):
    return isinstance(message, str) and message.strip().rstrip("。！! ") in {
        "生成平面", "开始生成", "直接生成", "直接生成平面", "开始生成平面", "我想生成平面", "帮我生成平面",
        "请帮我生成门诊平面", "按已确认清单生成平面", "按这个清单生成平面", "确认生成平面"}


def prepare_floor_requirements(action, state, history):
    fields = ("boundary", "building_footprint", "site_redline", "explicit_boundary_roles", "entrance_edge",
              "entrance_point", "example_boundary", "brief", "analysis", "research", "case_report", "program",
              "answered_decision", "assignment")
    return dict(action=action, message=state["message"], current_draft=state.get("floor"),
                topology_review=requirements_feedback(state) if action == "revise_floor" else {},
                previous_user_requests=[turn["user"] for turn in history if "user" in turn],
                **{key: state[key] for key in fields if state.get(key) is not None})


def floor_result_message(action, facts):
    changes = facts["changes"]
    summary = (f"{facts['department_count']} 个功能分区、{facts['space_count']} 项空间和 {facts['route_count']} 条主要流线。"
               f"清单净面积合计 {facts['area_account']['scheduled_net_m2']:g} m²。")
    sections = [("已编制首层需求草稿，包含" + summary) if action == "propose_floor" else
                ("已更新同一份首层草稿，现有" + summary if changes else "本轮没有需要写入原稿的清单或流线改动。")]
    cases = [change for change in changes if change["basis"]["kind"] == "case"]
    if cases:
        if action == "propose_floor":
            sections.append("**案例在这版草稿中的用法**\n\n" + "\n".join(
                f"- {row['name']}参考了《{row['basis']['case_name']}》。{row['basis']['reason']}" for row in cases))
    if action == "revise_floor" and changes:
        fields = {"name": ("名称", ""), "department": ("分区", ""), "count": ("数量", " 处"),
                  "target_net_m2": ("单处净面积", " m²"), "gross_m2": ("分区建面", " m²"), "total_m2": ("首层建面", " m²")}
        edits = []
        for row in changes:
            title = f"{row['operation']}{row['category']}「{row['name']}」"
            if row.get("id"):
                title += f"（{row['id']}）"
            before, after = row.get("before", {}), row.get("after", {})
            values = []
            for key, value in after.items():
                label, unit = fields[key]
                previous = f"{before[key]}{unit} → " if before.get(key) is not None else ""
                values.append(f"{label} {previous}{value}{unit}")
            details = "，" + "、".join(values) if values else ""
            edits.append(f"- {title}{details}。{row['basis']['label']}。{row['basis']['reason']}")
        sections.append("**本轮改动**\n\n" + "\n".join(edits))
    if facts["pending"]:
        sections.append(f"**待确认**　{facts['pending'][0]['question']}")
    if facts["area_account"]["issues"]:
        sections.append("**面积核对**　" + facts["area_account"]["issues"][0])
    return "\n\n".join(sections)


def coordinate(config, source, emit):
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
    used, observations = set(), []
    history = source.get("history") or []
    if (not isinstance(history, list) or len(history) > 6 or
        any(not isinstance(t, dict) or not isinstance(t.get("assistant"), str) or len(t["assistant"]) > 2000
            or not (isinstance(t.get("user"), str) and len(t["user"]) <= 2000
                    or "user" not in t and t.get("event") == "boundary_selected") for t in history)):
        raise DesignError("最近对话格式异常。")
    failed = bool(design_result and design_result["status"] == "未完成")
    has_result = bool(design_result and not failed)
    decision_applied = False
    bare_start = direct_start(message) and not source.get("selection_only") and not design_result
    clarify = bare_start and not (history or any(state.get(k) for k in
                                 ("upload", "boundary", "floor", "brief", "program", "research", "case_report")))

    def stage(event, **fields):
        emit(dict(kind="stage", stage="coordinator", event=event, **fields))

    def child_event(item):
        nonlocal has_result
        if item.get("verified_findings") or item.get("cases") or item.get("standards"):
            has_result = True
            for key in ("cases", "standards"):
                if item.get(key):
                    context = item.get("research_context")
                    prior = state.get("research") or {}
                    checkpoint = prior if prior.get("partial") and prior.get("context") == context else {}
                    state["research"] = dict(checkpoint, context=context, partial=True, **{key: item[key]})
            if item.get("verified_findings"):
                state["analysis"] = {"findings": item["verified_findings"]}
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
            allowed &= ANSWERS | {"measure", "inspect", "recommend_cases", "retrieve_standards", REQUEST_DECISION}
        floor = state.get("floor")
        has_boundary = bool(measurement_input(state) or state.get("site_redline") or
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
        if floor:
            data["floor_release_ready"] = handoff_ready
            data["project"] = {k: floor.get("project", {}).get(k) for k in ("hospital_type", "beds", "floor", "location")}
            data["saved_floor"] = dict(status=floor.get("status"), cases=len((floor.get("cases") or {}).get("options", [])),
                                       pending=floor.get("pending", []), footprint_choice_pending=bool(site.get("pending_footprint_m")))
            data["saved_floor"]["space_index"] = [[r.get("id"), r.get("name")] for r in floor.get("spaces", [])]
            data["saved_floor"]["route_names"] = [r.get("name") for r in floor.get("route_tasks", [])]
        if state.get("topology"):
            data["current_topology"] = topology_summary(state)
            data["zone_generation_ready"] = data["current_topology"]["can_generate"] and "generate_plan" in allowed
        data["program_confirmed"] = state.get("program_confirmed") is True
        if state.get("report"):
            data["plan_status"] = state["report"].get("status")
        if state.get("has_topology") is True:
            data["topology_available"] = True
        if state.get("research") and "design_research" not in used:
            data["prior_research"] = state["research"]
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
            instruction += ("\n这是同一任务的专业回执。根据实际成果交付或按原任务补查。新图须经建筑师看过再确认。"
                            "失败时说明原因与保留的旧版本。不得把旧图或旧预览当作本次新成果。")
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
                    action = "confirm_topology" if handoff_ready and "confirm_topology" in allowed else "start_topology"
                    if action in allowed:
                        start(action)
                        return dict(action=action, message="我请平面拓扑智能体基于现有设计条件推理空间组织。")
                if "revise_topology" in allowed and command.startswith(("修改拓扑：", "修改拓扑:")):
                    start("revise_topology")
                    return dict(action="revise_topology", message="我会把修改意见交给拓扑智能体，并重新核对图谱。")
            opted_research = message == "规模还没定，先做案例和规范调研。"
            if message == "用示例建筑轮廓拟单区清单" and state.get("example_boundary") and "propose" in allowed:
                start("propose")
                text = "我先请需求分析智能体按示例建筑轮廓和已收集的资料拟定单区清单。"
                emit(dict(kind="text_delta", text=text))
                return dict(action="propose", message=text)
            if bare_start and "generate_plan" in allowed and not state.get("has_topology"):
                start("generate_plan")
                message_text = ("我会先准备拓扑图谱。你核对当前图谱后，就可以生成平面。"
                                if source.get("topology_graphs") is True else
                                "我会使用已确认的单区清单和建筑外轮廓，开始拓扑预测、平面生成和质检。")
                return dict(action="generate_plan", message=message_text)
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
            saved = next((o["result"]["draft_summary"] for o in reversed(observations)
                          if o["action"] in FLOOR_REQUIREMENTS_ACTIONS and "draft_summary" in o["result"]), None)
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
                        message=f"{saved}\n\n后续答复中断：{error}", **confirmed)
        action = reply["action"]
        acknowledged = {"decision_acknowledged": answer["id"]} if answer and (decision_applied or not failed) else {}
        if action == REQUEST_DECISION:
            decision = create_decision(reply["decision"], message or (history[-1].get("user") if history else None))
            return dict(status="awaiting_decision", action=action, message=reply["message"], suggestions=[],
                        decision=decision, **acknowledged)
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
                    suggestions = [{"text": "选择建筑红线", "action": "pick_boundary"},
                                   {"text": "上传任务书", "action": "attach_brief"}, "请推荐医院设计案例。"]
            if "design_research" in used and not failed and state.get("client_actions") and not (has_boundary or has_brief):
                suggestions = ["用示例建筑轮廓拟单区清单", {"text": "选择建筑外轮廓", "action": "pick_boundary"},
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
            return dict(status=status, message=body, action=action, suggestions=suggestions, **transfer,
                        awaiting_research_scope=clarify, **acknowledged)
        used.add(action)
        delegated = action in DELEGATED
        handoff = {"handoff": {"id": action, "from": "mediplan", "to": "requirements"}} if delegated else {}
        receipt_handoff = {"handoff": {"id": action, "from": "requirements", "to": "mediplan"}} if delegated else {}
        stage("call", action=action, name=TOOLS[action], delegated=delegated, **handoff)
        try:
            assignment = assignment_for(action, reply["assignment"]) if "assignment" in reply else {}
            inputs = state | {"assignment": assignment, "reference_only": bool(design_result or pending and not answer or failed or "inspect" in used)}
            if action in FLOOR_REQUIREMENTS_ACTIONS:
                inputs["requirements_request"] = prepare_floor_requirements(action, inputs, history)
            facts, result, state = invoke_action(action, config, inputs, child_event)
        except (ValueError, RuntimeError, OSError) as exc:
            facts = {"error": str(exc)}
            stage("failed", action=action, reason=str(exc), **receipt_handoff)
            failed = True
        else:
            has_result = True
            if action == "measure":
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
                receipt = f"已返回 {count} 个参考案例" if count else "本次未找到可核对的案例"
            elif action == "retrieve_standards":
                count = len(facts.get("clauses", []))
                receipt = f"已返回 {count} 条规范依据" if count else "本次未找到可核对的条文"
            elif action == "design_research":
                receipt = f"已保留 {len(facts['cases']['options'])} 个案例、{len(facts['standards']['clauses'])} 条规范依据"
                failed |= bool(facts.get("reading_gap"))
            else:
                receipt = "已返回需求分析结果"
            if result and result.get("draft") is not None and answer and action == pending["blocked_action"]:
                decision_applied = True
            stage("returned", action=action, summary=receipt, result=result, **receipt_handoff,
                  **({"decision_acknowledged": answer["id"]} if decision_applied and answer and action == pending["blocked_action"] else {}))
            if result and result.get("draft") is not None:
                used.discard("inspect")
                if action in FLOOR_REQUIREMENTS_ACTIONS | {"propose", "revise", "extract"} or state.get("floor") != source.get("floor"):
                    facts["invalidated"] = [key for key in ("topology", "report") if state.get(key)]
                    for key in ("has_topology", "topology", "confirmed_topology", "report", "selected_scheme"):
                        state.pop(key, None)
            if action in FLOOR_REQUIREMENTS_ACTIONS:
                facts = dict(facts, draft_summary=floor_result_message(action, facts))
        observations.append(dict(action=action, result=facts))
    raise DesignError("本次调度已达到可用步骤上限。")
