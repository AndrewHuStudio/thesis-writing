"""Bounded LangGraph fan-out for specialist assignments with read-only tools."""

from langgraph.types import Overwrite, Send

from .continuity import prepare_handoff
from .tools import SHORT_TEXT, Tool, ToolError, object_schema


PARALLEL = "delegate_parallel"
WORKER = "parallel_worker"
JOIN = "parallel_join"


def delegation_tools(roles, standards):
    schemas = [standards[role.delegated_task_type].scope_schema for role in roles]
    options = ", ".join(f"{role.name}: {role.description}" for role in roles)
    schema = object_schema(agent={"enum": [role.name for role in roles]}, assignment=SHORT_TEXT,
                           task_scope=schemas[0] if len(schemas) == 1 else {"anyOf": schemas},
                           resume_from={"type": "string", "minLength": 1, "maxLength": 64})
    schema |= {"required": ["agent", "assignment"],
               "anyOf": [{"required": ["task_scope"]}, {"required": ["resume_from"]}]}
    tools = {"delegate": Tool("delegate", f"Assign work to a specialist. Use resume_from with a prior unfinished "
                              f"assignment ID to retain its scope and saved work. Available: {options}", schema, dict)}
    jobs = [object_schema(agent={"const": role.name}, assignment=SHORT_TEXT,
                          task_scope=standards[role.delegated_task_type].scope_schema)
            for role in roles if role.parallel_tools]
    if jobs:
        tools[PARALLEL] = Tool(PARALLEL, "Run 2 or 3 independent read-only specialist assignments in parallel. "
                               "Do not use when an assignment depends on another assignment's result.",
                               object_schema(assignments={"type": "array", "minItems": 2, "maxItems": 3,
                                                          "items": {"oneOf": jobs}}), dict)
    return tools


def install_parallel(builder, runtime, roles, tool, parse, identify, after_action, outcomes):
    children = {role.name: runtime.graph(role.name, child=True, read_only=True) for role in roles if role.parallel_tools}

    def route(state, call):
        try:
            assignments = parse(tool.parameters, call)["assignments"]
            jobs = []
            seen = []
            for index, args in enumerate(assignments):
                scope = runtime.assignment_scope(args)
                identity = (args["agent"], scope)
                if identity in seen:
                    return "execute"
                seen.append(identity)
                child_id = runtime.operation_id(state, call | {"id": f"{call['id']}:{index}"})
                fields = ("work_id", "task_start", "task_step_limit", "task_token_limit", "role_step_limits")
                parent = identify(state) | {key: state[key] for key in fields if key in state}
                prepared = prepare_handoff(runtime.store, state, args, runtime.agents[args["agent"]].read_keys)
                jobs.append(Send(WORKER, {"parent": parent, "index": index, "args": args,
                                          "scope": scope, "child_id": child_id, "prepared": prepared}))
            return jobs
        except ToolError:
            return "execute"

    def worker(job):
        args = job["args"]
        result, evidence, saved = runtime.run_assignment(job["parent"], children[args["agent"]], args, job["scope"],
                                                          job["child_id"], prepared=job.get("prepared"), read_only=True)
        return {"parallel_results": [(job["index"], result | {"result": result["result"][:600]}, evidence, saved)]}

    def join(state):
        call = state["messages"][-1]["tool_calls"][0]
        results = sorted(state["parallel_results"], key=lambda row: row[0])
        updates, receipt = runtime.run_tool(state, call, lambda: {"assignments": [row[1] for row in results]})
        updates["parallel_results"] = Overwrite([])
        if receipt["ok"]:
            updates["evidence"] = [*state.get("evidence", ()), *(item for row in results for item in row[2])]
            updates["continuations"] = state.get("continuations", {}) | {row[1]["task_id"]: row[3] for row in results
                                                                          if len(row) > 3}
        return updates

    builder.add_node(WORKER, worker)
    builder.add_node(JOIN, join)
    builder.add_edge(WORKER, JOIN)
    builder.add_conditional_edges(JOIN, after_action, outcomes)
    return route
