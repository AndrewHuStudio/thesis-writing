"""Tool definitions, authority checks, and execution against one captured version."""

from copy import deepcopy
from jsonschema import Draft202012Validator

from .contracts import ROLES, Delegation, Result, Role, Tool, TurnOptions, Work
from .data import encode, require
from .handoff import delegation_goals
from .dialogue import arbitration_options
from .dialogue import REPLY_GOALS, answer_schema, blocks_selection, pending, schema as discussion_schema
from .validation import validate_call


LEAD_END = {"select_candidate": "selected", "return_for_revision": "returned",
            "report_blocked": "blocked"}
CANDIDATE_ACTIONS = {"inspect_candidate", "select_candidate", "return_for_revision"}
CORRECTABLE = {"invalid_input", "invalid_journey", "invalid_organization", "invalid_semantics",
               "unbalanced_program", "space_mismatch", "stale_version", "candidate_mismatch",
               "pending_not_confirmed", "revision_pending", "invalid_proposal"}


def terminal_state(role, name, result):
    output = result.output
    require(type(output.get("blocked", False)) is bool, "invalid_terminal")
    if name in LEAD_END and not result.error:
        terminal = LEAD_END[name]
        require(role == "Lead" and output.get("terminal") == terminal
                and set(result.publish) == {"selection"}, "invalid_terminal")
        choice = result.publish["selection"]
        states = {"pending_review", "selected"} if terminal == "selected" else {terminal}
        require(type(choice) is dict and choice.get("status") in states
                and output.get("status") == choice["status"]
                and output.get("completed") is choice.get("completed") is False
                and output.get("blocked", False) == (terminal == "blocked"), "invalid_terminal")
        if terminal != "blocked":
            require(all(k in output and output[k] == choice.get(k)
                        for k in ("layout_version", "candidate_id")), "invalid_terminal")
        if terminal == "selected":
            require(output.get("pending") == choice.get("pending"), "invalid_terminal")
        else:
            require("receipt" not in choice, "invalid_terminal")
        return terminal
    require("terminal" not in output and "selection" not in result.publish, "invalid_terminal")
    missing_input = result.error == "missing_dependency" and output.get("key") in (
        "draft", "brief", "predictions", "topology", "layout")
    if output.get("blocked") or (result.error and result.error not in CORRECTABLE and not missing_input):
        return "blocked"
    return None


def delegate_schema(goals):
    require(goals, "missing_delegate_scope")
    return {"type": "object", "additionalProperties": False, "required": ["role", "goal"],
            "properties": {"role": {"type": "string", "enum": list(goals)},
                           "goal": {"type": "string", "enum": [g for items in goals.values() for g in items]}},
            "allOf": [{"if": {"properties": {"role": {"const": target}}},
                       "then": {"properties": {"goal": {"enum": options}}}}
                      for target, options in goals.items()]}


def turn_tools(role, permissions, *, reads=None, context=None):
    """A role can hide authorized calls and narrow argument choices, never add permissions."""
    definitions = describe(role, permissions.tools, reads=reads, context=context)
    if (role.name == "Lead" and permissions.project_view and "wait_for_supplement" in permissions.tools["Lead"]
            and reads is not None and reads.confirmed_gap(context["task"], context.get("receipts", ()),
                                                         context["versions"])):
        definitions.append({"type": "function", "function": {
            "name": "wait_for_supplement", "description": "确认本次 Analyst 缺项确需用户补充。保存当前任务并等待，不封存。",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}})
    rule = role.stage_rules.get(permissions.stop_after)
    if not rule:
        return definitions
    hits, consulted = set(), set()
    last, output = None, {}
    if reads is not None:
        task, versions = context["task"], context["versions"]
        hits, consulted = reads.turn_evidence(role.name, task, versions, permissions)
        records = context.get("receipts", ())
        if len(records) == 1:
            name, result = records[0]["name"], records[0]["result"]
            require(reads.matches(role.name, task, versions, name, result, permissions), "disclosure_denied")
            if not result["error"]:
                last, output = name, deepcopy(result["output"])
    available = frozenset(entry["function"]["name"] for entry in definitions)
    choices = rule(TurnOptions(available, frozenset(permissions.evidence), frozenset(hits),
                               frozenset(consulted), last, output))
    require(type(choices) is dict and choices.keys() <= available, "invalid_tool_policy")
    offered = []
    for entry in definitions:
        tool = entry["function"]
        if tool["name"] not in choices:
            continue
        for path, values in choices[tool["name"]].items():
            field = tool["parameters"]
            for key in path:
                require(type(field) is dict and key in field, "invalid_tool_policy")
                field = field[key]
            require(type(values) is list and values and all(type(v) is str for v in values)
                    and ("enum" not in field or set(values) <= set(field["enum"])), "invalid_tool_policy")
            field["enum"] = values
        offered.append(entry)
    return offered


