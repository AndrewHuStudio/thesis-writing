"""Each role chooses one action. LangGraph schedules the next role or its ToolNode."""
from copy import deepcopy
from importlib import import_module
from typing import Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.messages import AIMessage, convert_to_openai_messages
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from infrastructure.data import Denied, decode
from services.decisions import blockers
from .context import messages
from .signals import NO_PROGRESS_LIMIT, window_cycle
from .coordination import link_changes, reviewer, solve_evidence, stale_product, update_issues
from .state import Project, ROLES, identity, publish, record


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, description="具体任务、依据、已解决问题或最终选案结论")


class Response(Decision):
    resolved: list[str] = Field(default_factory=list, description="本人负责且已答复的问题编号，依据写入 reason，交他人复核")
    checks: dict[str, str] = Field(default_factory=dict, description="检查他人答复后关闭，键为待复核编号，值为具体复核证据")


class transfer(Response):
    """派发任务、直交下一专业、请对方修订或提交 Lead 评审。issue 仅填需要对方处理的新问题。"""
    target: Literal["lead", "analyst", "topology", "layout"]
    issue: str = ""
    reopen: list[str] = Field(default_factory=list, description="退回给原责任人，原因写入 reason，不能对该编号填 checks")
    refer: list[str] = Field(default_factory=list, description="将待答原编号改派给 target，保留提问者，说明依据")
    rulings: dict[str, str] = Field(default_factory=dict, description="仅 Lead 对待答编号作裁决，写明依据、处置与验法，不代替解决")


class finish(Response):
    """当前阶段验收通过，说明依据和待核项，结束任务。"""


class pause(Decision):
    """原始条件冲突或必须由用户做决定时，保存进度并请求补充说明。"""


TEAMS = {"solo": ("analyst",), "brief": ("lead", "analyst"), "design": ROLES}


def hold(state):
    reply = interrupt({"role": state["role"], "reason": state["paused"], "issues": state["issues"]})
    if reply == "stop":
        return Command(goto=END, update={"status": "stopped"})
    return Command(goto=state["role"], update=dict(status="running", paused="", recent=[],
                   progress=state["turn"], task=str(reply), last_error="",
                   events=record(state, "user", "resume", str(reply))))


def route(state, name, decision, team):
    role = state["role"]
    note = decision.reason
    if name == "pause":
        return Command(goto="hold", update=dict(status="paused", paused=note,
                       events=record(state, role, name, note)))
    updates = update_issues(state, decision, name)
    if name == "transfer":
        target = decision.target
        if target not in team or target == role:
            raise ValueError("交接对象必须是本任务内另一角色。")
        # Versioned outcomes survive via events. Do not replay obsolete tool arguments.
        return Command(goto=target, update=dict(updates, role=target, task=note,
                                                history=state["history"] | {target: []}))
    if not state.get("brief"):
        raise ValueError("尚未提交房表。")
    if blockers(state):
        raise ValueError("已采纳的依据失效，请由原决定人重新查证或修订。")
    if state["mode"] == "design":
        report = state.get("review") or {}
        if (not state.get("candidate") or not report.get("ok")
                or report.get("candidate_id") != state["candidate"]["id"]):
            raise ValueError("需要当前候选和独立复核通过记录，请先完成缺失工作。")
    return Command(goto=END, update=dict(updates, status="completed", conclusion=note))


def _research_batch(calls, available, state, invalid):
    if not 2 <= len(calls) <= 6 or any(c["name"] not in available or "state" in c["args"] for c in calls):
        return False
    names = {c["name"] for c in calls}
    if len({c["id"] for c in calls}) != len(calls):
        return False
    if names == {"record_decision"}:
        fields = ("ref", "target", "effect", "peer", "actor")
        entries = [[call["args"].get(key, "") for key in fields] for call in calls]
        if any(row in entries[:i] for i, row in enumerate(entries)):
            return False
        ids = [c["args"].get("replaces", "") for c in calls]
        if not any(ids):
            return True
        # Each renewal is still rechecked by record_decision. Changes need their own turn.
        stale = {r["decision"] for r in invalid if r["reason"] == "房表换版" and r["owner"] == state["role"]}
        previous = {r["id"]: r for r in state.get("decisions", []) if r["id"] in stale}
        read_by_owner = {r["ref"]: r["read_by"].get(state["role"]) for r in state.get("references", [])}
        for call, key in zip(calls, ids):
            if not isinstance(key, str) or key not in previous:
                return False
            old = previous.pop(key)
            if not all(call["args"].get(f, "") == old.get(f, "") for f in (*fields, "status", "basis")):
                return False
            if old["ref"] != "commission" and (not old.get("fact_digest")
                                               or read_by_owner.get(old["ref"]) != old["fact_digest"]):
                return False
        return True
    return (len(calls) <= 4 and names <= {
                "check_program", "find_evidence", "read_evidence", "search_knowledge", "lookup_access",
                "prediction_dictionary"}
            and all((c["name"], c["args"]) != (prev["name"], prev["args"])
                    for i, c in enumerate(calls) for prev in calls[:i]))


