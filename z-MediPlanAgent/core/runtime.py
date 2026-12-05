"""Build a model-directed LangGraph with permissioned tools and subgraphs."""

import operator
from dataclasses import dataclass
from time import perf_counter, sleep
from typing import Annotated, Callable, TypedDict
from uuid import NAMESPACE_URL, uuid4, uuid5

from jsonschema import Draft202012Validator
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from langsmith import trace, tracing_context

from .model import ModelError, decode, encode
from .store import StaleState


class ToolError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def object_schema(**properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


SHORT_TEXT = {"type": "string", "minLength": 1, "maxLength": 4000, "pattern": r"\S"}
TERMINAL = ("completed", "needs_input", "blocked")
PAUSE = ("needs_input", "failed", "limit_reached")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[[dict], object]

    def definition(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}


@dataclass(frozen=True)
class Agent:
    name: str
    description: str
    prompt: str
    tools: tuple[str, ...] = ()
    read_keys: tuple[str, ...] = ()
    write_keys: tuple[str, ...] = ()
    delegates: tuple[str, ...] = ()


class Goal(TypedDict):
    goal: str


class Delegation(Goal, total=False):
    task_id: str
    parent_task_id: str


class State(Delegation, total=False):
    messages: Annotated[list[dict], operator.add]
    turn_id: str
    agent: str
    status: str
    result: str
    steps: int


def check_input(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 16_000:
        raise ValueError("Task input must contain 1 to 16000 characters")
    return value


def identity(state):
    return {key: state[key] for key in ("task_id", "parent_task_id", "agent", "turn_id")}


def emit(state, kind, **data):
    get_stream_writer()({"kind": kind, **identity(state), **data})


def error_receipt(error, code=None):
    return {"ok": False, "error": {"code": code or error.code, "message": str(error)}}


def parse(tool, call):
    raw = call["function"]["arguments"]
    if len(raw) > 24_000:
        raise ToolError("invalid_input", "Tool arguments exceed the size limit")
    try:
        args = decode(raw)
    except (ValueError, RecursionError):
        raise ToolError("invalid_input", "Tool arguments must contain valid JSON") from None
    invalid = next(Draft202012Validator(tool.parameters).iter_errors(args), None)
    if invalid:
        path = ".".join(map(str, invalid.absolute_path)) or "arguments"
        raise ToolError("invalid_input", f"{path} failed schema validation ({invalid.validator})")
    return args


class Runtime:
    def __init__(self, model, store, agents, tools=(), *, load_prompt, max_steps=14, retry_delay=0.5):
        agents, tools = tuple(agents), tuple(tools)
        self.model, self.store, self.load_prompt = model, store, load_prompt
        self.agents = {agent.name: agent for agent in agents}
        self.tools = {tool.name: tool for tool in tools}
        self.max_steps, self.retry_delay = max_steps, retry_delay
        if len(self.agents) != len(agents) or len(self.tools) != len(tools):
            raise ValueError("Agent and tool names must be unique")
        if self.tools.keys() & {"finish", "read_state", "write_state", "delegate"}:
            raise ValueError("Application tool names cannot replace core operations")
        if max_steps < 1 or retry_delay < 0:
            raise ValueError("Runtime limits are invalid")
        for agent in agents:
            if set(agent.tools) - self.tools.keys() or set(agent.delegates) - self.agents.keys():
                raise ValueError(f"Unknown tool or delegate configured for {agent.name}")
            if set(agent.write_keys) - set(agent.read_keys):
                raise ValueError("An agent must be able to read the keys it can update")
        for tool in tools:
            Draft202012Validator.check_schema(tool.parameters)

    def registry(self, agent, allow_delegation):
        tools = {name: self.tools[name] for name in agent.tools}
        tools["finish"] = Tool("finish", "Return the final message with the actual task outcome.",
                               object_schema(status={"enum": list(TERMINAL)}, message=SHORT_TEXT), dict)
        if agent.read_keys:
            schema = {"type": "array", "items": {"enum": list(agent.read_keys)}, "minItems": 1,
                      "maxItems": len(agent.read_keys), "uniqueItems": True}
            tools["read_state"] = Tool("read_state", "Read project values and revisions. Revision 0 means missing.",
                                       object_schema(keys=schema), self.read_state)
        if agent.write_keys:
            tools["write_state"] = Tool(
                "write_state", "Save a requested project artifact using its current revision. "
                "Revision 0 is valid only for missing keys. Record the result and its source revision.",
                object_schema(key={"enum": list(agent.write_keys)},
                              expected_revision={"type": "integer", "minimum": 0}, value={}), dict)
        if agent.delegates and allow_delegation:
            options = ", ".join(f"{name}: {self.agents[name].description}" for name in agent.delegates)
            tools["delegate"] = Tool("delegate", f"Assign independent work to a specialist. Available: {options}",
                                     object_schema(agent={"enum": list(agent.delegates)}, assignment=SHORT_TEXT), dict)
        return tools

    def read_state(self, args):
        return {key: {"revision": revision, "value": value}
                for key, (revision, value) in self.store.read(args["keys"]).items()}

    def graph(self, entry, *, checkpointer=None, child=False):
        agent = self.agents[entry]
        tools = self.registry(agent, not child)
        builder = StateGraph(State, input_schema=Delegation if child else Goal)

        def intake(state: State, config: RunnableConfig):
            task_id = state.get("task_id") or config.get("configurable", {}).get("thread_id") or uuid4().hex
            return {"task_id": task_id, "parent_task_id": state.get("parent_task_id"), "agent": agent.name,
                    "turn_id": uuid4().hex, "status": "running", "result": "", "steps": 0,
                    "messages": [{"role": "user", "content": check_input(state["goal"])}]}

        def choose(state):
            return self.choose(state, agent, tools)

        def execute(state):
            return self.execute(state, tools)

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
                    return "specialist_" + parse(tools["delegate"], calls[0])["agent"]
                except ToolError:
                    pass
            return "execute"

        builder.add_node("intake", intake)
        builder.add_node("choose", choose)
        builder.add_node("execute", execute)
        builder.add_edge(START, "intake")
        builder.add_edge("intake", "choose")
        outcomes = ["choose", END]
        if not child:
            builder.add_node("wait", self.wait)
            builder.add_edge("wait", "choose")
            outcomes.append("wait")
        branches = [*outcomes, "execute"]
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
    def wait(state):
        answer = interrupt({"status": state["status"], "question": state["result"], "task_id": state["task_id"]})
        messages = []
        if state["status"] == "needs_input" or answer:
            messages.append({"role": "user", "content": check_input(answer)})
        return {"messages": messages, "status": "running", "steps": 0, "turn_id": uuid4().hex, "result": ""}

    def choose(self, state, agent, tools):
        if state["steps"] >= self.max_steps:
            return {"status": "limit_reached", "result": "This turn used its model step allowance"}
        if len(encode(state["messages"]).encode()) > 192_000:
            return {"status": "blocked", "result": "Task history exceeds the model context allowance; start a new task with saved artifacts"}
        messages = [{"role": "system", "content": self.load_prompt(agent.prompt)}, *state["messages"]]
        definitions = [tool.definition() for tool in tools.values()]
        for attempt in (1, 2):
            streamed = False

            def publish(text):
                nonlocal streamed
                streamed = True
                emit(state, "model_text", text=text, provisional=True, attempt=attempt)

            try:
                model_name = getattr(self.model, "name", type(self.model).__name__)
                metadata = identity(state) | {"ls_provider": "apiyi", "ls_model_name": model_name,
                                              "ls_model_type": "chat", "attempt": attempt}
                # LangSmith gives tracing-context fields priority over span-local fields.
                with tracing_context(metadata=metadata), trace(
                    name=model_name, run_type="llm", inputs={"messages": messages, "tools": definitions}
                ) as span:
                    reply = self.model.complete(messages, definitions, publish)
                    message = {key: value for key, value in reply.items() if key != "usage"}
                    usage = self.token_usage(reply.get("usage"))
                    output = {"message": message, **({"usage_metadata": usage} if usage else {})}
                    span.end(outputs=output)
            except ModelError as error:
                retry = error.retryable and not streamed and attempt == 1
                emit(state, "model_failed", message=str(error), retrying=retry, attempt=attempt)
                if retry:
                    sleep(self.retry_delay)
                    continue
                return {"status": "failed", "result": str(error)}
            emit(state, "model_finished", model=model_name, usage=usage, attempt=attempt)
            updates = [message]
            if not message.get("tool_calls"):
                updates.append({"role": "user", "content": "Runtime protocol: call an available tool or use finish alone."})
            return {"messages": updates, "steps": state["steps"] + 1}

    @staticmethod
    def token_usage(usage):
        keys = {"prompt_tokens": "input_tokens", "completion_tokens": "output_tokens", "total_tokens": "total_tokens"}
        return {name: usage[key] for key, name in keys.items() if usage and type(usage.get(key)) is int}

    def execute(self, state, tools):
        calls = state["messages"][-1]["tool_calls"]
        if len(calls) != 1:
            error = ToolError("invalid_batch", "Issue exactly one tool call, then use its receipt")
            return {"messages": [self.receipt(state, call, error_receipt(error), perf_counter()) for call in calls]}
        call = calls[0]
        name = call["function"]["name"]
        tool = tools.get(name)

        def run():
            if tool is None:
                raise ToolError("permission_denied", "This tool is not granted to this agent")
            args = parse(tool, call)
            if name == "write_state":
                return self.store.commit(self.operation_id(state, call), **args)
            return tool.run(args)

        updates, receipt = self.run_tool(state, call, run)
        if name == "finish" and receipt["ok"]:
            updates.update(status=receipt["data"]["status"], result=receipt["data"]["message"])
        return updates

    def handoff(self, tool, subgraph):
        def invoke(state):
            call = state["messages"][-1]["tool_calls"][0]

            def run():
                args = parse(tool, call)
                child_id = self.operation_id(state, call)
                emit(state, "delegated", specialist=args["agent"], child_id=child_id)
                child = subgraph.invoke({"goal": args["assignment"], "task_id": child_id,
                                         "parent_task_id": state["task_id"]})
                return {key: child[key] for key in ("task_id", "agent", "status", "result")}

            return self.run_tool(state, call, run)[0]
        return invoke

    @staticmethod
    def operation_id(state, call):
        return str(uuid5(NAMESPACE_URL, encode([state["task_id"], state["turn_id"], state["steps"], call["id"]])))

    def run_tool(self, state, call, run):
        name = call["function"]["name"]
        started = perf_counter()
        emit(state, "tool_started", tool=name, call_id=call["id"])
        inputs = {"arguments": call["function"]["arguments"]}
        metadata = identity(state) | {"call_id": call["id"]}
        with tracing_context(metadata=metadata), trace(name=name, run_type="tool", inputs=inputs) as span:
            try:
                data = run()
                if len(encode(data).encode()) > 48_000:
                    raise ToolError("result_too_large", "Tool result exceeds the receipt size limit")
                receipt = {"ok": True, "data": data}
            except ToolError as error:
                receipt = error_receipt(error)
            except StaleState as error:
                receipt = error_receipt(error, "stale_revision") | {"current_revision": error.actual}
            except (OSError, ValueError) as error:
                emit(state, "tool_error", error_type=type(error).__name__, tool=name)
                receipt = error_receipt("The tool failed during execution", "execution_failed")
            if not receipt["ok"]:
                span.add_metadata({"error_code": receipt["error"]["code"]})
            span.end(outputs=receipt)
        message = self.receipt(state, call, receipt, started)
        return {"messages": [message]}, receipt

    @staticmethod
    def receipt(state, call, receipt, started):
        receipt = receipt | {"tool": call["function"]["name"], "call_id": call["id"],
                             "elapsed_ms": round((perf_counter() - started) * 1000)}
        emit(state, "tool_result", receipt=receipt)
        return {"role": "tool", "tool_call_id": call["id"], "content": encode(receipt)}