def ready_documents(context):
    """Preview starts with the project. A write counter alone never supplies an input."""
    if context is None:
        return {"project"}
    data, versions = context["data"], context["versions"]
    ready = {key for key in data if versions.get(key, 0) > 0}
    revision = data.get("revision")
    if revision and versions.get(revision["target_key"], 0) <= revision["replace_version"]:
        ready.discard(revision["target_key"])
    return ready


def describe(role, allowed, *, reads=None, context=None):
    definitions = []

    def add(name, description, schema):
        definitions.append({"type": "function", "function": {
            "name": name, "description": description, "parameters": deepcopy(schema)}})

    messages = (context or {}).get("discussion", ())
    if context and role.name in REPLY_GOALS and context.get("goal") == REPLY_GOALS[role.name]:
        add("discuss", "答复待处理消息。reply_to 填原 id，沿用发件人、主题、版本和房间范围。"
            "对两房关系有替代方案时用 counter，必须填 option 新关系和 basis 依据类别。"
            "无权变更或分歧无法解决时用 escalate。", answer_schema(role.name, allowed, messages))
        return definitions
    ready = ready_documents(context)
    layout = (context or {}).get("data", {}).get("layout", {})
    for tool in role.tools:
        if tool.name not in allowed[role.name]:
            continue
        if tool.required_goal and (context or {}).get("goal") != tool.required_goal:
            continue
        if tool.offer_when_ready and not set(tool.inputs) <= ready:
            continue
        if tool.name == "publish_design_organization" and "predictions" in ready:
            continue
        if tool.name == "request_revision":
            evidence = [key for key in tool.history if key in ready]
            if not evidence or layout.get("candidates"):
                continue
        if tool.name in CANDIDATE_ACTIONS and not layout.get("candidates"):
            continue
        if tool.name == "select_candidate" and blocks_selection(messages):
            continue
        if reads is not None and reads.hidden(role.name, tool, context["task"],
                                              context["versions"], context["data"]):
            continue
        add(tool.name, tool.description, tool.schema)
        if tool.name == "request_revision":
            fields = definitions[-1]["function"]["parameters"]["properties"]
            fields["source"]["enum"] = evidence
            options = arbitration_options(messages)
            if options:
                fields["arbitration"]["enum"] = options
            else:
                fields.pop("arbitration", None)
    if "discuss" in allowed[role.name]:
        add("discuss", "单独调用后交回 Lead。答复用 reply_to 引用原 id，不反向重开议题。"
            "不传自由文本，不改变委派、成果或约束。", discussion_schema(role.name, allowed))
    if role.name == "Lead" and "delegate" in allowed["Lead"]:
        goals = delegation_goals(role, allowed, replying={m["to"] for m in pending(messages)}, available=ready)
        # Local alternatives are tried before publishing. Do not repeat a published unknown.
        if layout.get("status") == "unknown" and "Layout" in goals:
            solves = {d.goal for d in role.delegations if "solve_layout" in d.tools}
            goals["Layout"] = [goal for goal in goals["Layout"] if goal not in solves]
            if not goals["Layout"]:
                del goals["Layout"]
        require(goals or definitions or delegation_goals(role, allowed), "missing_delegate_scope")
        if reads is not None:
            goals = reads.available_goals(goals, context, allowed)
        if goals:
            add("delegate", "按当前版本选择获准的角色及其对应的目标原文。委托和可见成果随子任务提供。",
                delegate_schema(goals))
    return definitions