def role_node(model, role, team, tools):
    controls = {"pause": pause}
    if len(team) > 1:
        controls["transfer"] = transfer
    if role == team[0]:
        controls["finish"] = finish
    schemas = [convert_to_openai_tool(t) for t in [*tools, *controls.values()]]

    def act(state: Project, config: RunnableConfig):
        if state["turn"] - state["progress"] >= NO_PROGRESS_LIMIT:
            return route(state, "pause", pause(reason=f"连续 {NO_PROGRESS_LIMIT} 轮没有新设计成果，请核对卡点。"), team)
        turn = state["turn"] + 1
        available = {tool.name for tool in tools}
        invalid = blockers(state)
        if invalid:
            available.difference_update({"solve", "publish_topology"})
        if not state.get("references"):
            available.discard("read_evidence")
        if not state.get("references") and not state.get("brief"):
            available.discard("record_decision")
        if not state.get("candidate"):
            available.discard("inspect_plan")
        if not state.get("prediction") or window_cycle(state):
            available.discard("publish_topology")
        if (state.get("prediction") or {}).get("method") != "MLP":
            available.discard("lookup_access")
        if any(e["action"] == "check_program" for e in state["events"]):
            available.discard("check_program")
        # Different arguments can yield the same failure. A handoff or new artifact resets this check.
        for name in available.copy():
            outcomes = []
            for event in reversed(state["events"]):
                if event["action"] == "transfer" or set(event.get("published", ())) & {
                        "brief", "prediction", "topology", "candidate", "review"}:
                    break
                if event["role"] == role and event["action"] == name:
                    outcomes.append(event["note"])
            exhausted = name == "solve" and all(
                note.startswith("unknown") and "attempt_limit" in note for note in outcomes[:3])
            if len(outcomes) >= 3 and (exhausted or len(set(outcomes[:3])) == 1):
                available.discard(name)
        permitted = available | controls.keys()
        waiting = state.get("awaiting", [])
        returns = [q for q in waiting if reviewer(q, role)]
        checks = [q["id"] for q in returns if not stale_product(state, q)]
        if invalid or state["issues"] or len(checks) != len(waiting):
            permitted.discard("finish")
        allowed = [deepcopy(spec) for spec in schemas if spec["function"]["name"] in permitted]
        for spec in allowed:
            props = spec["function"]["parameters"]["properties"]
            if "resolved" in props:
                if "reopen" in props:
                    if returns:
                        props["reopen"]["items"]["enum"] = [q["id"] for q in returns]
                    else:
                        del props["reopen"]
                if checks:
                    props["checks"]["propertyNames"] = {"enum": checks}
                else:
                    del props["checks"]
                active = [q["id"] for q in state["issues"] if q["target"] == role]
                if active:
                    props["resolved"]["items"]["enum"] = active
                else:
                    del props["resolved"]
            if spec["function"]["name"] == "transfer":
                props["target"]["enum"] = [name for name in team if name != role]
                ids = [q["id"] for q in state["issues"] if role in ("lead", q["target"])]
                movable = [q["id"] for q in state["issues"] if q["id"] in ids and
                           set(team) - {role, q["target"], q["source"]}]
                if movable:
                    props["refer"]["items"]["enum"] = movable
                else:
                    del props["refer"]
                if role == "lead" and ids:
                    props["rulings"]["propertyNames"] = {"enum": ids}
                else:
                    del props["rulings"]
        try:
            answer = model.invoke(thread_id=config["configurable"]["thread_id"], turn=turn, role=role,
                                  messages=messages(state, invalid=invalid), tools=allowed)
        except Denied as error:
            if str(error) != "incomplete_response":
                raise
            # A response was received but yielded no usable decision. Never execute a fragment.
            detail = "上一轮服务响应不完整，未执行动作。保留现行成果，勿重复发布。请简短决定下一步。"
            events = record(state | {"turn": turn}, role, "invalid", detail, failure=str(error))
            update = dict(turn=turn, last_error=detail, events=events)
            if len(events) > 1 and events[-2].get("failure") == str(error):
                return Command(goto="hold", update=dict(update, status="paused", paused=detail))
            return Command(goto=role, update=update)
        update = dict(turn=turn, last_error="")
        try:
            if not answer.tool_calls or (len(answer.tool_calls) > 1
                                        and not _research_batch(answer.tool_calls, available, state, invalid)):
                raise ValueError("请只调用一个可用工具。只读最多四项。新决定或原范围换版复核各自成组，最多六项，不可重复或改判。")
            call = answer.tool_calls[0]
            name, args = call["name"], call["args"]
            if name == "finish" and name not in permitted:
                raise ValueError("请先交接待答或待他人复核的问题，当前不能结束。")
            if len(answer.tool_calls) == 1:
                key = identity(state, name, args)
            else:
                key = identity(state, "research_batch", [(c["name"], c["args"]) for c in answer.tool_calls])
            update["recent"] = (state["recent"] + [key])[-14:]
            if state["recent"].count(key) >= 2:
                return Command(
                    goto="hold", update=update | dict(status="paused", paused=f"重复动作 {role}.{name}，已暂停。",
                    events=record(state | update, role, "pause", f"拦截重复动作 {name}")))
            if name in controls:
                decision = controls[name].model_validate(args)
                command = route(state | update, name, decision, team)
                return Command(goto=command.goto, update=update | command.update)
            if name not in available or "state" in args:
                raise ValueError("此角色没有该工具或传入了保留字段。")
            call_message = convert_to_openai_messages(answer.model_copy(update={"content": ""}))
            # Each tool must see the K and D identifiers allocated by its predecessors.
            if len(answer.tool_calls) > 1 and any(
                    c["name"] in {"find_evidence", "read_evidence", "record_decision", "lookup_access"} for c in answer.tool_calls):
                update["research_batch"] = dict(remaining=answer.tool_calls[1:], receipts=[])
                answer = AIMessage("", tool_calls=[call])
            return Command(goto=role + "_tools", update=update | {"messages": [answer], "call": call_message})
        except (ValidationError, ValueError) as error:
            detail = "请核对工具参数和类型。" if isinstance(error, ValidationError) else str(error)
            events = record(state | update, role, "invalid", detail)
            if len(events) >= 3 and all(e["action"] == "invalid" for e in events[-3:]):
                return Command(goto="hold", update=update | dict(events=events, paused=detail, status="paused"))
            return Command(goto=role, update=update | dict(last_error=detail, events=events))

    return act


