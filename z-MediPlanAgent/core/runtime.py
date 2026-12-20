"""Build a model-directed LangGraph with permissioned tools and subgraphs."""

import operator
from dataclasses import dataclass
from functools import partial
from time import perf_counter
from typing import Annotated, NotRequired, TypedDict
from uuid import NAMESPACE_URL, uuid5

from jsonschema import Draft202012Validator
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langsmith import trace, tracing_context

from .artifacts import Artifact, handoff_artifacts, read_state, read_tool, validate_value
from .budget import DEFAULT_TASK_STEPS, ROLE_BUDGET, TASK_BUDGET, TaskBudget, positive_steps, task_identity
from .completion import CONVERSATION, READ_STATE, CompletionCheck, CompletionContext, ExecutionEvidence
from .context import HISTORY_BYTES, CONTEXT_LIMIT, RECORD_CONTEXT, save_context, task_boundary
from .continuity import (RESUMABLE, completed_assignment, current_references, pending_assignments,
                         preceding_assignment, prepare_handoff)
from .delegation import PARALLEL, WORKER, delegation_tools, install_parallel
from .feedback import visible_feedback
from .model import decode, encode
from .model_turn import complete_turn, prepare_turn
from .repeated_calls import (dependency_scope, failure_feedback, input_scope, matching_rejection, prior_receipts,
                             reject_duplicate_assignment, observation, progress_pause)
from .token_budget import TokenBudget
from .task import intake, wait
from .store import StaleState
from .tools import RESULT_LIMIT, REVISION, SHORT_TEXT, Tool, ToolError, object_schema


TERMINAL = ("completed", "needs_input", "blocked")
PAUSE = ("needs_input", "failed", "limit_reached")


@dataclass(frozen=True)
class Agent:
    name: str
    description: str
    prompt: str
    tools: tuple[str, ...] = ()
    read_keys: tuple[str, ...] = ()
    write_keys: tuple[str, ...] = ()
    delegates: tuple[str, ...] = ()
    delegated_task_type: str | None = None
    parallel_tools: tuple[str, ...] = ()


class Goal(TypedDict):
    goal: str
    task_type: NotRequired[str | None]
    task_scope: NotRequired[dict | None]
    task_budget: NotRequired[int | None]
    task_tokens: NotRequired[int | None]


class Delegation(Goal, total=False):
    task_id: str
    parent_task_id: str
    work_id: str
    task_step_limit: int
    task_token_limit: int | None
    role_step_limits: dict[str, int]
    handoff_context: dict
    inherited_evidence: list[ExecutionEvidence]
    delegation_read_only: bool


class State(Delegation, total=False):
    messages: Annotated[list[dict], operator.add]
    task_start: int
    working_context: dict
    turn_id: str
    agent: str
    status: str
    stop_reason: str | None
    pause_detail: dict | None
    result: str
    steps: int
    completion_type: str | None
    completion_scope: dict
    completion_result: dict | None
    handoff_details: dict | None
    active_observations: list[str]
    evidence: list[ExecutionEvidence]
    continuations: dict
    parallel_results: Annotated[list, operator.add]


def identity(state):
    return {key: state[key] for key in ("task_id", "parent_task_id", "agent", "turn_id", "work_id") if key in state}


def emit(state, kind, **data):
    get_stream_writer()({"kind": kind, **identity(state), **data})


def error_receipt(error, code=None):
    details = {"code": code or error.code, "message": str(error)}
    if getattr(error, "affected_entities", ()):
        details["affected_entities"] = list(error.affected_entities)
    if not getattr(error, "retry_unchanged", True):
        details["retry_unchanged"] = False
    if getattr(error, "precondition", None):
        details["precondition"] = error.precondition
    return {"ok": False, "error": details}