def catalog(roles):
    require(type(roles) is dict and set(roles) == set(ROLES), "roles_incomplete")
    names = {}
    for name, role in roles.items():
        require(type(role) is Role and role.name == name, "invalid_role")
        role_tools = ["delegate"] if name == "Lead" else []
        for tool in role.tools:
            require(type(tool) is Tool and callable(tool.run) and tool.name and
                    tool.name not in role_tools and tool.name not in ("delegate", "discuss"), "invalid_tool")
            require(set(tool.inputs + tool.history) <= set(role.reads)
                    and not set(tool.inputs).intersection(tool.history), "invalid_dependencies")
            require(tool.schema.get("type") == "object", "invalid_tool_schema")
            keys = tool.once_per_version
            require(type(keys) is tuple, "invalid_once")
            if keys:
                require(all(type(k) is str for k in keys) and len(set(keys)) == len(keys)
                        and set(keys) == set(tool.inputs + tool.history)
                        and tool.inputs and tool.schema.get("properties") == {}
                        and tool.schema.get("additionalProperties") is False
                        and not tool.schema.get("required"), "invalid_once")
            Draft202012Validator.check_schema(tool.schema)
            role_tools.append(tool.name)
        names[name] = tuple(role_tools)
    seen = set()
    for option in roles["Lead"].delegations:
        require(type(option) is Delegation and option.role in ROLES[1:] and option.tools
                and set(option.tools) <= set(names[option.role]) and type(option.goal) is str
                and option.goal.strip() and option.goal not in seen, "invalid_delegation")
        first = next(t for t in roles[option.role].tools if t.name == option.tools[0])
        require(option.inputs == first.inputs and set(option.inputs) <= set(roles["Lead"].reads),
                "invalid_delegation")
        seen.add(option.goal)
    return names


def use_tool(session, permissions, role, name, args, turn, task_id, goal, guard, *, sequence=None):
    guard()
    permissions.check(role.name, [name])
    require(role.name not in REPLY_GOALS or goal != REPLY_GOALS[role.name], "tool_denied")
    session.reads.check_task(role.name, task_id, goal)
    tool = next((entry for entry in role.tools if entry.name == name), None)
    require(tool and set(tool.inputs + tool.history) <= set(role.reads), "undeclared_tool")
    require(not tool.required_goal or tool.required_goal == goal, "tool_denied")
    validate_call(tool.schema, args)
    if tool.once_per_version:
        with session.reads.lock:
            require(not args and not session.reads.hidden(role.name, tool, task_id, turn.versions,
                                                         turn.data), "tool_denied")
            result = _execute(session, role, tool, args, turn, task_id, goal, guard, sequence, permissions)
            if result["error"] is None and not result["output"].get("blocked"):
                session.reads.remember(role.name, tool, task_id, turn)
    else:
        result = _execute(session, role, tool, args, turn, task_id, goal, guard, sequence, permissions)
    session.reads.bind(role.name, task_id, turn.versions, tool, result, sequence, permissions)
    return result


def _execute(session, role, tool, args, turn, task_id, goal, guard, sequence, permissions):
    view = session.snapshot(tool.inputs, role.writes, history=tool.history)
    require(turn.decision == view.decision and all(turn.versions.get(k) == v for k, v in view.versions.items())
            and all(turn.data.get(k) == view.data.get(k) for k in tool.inputs + tool.history),
            "stale_turn")
    work = Work(role.name, task_id, goal, role.reads, role.writes, deepcopy(view.data), dict(view.versions),
                permissions.evidence, session.reads.consulted(role.name, task_id),
                permissions.repair and "request_revision" in permissions.tools.get("Lead", ()),
                autonomous=permissions.autonomous)
    result = tool.run(args, work)
    require(type(result) is Result and type(result.publish) is dict and type(result.output) is dict
            and (result.error is None or (type(result.error) is str and result.error and not result.publish)),
            "invalid_result")
    encode(result.output)
    guard()
    require(not tool.once_per_version or not result.publish, "invalid_once")
    terminal = terminal_state(role.name, tool.name, result)
    stage = permissions.stop_after
    if stage in ("brief", "topology") and not terminal and set(result.publish) == {stage}:
        terminal = stage + "_ready"
    observation = None
    if sequence is not None:
        observation = (sequence, role.name, tool.name, result.error, result.output.get("issues", ()))
    revision, published = session.publish_tool(view, result.publish, terminal=terminal, observation=observation)
    return {"output": result.output, "error": result.error, "revision": revision, "published": published}