def receive(state: Project):
    role = state["role"]
    updated = state.copy()
    delta = {}
    for result in state["messages"]:
        artifact = result.artifact or {}
        delta.update(publish(updated, role, artifact))
        evidence = solve_evidence(result.content, state["call"]) if result.name == "solve" and not artifact else {}
        if updated.get("topology") and artifact.get("topology") and delta.get("topology"):
            evidence["link_changes"] = link_changes(updated["topology"], artifact["topology"])
        if result.name == "record_decision" and artifact:
            evidence["invalidated"] = [k for k in ("topology", "candidate", "review")
                                       if k in delta and delta[k] is None and updated.get(k)]
        delta["events"] = record(updated, role, result.name, result.content, **evidence,
                                 versions=delta.get("versions", state["versions"]), published=list(artifact))
        updated.update(delta)
    previous = state["history"].get(role, [])
    call = state["call"]
    queries = state.get("searches", {}).copy()
    for result in state["messages"]:
        if result.name == "search_knowledge":
            tool = next(c for c in call["tool_calls"] if c["id"] == result.tool_call_id)
            query = decode(tool["function"]["arguments"]).get("query")
            if isinstance(query, str):
                queries[query] = "已定位" if result.artifact else "无可用定位"
    batch = state.get("research_batch") or {}
    receipts = [*batch.get("receipts", []), *convert_to_openai_messages(state["messages"])]
    if batch.get("remaining"):
        first, *rest = batch["remaining"]
        return Command(goto=role + "_tools", update=dict(
            delta, messages=[AIMessage("", tool_calls=[first])], searches=queries,
            research_batch=dict(remaining=rest, receipts=receipts)))
    if batch:
        delta["research_batch"] = {}
    entries = previous + [[call, *receipts]]
    history = state["history"] | {role: entries[-3:]}
    return Command(goto=role, update=dict(delta, history=history, messages=[], searches=queries, call={}))


def build(model, checkpointer, mode="design"):
    team = TEAMS[mode]
    builder = StateGraph(Project)
    builder.add_node("hold", hold)
    builder.add_node("receive", receive)
    for role in team:
        tools = import_module(f"agents.{role}.tools").TOOLS
        builder.add_node(role, role_node(model, role, team, tools))
        builder.add_node(role + "_tools", ToolNode(tools, handle_tool_errors="工具执行失败，请核对参数与专业输入。"))
        builder.add_edge(role + "_tools", "receive")
    builder.add_edge(START, team[0])
    return builder.compile(checkpointer=checkpointer)