def parse(parameters, call):
    raw = call["function"]["arguments"]
    if len(raw) > 24_000:
        raise ToolError("invalid_input", "Tool arguments exceed the size limit", retry_unchanged=False,
                        precondition="argument_size", input_only=True)
    try:
        args = decode(raw)
    except (ValueError, RecursionError):
        raise ToolError("invalid_input", "Tool arguments must contain valid JSON", retry_unchanged=False,
                        precondition="invalid_json", input_only=True) from None
    invalid = next(Draft202012Validator(parameters).iter_errors(args), None)
    if invalid:
        path = ".".join(map(str, invalid.absolute_path)) or "arguments"
        raise ToolError("invalid_input", f"{path} failed schema validation ({invalid.validator})",
                        retry_unchanged=False, precondition=f"schema:{path}:{invalid.validator}", input_only=True)
    return args


class Runtime:
    def __init__(self, model, store, agents, tools=(), *, load_prompt, artifacts=None,
                 completion_standards=None, max_steps=14, agent_step_budgets=None, task_step_limit=DEFAULT_TASK_STEPS,
                 task_context=None, assignment_context=None, retry_delay=0.5, history_bytes=HISTORY_BYTES):
        agents, tools = tuple(agents), tuple(tools)
        self.model, self.store, self.load_prompt = model, store, load_prompt
        self.agents = {agent.name: agent for agent in agents}
        self.tools = {tool.name: tool for tool in tools}
        self.artifacts = dict(artifacts or {})
        self.published_keys = frozenset(tool.publishes for tool in tools if tool.publishes is not None)
        professional_standards = completion_standards or {}
        self.completion_standards = {"conversation": CONVERSATION, "read_state": READ_STATE}
        if self.completion_standards.keys() & professional_standards.keys():
            raise ValueError("Application completion standards cannot replace core standards")
        self.completion_standards.update(professional_standards)
        self.retry_delay = retry_delay
        if type(history_bytes) is not int or history_bytes < 1:
            raise ValueError("history_bytes must be positive")
        self.history_bytes = history_bytes
        configured_steps = dict(agent_step_budgets or {})
        if configured_steps.keys() - self.agents.keys():
            raise ValueError("Step budgets must refer to registered agents")
        self.agent_step_budgets = {name: positive_steps(configured_steps.get(name, max_steps)) for name in self.agents}
        self.token_budget = TokenBudget(store)
        self.task_budget = TaskBudget(store, task_step_limit)
        self.task_context = task_context
        self.assignment_context = assignment_context
        if len(self.agents) != len(agents) or len(self.tools) != len(tools):
            raise ValueError("Agent and tool names must be unique")
        if self.tools.keys() & {"finish", "read_state", "read_artifact", "write_state", "delegate", PARALLEL, RECORD_CONTEXT.name}:
            raise ValueError("Application tool names cannot replace core operations")
        if retry_delay < 0:
            raise ValueError("Runtime limits are invalid")
        delegation_targets = {name for agent in agents for name in agent.delegates}
        for agent in agents:
            if set(agent.tools) - self.tools.keys() or set(agent.delegates) - self.agents.keys():
                raise ValueError(f"Unknown tool or delegate configured for {agent.name}")
            if set(agent.write_keys) - set(agent.read_keys):
                raise ValueError("An agent must be able to read the keys it can update")
            missing = set(agent.write_keys) - self.artifacts.keys()
            if missing:
                raise ValueError(f"No artifact schema registered for {agent.name}: {', '.join(sorted(missing))}")
            if agent.delegated_task_type and agent.delegated_task_type not in self.completion_standards:
                raise ValueError(f"Unknown delegated task type for {agent.name}")
            output_keys = set(agent.write_keys)
            for name in agent.tools:
                key = self.tools[name].publishes
                if key is not None:
                    if key not in agent.read_keys:
                        raise ValueError(f"{agent.name} cannot read the artifact {key} published by {name}")
                    output_keys.add(key)
            if agent.name in delegation_targets:
                missing_capabilities = [
                    label for configured, label in (
                        (agent.tools, "professional tools"),
                        (output_keys, "validated artifact output"),
                        (agent.delegated_task_type in professional_standards, "professional completion standard"),
                    ) if not configured
                ]
                if missing_capabilities:
                    raise ValueError(f"Cannot delegate to {agent.name}: missing {', '.join(missing_capabilities)}")
            if set(agent.parallel_tools) - set(agent.tools) or any(self.tools[name].publishes for name in agent.parallel_tools):
                raise ValueError(f"Parallel tools for {agent.name} must be granted read-only tools")
        for tool in tools:
            Draft202012Validator.check_schema(tool.parameters)
            if tool.publishes is not None and (
                tool.publishes not in self.artifacts
                or "expected_revision" not in tool.parameters.get("required", ())
                or tool.parameters.get("properties", {}).get("expected_revision") != REVISION
            ):
                raise ValueError(f"Publication tool {tool.name} requires a registered artifact and expected_revision")
        for artifact in self.artifacts.values():
            Draft202012Validator.check_schema(artifact.schema)
        for standard in self.completion_standards.values():
            Draft202012Validator.check_schema(standard.scope_schema)
        self.store.backfill_dependencies({key: partial(self.saved_dependencies, artifact)
                                          for key, artifact in self.artifacts.items() if artifact.dependencies})

    @staticmethod
    def saved_dependencies(artifact, value):
        return artifact.dependencies(value) if Draft202012Validator(artifact.schema).is_valid(value) else ()

    def completion_scope(self, task_type, scope):
        if scope is None:
            scope = {}
        if task_type is None and scope == {}:
            return scope
        if not isinstance(task_type, str) or task_type not in self.completion_standards:
            raise ValueError("Select a registered task_type for the completion scope")
        schema = self.completion_standards[task_type].scope_schema
        issue = next(Draft202012Validator(schema).iter_errors(scope), None)
        if issue:
            raise ValueError(f"Invalid task_scope for {task_type} at {issue.json_path}: {issue.message}")
        return scope

    def validate_completion(self, state):
        task_type = state.get("completion_type")
        evidence = tuple(state.get("evidence", ()))
        scope = state.get("completion_scope", {})
        standard = self.completion_standards.get(task_type)
        metadata = identity(state) | {"task_type": task_type or "unclassified", "evidence_count": len(evidence)}
        with trace("validate_completion", run_type="chain", inputs={"scope": scope}, metadata=metadata) as span:
            check = (standard.check(CompletionContext(scope, evidence, self.store.read, self.store.published_history)) if standard else
                     CompletionCheck("The caller must select a task_type and scope before this task can be marked completed"))
            verified = check.reason is None
            span.add_metadata({"verified": verified})
            span.end(outputs={"verified": verified, "reason": check.reason, "result": check.result})
        emit(state, "completion_checked", task_type=task_type, verified=verified, reason=check.reason)
        if not verified:
            raise ToolError("completion_unverified", check.reason)
        return check

    def registry(self, agent, allow_delegation, *, read_only=False):
        tools = {name: self.tools[name] for name in (agent.parallel_tools if read_only else agent.tools)}
        if allow_delegation:
            tools[RECORD_CONTEXT.name] = RECORD_CONTEXT
        else:
            # A specialist can save working notes. Original user confirmations enter via the handoff.
            notes = {key: RECORD_CONTEXT.parameters["properties"][key] for key in ("decisions", "pending")}
            tools[RECORD_CONTEXT.name] = Tool(RECORD_CONTEXT.name, "Save your current decisions or pending work.",
                                              object_schema(**notes) | {"required": [], "minProperties": 1}, dict)
        tools["finish"] = Tool("finish", "Return the final message with the actual task outcome.",
                               object_schema(status={"enum": list(TERMINAL)}, message=SHORT_TEXT), dict)
        if agent.read_keys:
            schema = {"type": "array", "items": {"enum": list(agent.read_keys)}, "minItems": 1,
                      "maxItems": len(agent.read_keys), "uniqueItems": True}
            tools["read_state"] = Tool("read_state", "Read project values and revisions. Revision 0 means missing. "
                                       "Published or large values return a reference for read_artifact.",
                                       object_schema(keys=schema),
                                       lambda args: read_state(self.store.read, args["keys"], self.published_keys,
                                                               describe=self.store.describe))
            tools["read_artifact"] = read_tool(self.store.read, agent.read_keys, describe=self.store.describe,
                                               read_revision=self.store.read_revision)
        if agent.write_keys and not read_only:
            schemas = [self.artifacts[key].schema | {"title": key} for key in agent.write_keys]
            tools["write_state"] = Tool(
                "write_state", "Save a requested project artifact using its current revision. "
                "Revision 0 is valid only for missing keys. Use the value schema titled with the chosen key.",
                object_schema(key={"enum": list(agent.write_keys)},
                              expected_revision=REVISION,
                              value=schemas[0] if len(schemas) == 1 else {"anyOf": schemas}), dict)
        if agent.delegates and allow_delegation:
            specialists = [self.agents[name] for name in agent.delegates]
            tools.update(delegation_tools(specialists, self.completion_standards))
        return tools

    def artifact_validator(self, key):
        return partial(validate_value, key, self.artifacts[key])

    def scope_is_read_only(self, task_type, scope):
        standard = self.completion_standards.get(task_type)
        return bool(standard and standard.read_only and standard.read_only(scope))

    def scoped_tools(self, state, tools):
        if self.scope_is_read_only(state.get("completion_type"), state.get("completion_scope", {})):
            return {name: tool for name, tool in tools.items() if name != "write_state" and tool.publishes is None}
        return tools

    def graph(self, entry, *, checkpointer=None, child=False, read_only=False):
        agent = self.agents[entry]
        tools = self.registry(agent, not child, read_only=read_only)
        builder = StateGraph(State, input_schema=Delegation if child else Goal)
        restricted = self.registry(agent, False, read_only=True) if child and not read_only else tools

        def available(state):
            registered = restricted if state.get("delegation_read_only") else tools
            return self.scoped_tools(state, registered)

        def choose(state):
            return self.choose(state, agent, available(state))

        def execute(state):
            return self.execute(state, available(state))

        def after_action(state):
            if state["status"] == "running":
                return "choose"
            if not child and state["status"] in PAUSE:
                return "wait"
            return END

        def after_choice(state):
            if state["status"] != "running":
                return after_action(state)
            calls = state["messages"][-1].get("tool_calls", [])
            if not calls:
                return "choose"
            if len(calls) == 1 and calls[0]["function"]["name"] == "delegate" and "delegate" in tools:
                try:
                    return "specialist_" + parse(tools["delegate"].parameters, calls[0])["agent"]
                except ToolError:
                    pass
            if len(calls) == 1 and calls[0]["function"]["name"] == PARALLEL and PARALLEL in tools:
                return parallel_route(state, calls[0])
            return "execute"

        builder.add_node("intake", partial(intake, self, agent, child))
        builder.add_node("choose", choose)
        builder.add_node("execute", execute)
        builder.add_edge(START, "intake")
        builder.add_edge("intake", "choose")
        outcomes = ["choose", END]
        if not child:
            builder.add_node("wait", partial(wait, self, emit))
            builder.add_edge("wait", "choose")
            outcomes.append("wait")
        branches = [*outcomes, "execute"]
        if PARALLEL in tools:
            parallel_route = install_parallel(builder, self, [self.agents[name] for name in agent.delegates],
                                              tools[PARALLEL], parse, identity, after_action, outcomes)
            branches.append(WORKER)
        for specialist in agent.delegates if not child else ():
            node = "specialist_" + specialist
            subgraph = self.graph(specialist, child=True)
            builder.add_node(node, self.handoff(tools["delegate"], subgraph))
            builder.add_conditional_edges(node, after_action, outcomes)
            branches.append(node)
        builder.add_conditional_edges("choose", after_choice, branches)
        builder.add_conditional_edges("execute", after_action, outcomes)
        return builder.compile(checkpointer=checkpointer, name=entry)

    @staticmethod
    def stop_for_task_budget(state, budget):
        emit(state, "task_budget_exhausted", budget=budget, stop_reason=TASK_BUDGET)
        return {"status": "limit_reached", "stop_reason": TASK_BUDGET,
                "result": "The total task budget is exhausted. Authorize additional model steps to continue."}

    def choose(self, state, agent, tools):
        role_limit = state.get("role_step_limits", {}).get(agent.name, self.agent_step_budgets[agent.name])
        if state["steps"] >= role_limit:
            total = self.task_budget.inspect(state)
            if total and total["remaining"] == 0:
                return self.stop_for_task_budget(state, total)
            emit(state, "step_budget_exhausted", steps=state["steps"], budget=role_limit, stop_reason=ROLE_BUDGET)
            return {"status": "limit_reached", "stop_reason": ROLE_BUDGET,
                    "result": "This turn used its model step allowance"}
        task_type = state.get("completion_type")
        standard = self.completion_standards.get(task_type)
        task_limit = state.get("task_step_limit", self.task_budget.default_limit)
        available = self.task_budget.inspect(state) or {"limit": task_limit, "used": 0, "remaining": task_limit}
        contract = {"task_type": task_type, "scope": state.get("completion_scope", {}),
                    "criteria": standard.description if standard else "Caller has not selected a task type",
                    "budget": {"task": available, "role": {"limit": role_limit, "used": state["steps"]}}}
        if state.get("task_token_limit"):
            contract["budget"]["tokens"] = self.token_budget.inspect(state)
        if self.task_context and (context := self.task_context(state)):
            contract["project_work"] = context
        if state.get("handoff_context"):
            contract["handoff"] = state["handoff_context"]
        if resumable := pending_assignments(state, agent.delegates):
            contract["resumable_assignments"] = resumable
        system = {"role": "system", "content": self.load_prompt(agent.prompt)
                  + "\n\nCurrent task completion standard: " + encode(contract)}
        messages, definitions, context_metrics = prepare_turn(
            self.model, state, system, tools, agent.read_keys, contract["scope"], self.history_bytes)
        emit(state, "context_prepared", **context_metrics)
        if context_metrics["context_bytes"] > CONTEXT_LIMIT:
            return {"status": "limit_reached", "stop_reason": "context_limit",
                    "result": "Required task context exceeds the model request allowance. "
                              "Continue with narrower inputs and saved artifact references."}
        accepted, budget = self.task_budget.claim(state)
        if not accepted:
            return self.stop_for_task_budget(state, budget)
        return complete_turn(self, state, messages, definitions, identity(state) | context_metrics, budget, emit)

    def finish_result(self, state, args):
        if args["status"] != "completed":
            return args
        check = self.validate_completion(state)
        return args | {"message": check.message or args["message"]} | (
            {"completion": check.result} if check.result is not None else {})

    def execute(self, state, tools):
        calls = state["messages"][-1]["tool_calls"]
        if len(calls) != 1:
            error = ToolError("invalid_batch", "Issue exactly one tool call, then use its receipt")
            return {"messages": [self.receipt(state, call, error_receipt(error), perf_counter()) for call in calls]}
        call = calls[0]
        name = call["function"]["name"]
        tool = tools.get(name)
        args = None
        working = None

        def run():
            nonlocal args, working
            if tool is None:
                raise ToolError("permission_denied", "This tool is not granted to this agent")
            if name == "write_state":
                # The store validates the artifact after checking for a committed operation.
                parameters = tool.parameters | {"properties": tool.parameters["properties"] | {"value": {}}}
                args = parse(parameters, call)
                return self.store.commit(self.operation_id(state, call),
                                         validate=self.artifact_validator(args["key"]),
                                         dependencies=self.artifacts[args["key"]].dependencies, **args)
            args = parse(tool.parameters, call)
            if name == PARALLEL:
                raise ToolError("invalid_input", "Parallel assignments must have distinct scopes for the same agent")
            if name == RECORD_CONTEXT.name:
                history = state["messages"]
                start = state["task_start"] if "task_start" in state else task_boundary(history, state["goal"])
                working = save_context(state.get("working_context", {}), args, history, start)
                return {"updated": list(args)}
            if tool.publishes is not None:
                return self.store.publish(self.operation_id(state, call), key=tool.publishes,
                                          expected_revision=args["expected_revision"], request=[name, args],
                                          produce=partial(tool.run, args),
                                          validate=self.artifact_validator(tool.publishes),
                                          dependencies=self.artifacts[tool.publishes].dependencies)
            if name == "finish":
                return self.finish_result(state, args)
            return tool.run(args)

        updates, receipt = self.run_tool(state, call, run, tool=tool)
        if name == "finish" and receipt["ok"]:
            status = receipt["data"]["status"]
            updates.update(status=status, result=receipt["data"]["message"],
                           stop_reason=None if status == "completed" else status,
                           handoff_details=receipt["data"].get("handoff_details"),
                           completion_result=receipt["data"].get("completion"))
        elif name == RECORD_CONTEXT.name:
            if receipt["ok"]:
                updates["working_context"] = working
        elif name not in ("finish", PARALLEL) and args is not None:
            item = ExecutionEvidence(tool=name, agent=state["agent"], call_id=call["id"], task_id=state["task_id"],
                                     arguments=args, receipt=receipt)
            if receipt["ok"] and (name == "write_state" or tool.publishes is not None):
                item["artifact"] = receipt["data"]
            updates["evidence"] = [*state.get("evidence", ()), item]
        return updates

    def assignment_scope(self, args, state=None):
        role = self.agents[args["agent"]]
        previous = preceding_assignment(state, args) if state is not None else None
        requested = args.get("task_scope", previous["scope"] if previous else None)
        if previous and requested != previous["scope"]:
            raise ToolError("invalid_continuation", "The scope changed; assign new work instead of inheriting receipts")
        try:
            return self.completion_scope(role.delegated_task_type, requested)
        except ValueError as error:
            raise ToolError("invalid_input", str(error)) from error

    def run_assignment(self, state, subgraph, args, scope, child_id, *, prepared=None, read_only=False):
        child_keys = self.agents[args["agent"]].read_keys
        previous = preceding_assignment(state, args)
        read_only = read_only or bool(previous and previous.get("read_only"))
        handoff, inherited = prepared if prepared is not None else prepare_handoff(self.store, state, args, child_keys)
        if self.assignment_context is not None:
            handoff = handoff | self.assignment_context(state, args)
        emit(state, "delegated", specialist=args["agent"], child_id=child_id, resume_from=args.get("resume_from"))
        child = subgraph.invoke({"goal": args["assignment"], "task_id": child_id,
                                 "parent_task_id": state["task_id"], "task_scope": scope,
                                 "work_id": task_identity(state), "handoff_context": handoff,
                                 "task_token_limit": state.get("task_token_limit"),
                                 "inherited_evidence": inherited, "delegation_read_only": read_only,
                                 "task_step_limit": state.get("task_step_limit", self.task_budget.default_limit),
                                 "role_step_limits": state.get("role_step_limits", self.agent_step_budgets)})
        evidence = child.get("evidence", [])
        result = {key: child.get(key) for key in ("task_id", "agent", "status", "stop_reason", "result")}
        if details := child.get("handoff_details"):
            result.update(details)
        if child.get("pause_detail"):
            result["pause_detail"] = child["pause_detail"]
        result["budget"] = self.task_budget.inspect(child)
        result["role_budget"] = {"used": child["steps"], "limit": child.get("role_step_limits", {}).get(
            child["agent"], self.agent_step_budgets[child["agent"]])}
        result["resumable"] = result["status"] in RESUMABLE
        refs = handoff_artifacts(evidence, child["agent"], child_keys)
        allowed = self.agents[state["agent"]].read_keys
        result["artifacts"], changed = current_references(self.store, refs, allowed)
        if changed:
            result["changed_artifacts"] = changed
        completion = child.get("completion_result")
        if isinstance(completion, dict):
            feedback = visible_feedback(completion, allowed)
            revisions = [row for row in completion.get("revisions", ())
                         if row["before"]["key"] in allowed and row["after"]["key"] in allowed]
            if feedback:
                result["feedback"] = feedback
            if revisions:
                result["revisions"] = revisions
        if not refs and completion is not None:
            result["completion"] = ({key: value for key, value in completion.items() if key not in ("feedback", "revisions")}
                                    if isinstance(completion, dict) else completion)
        saved = completed_assignment(child, scope, evidence, child_keys, resume_from=args.get("resume_from"))
        return result, [item for item in evidence if item not in inherited], saved

    def handoff(self, tool, subgraph):
        def invoke(state):
            call = state["messages"][-1]["tool_calls"][0]
            child_evidence, continued = [], {}

            def run():
                args = parse(tool.parameters, call)
                scope = self.assignment_scope(args, state)
                task_type = self.agents[args["agent"]].delegated_task_type
                if (self.scope_is_read_only(state.get("completion_type"), state.get("completion_scope", {}))
                        and not self.scope_is_read_only(task_type, scope)):
                    raise ToolError("permission_denied", "A read-only task can only delegate a read-only scope")
                result, evidence, saved = self.run_assignment(state, subgraph, args, scope,
                                                              self.operation_id(state, call))
                child_evidence.extend(evidence)
                continued[result["task_id"]] = saved
                return result

            updates, receipt = self.run_tool(state, call, run, tool=tool)
            if receipt["ok"]:
                updates["evidence"] = [*state.get("evidence", ()), *child_evidence]
                updates["continuations"] = state.get("continuations", {}) | continued
            return updates
        return invoke

    @staticmethod
    def operation_id(state, call):
        return str(uuid5(NAMESPACE_URL, encode([state["task_id"], state["turn_id"], state["steps"], call["id"]])))

    def run_tool(self, state, call, run, *, tool=None):
        name = call["function"]["name"]
        started = perf_counter()
        emit(state, "tool_started", tool=name, call_id=call["id"])
        inputs = {"arguments": call["function"]["arguments"]}
        metadata = identity(state) | {"call_id": call["id"]}
        allowed = self.agents[state["agent"]].read_keys
        scope = dependency_scope(self.store, tool, allowed)
        history = list(prior_receipts(state, call)) if tool is not None else []
        schema = input_scope(tool)
        with tracing_context(metadata=metadata), trace(name=name, run_type="tool", inputs=inputs) as span:
            try:
                if name == "delegate":
                    reject_duplicate_assignment(self.store, history, inputs["arguments"], allowed)
                cached = matching_rejection(history, inputs["arguments"], scope, schema)
                if cached and (cached["scope"] == schema or scope == dependency_scope(self.store, tool, allowed)):
                    receipt = {"ok": False, "error": cached}
                else:
                    data = run()
                    if len(encode(data).encode()) > RESULT_LIMIT:
                        raise ToolError("result_too_large", "Tool result exceeds the receipt size limit")
                    receipt = {"ok": True, "data": data}
                    if tool and (tool.observation or name in ("read_state", "read_artifact")):
                        observation(self.store, state, call, receipt, allowed, schema)
            except ToolError as error:
                receipt = error_receipt(error)
                stable_scope = schema if error.input_only else scope
                if (error.precondition and not error.retry_unchanged and stable_scope is not None
                        and (error.input_only or scope == dependency_scope(self.store, tool, allowed))):
                    receipt["error"]["scope"] = stable_scope
            except StaleState as error:
                receipt = error_receipt(error, "stale_revision") | {"current_revision": error.actual}
            except (OSError, ValueError) as error:
                emit(state, "tool_error", error_type=type(error).__name__, tool=name)
                receipt = error_receipt("The tool failed during execution", "execution_failed")
            if not receipt["ok"]:
                span.add_metadata({"error_code": receipt["error"]["code"]})
                if feedback := failure_feedback(history, call, state["agent"], receipt["error"], state):
                    receipt["execution_feedback"] = feedback
                    span.add_metadata({"feedback_kind": feedback["kind"], "feedback_occurrences": feedback["occurrences"]})
            span.end(outputs=receipt)
        message = self.receipt(state, call, receipt, started)
        return {"messages": [message], **progress_pause(receipt)}, receipt

    @staticmethod
    def receipt(state, call, receipt, started):
        receipt = receipt | {"tool": call["function"]["name"], "call_id": call["id"],
                             "elapsed_ms": round((perf_counter() - started) * 1000)}
        emit(state, "tool_result", receipt=receipt)
        return {"role": "tool", "tool_call_id": call["id"], "content": encode(receipt)}
