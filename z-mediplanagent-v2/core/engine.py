"""Tool definitions, authority checks, and execution against one captured version."""

from copy import deepcopy
from dataclasses import dataclass, field
from threading import RLock
from jsonschema import Draft202012Validator

from .contracts import ROLES, Delegation, Result, Role, Tool, Work
from .data import encode, fingerprint, require
from .validation import validate_call

LEAD_END = {"select_candidate": "selected", "return_for_revision": "returned",
            "report_blocked": "blocked"}
CORRECTABLE = {"invalid_input", "invalid_journey", "invalid_organization", "invalid_semantics",
               "unbalanced_program", "space_mismatch", "stale_version", "candidate_mismatch",
               "pending_not_confirmed", "revision_pending"}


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


def delegation_goals(lead, allowed):
    goals = {}
    if "delegate" in allowed.get("Lead", ()):
        for option in lead.delegations:
            if option.role in allowed and set(option.tools) <= set(allowed[option.role]):
                goals.setdefault(option.role, []).append(option.goal)
    return goals


def delegate_schema(goals):
    require(goals, "missing_delegate_scope")
    return {"type": "object", "additionalProperties": False, "required": ["role", "goal"],
            "properties": {"role": {"type": "string", "enum": list(goals)},
                           "goal": {"type": "string", "enum": [g for items in goals.values() for g in items]}},
            "allOf": [{"if": {"properties": {"role": {"const": target}}},
                       "then": {"properties": {"goal": {"enum": options}}}}
                      for target, options in goals.items()]}


@dataclass
class ChildTask:
    parent: str
    role: str
    goal: str
    versions: dict
    reads: tuple
    visible: frozenset
    tools: tuple
    finished: bool = False

    def unchanged(self, context, allowed):
        return (self.parent == context["task"] and self.tools == allowed.get(self.role)
                and self.versions.items() <= context["versions"].items()
                and self.visible == set(self.reads).intersection(context["data"]))


@dataclass
class NativeReceipts:
    sequence: int | None
    versions: dict
    diagnostic_tools: tuple | None
    proofs: dict = field(default_factory=dict)


class ReadState:
    """Per-session task state for read availability and native receipt provenance."""

    def __init__(self):
        self._seen = {}
        self._receipts = {}
        self._pending = {}
        self._children = {}
        self._published = {}
        self.lock = RLock()

    def delegate(self, child, role, permissions):
        with self.lock:
            require(child.task_id not in self._children, "invalid_delegation")
            self._children[child.task_id] = ChildTask(
                child.parent_id, child.role, child.objective, dict(child.turn.versions), role.reads,
                frozenset(child.turn.data), permissions.tools[child.role])

    def check_task(self, role, task, goal, *, outbound=False):
        with self.lock:
            child = self._children.get(task)
            if outbound and self._children and role != "Lead":
                require(child is not None, "disclosure_denied")
            if child:
                require(not child.finished and (child.role, child.goal) == (role, goal), "disclosure_denied")

    def confirms(self, parent, result):
        with self.lock:
            child = self._children.get(result["task"])
            key = result["role"], result["task"]
            return (child is not None and (child.parent, child.role) == (parent, result["role"])
                    and (child.finished or key in self._receipts)
                    and self._published.get(key, {}) == result["published"])

    def available_goals(self, goals, context, allowed):
        # Only suppress a completed, unpublished objective whose next child
        # would receive the very same input. No child diagnosis crosses roles.
        with self.lock:
            used = {child.goal for task, child in self._children.items()
                    if child.finished and not self._published.get((child.role, task))
                    and child.unchanged(context, allowed)}
        return {role: [g for g in options if g not in used] for role, options in goals.items()
                if any(g not in used for g in options)}

    def finish(self, role, task):
        with self.lock:
            if task in self._children:
                require(self._children[task].role == role, "invalid_delegation")
                self._children[task].finished = True
            self._clear_feedback(role, task)
            return dict(role=role, task=task, published=dict(self._published.get((role, task), {})))

    def _clear_feedback(self, role, task):
        self._receipts.pop((role, task), None)
        self._pending.pop((role, task), None)

    def check_scope(self, role, task, permissions, *, versions=None):
        key = role, task
        with self.lock:
            if permissions.diagnostic_scope != "role_context_tools_same_role_validation":
                self._pending.pop(key, None)
                if key in self._receipts:
                    self._receipts[key].diagnostic_tools = None
            elif key in self._pending:
                (prior, allowed), _, _ = self._pending[key]
                if allowed != permissions.tools.get(role) or (versions is not None and versions != prior):
                    self._clear_feedback(role, task)

    def bind(self, role, task, versions, tool, result, sequence, permissions):
        # Only the latest native results may pass the receipt check.
        key = role, task
        name = tool.name
        digest = fingerprint([name, result])
        with self.lock:
            if result["published"]:
                self._published.setdefault(key, {}).update(result["published"])
            diagnostic = permissions.diagnostic_scope == "role_context_tools_same_role_validation"
            batch = self._receipts.get(key)
            if sequence is None or batch is None or batch.sequence != sequence:
                batch = NativeReceipts(sequence, dict(versions), permissions.tools[role] if diagnostic else None)
                self._receipts[key] = batch
            batch.versions.update(result["published"])
            # A successful once-per-version read depends on its own declared keys,
            # even when another tool in this turn publishes an unrelated document.
            required = versions | result["published"]
            if tool.once_per_version and not result["error"]:
                required = {k: versions[k] for k in tool.once_per_version}
            batch.proofs[digest] = required
            if not diagnostic:
                batch.diagnostic_tools = None
                self._pending.pop(key, None)
            if key in self._pending:
                scope, issue, read = self._pending[key]
                if result["error"]:
                    # The replacement still has to pass the disclosure boundary.
                    self._pending[key] = scope, None, read
                elif (result["published"] or not issue
                      or name == issue["name"] or result["output"].get("blocked")):
                    del self._pending[key]

    def matches(self, role, task, versions, name, result, permissions, *, delegated_only=False):
        with self.lock:
            if delegated_only and task not in self._children:
                return True
            batch = self._receipts.get((role, task))
            if batch is None or batch.versions != versions:
                return False
            if (permissions.diagnostic_scope == "role_context_tools_same_role_validation"
                    and batch.diagnostic_tools != permissions.tools[role]):
                return False
            required = batch.proofs.get(fingerprint([name, result]))
            return required is not None and required.items() <= versions.items()

    def supplement(self, role, task, versions, permissions, record, summary):
        """Keep one verified projection, never a reusable raw receipt or rejected input."""
        key = role, task
        name = record["name"]
        with self.lock:
            if permissions.diagnostic_scope != "role_context_tools_same_role_validation":
                return []
            scope = (versions, permissions.tools[role])
            prior, issue, read = self._pending.get(key, (scope, None, None))
            correction = summary.get("details") or summary.get("category") in {
                "missing_dependency", "stale_version"}
            if issue or summary.get("status") == "ok" or correction:
                require(prior == scope and self.matches(role, task, versions, name, record["result"], permissions),
                        "disclosure_denied")
            if correction:
                # A verified issue replaces the preceding one. Keep the current read
                # status stable so an unchanged rejection cannot earn another debit.
                self._pending[key] = scope, deepcopy(summary), read
                return [deepcopy(read)] if read else []
            if issue and not summary["published"] and not record["result"].get("error"):
                if summary.get("status") == "ok" and (role, task, name) in self._seen:
                    self._pending[key] = scope, issue, deepcopy(summary)
                return [deepcopy(issue)]
            return []

    @staticmethod
    def _scope(tool, versions, data):
        keys = tool.once_per_version
        if not keys or any(k not in versions or (versions[k] and k not in data) for k in keys):
            return None
        if not all(k in data for k in tool.inputs):
            return None
        return tuple(versions[k] for k in keys)

    def hidden(self, role, tool, task, versions, data):
        scope = self._scope(tool, versions, data)
        with self.lock:
            return scope is not None and self._seen.get((role, task, tool.name)) == scope

    def remember(self, role, tool, task, view):
        scope = self._scope(tool, view.versions, view.data)
        if scope is not None:
            with self.lock:
                self._seen[role, task, tool.name] = scope


def describe(role, allowed, *, reads=None, context=None):
    definitions = []

    def add(name, description, schema):
        definitions.append({"type": "function", "function": {
            "name": name, "description": description, "parameters": deepcopy(schema)}})

    for tool in role.tools:
        if tool.name not in allowed[role.name]:
            continue
        if reads is not None and reads.hidden(role.name, tool, context["task"],
                                              context["versions"], context["data"]):
            continue
        add(tool.name, tool.description, tool.schema)
    if role.name == "Lead" and "delegate" in allowed["Lead"]:
        goals = delegation_goals(role, allowed)
        require(goals or definitions, "missing_delegate_scope")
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
                    tool.name not in role_tools and tool.name != "delegate", "invalid_tool")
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
        seen.add(option.goal)
    return names


def use_tool(session, permissions, role, name, args, turn, task_id, goal, guard, *, sequence=None):
    guard()
    permissions.check(role.name, [name])
    session.reads.check_task(role.name, task_id, goal)
    tool = next((entry for entry in role.tools if entry.name == name), None)
    require(tool and set(tool.inputs + tool.history) <= set(role.reads), "undeclared_tool")
    validate_call(tool.schema, args)
    if tool.once_per_version:
        with session.reads.lock:
            require(not args and not session.reads.hidden(role.name, tool, task_id, turn.versions,
                                                         turn.data), "tool_denied")
            result = _execute(session, role, tool, args, turn, task_id, goal, guard, sequence)
            if result["error"] is None and not result["output"].get("blocked"):
                session.reads.remember(role.name, tool, task_id, turn)
    else:
        result = _execute(session, role, tool, args, turn, task_id, goal, guard, sequence)
    session.reads.bind(role.name, task_id, turn.versions, tool, result, sequence, permissions)
    return result


def _execute(session, role, tool, args, turn, task_id, goal, guard, sequence):
    view = session.snapshot(tool.inputs, role.writes, history=tool.history)
    require(turn.decision == view.decision and all(turn.versions.get(k) == v for k, v in view.versions.items())
            and all(turn.data.get(k) == view.data.get(k) for k in tool.inputs + tool.history),
            "stale_turn")
    work = Work(role.name, task_id, goal, role.reads, role.writes, deepcopy(view.data), dict(view.versions))
    result = tool.run(args, work)
    require(type(result) is Result and type(result.publish) is dict and type(result.output) is dict
            and (result.error is None or (type(result.error) is str and result.error and not result.publish)),
            "invalid_result")
    encode(result.output)
    guard()
    require(not tool.once_per_version or not result.publish, "invalid_once")
    terminal = terminal_state(role.name, tool.name, result)
    observation = (sequence, role.name, tool.name, result.error) if sequence is not None else None
    revision, published = session.publish_tool(view, result.publish, terminal=terminal, observation=observation)
    return {"output": result.output, "error": result.error, "revision": revision, "published": published}
