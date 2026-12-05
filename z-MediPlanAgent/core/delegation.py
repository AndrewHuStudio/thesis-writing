"""Bounded LangGraph fan-out for specialist assignments with read-only tools."""

from langgraph.types import Overwrite, Send

from .tools import SHORT_TEXT, Tool, ToolError, object_schema


PARALLEL = "delegate_parallel"
WORKER = "parallel_worker"
JOIN = "parallel_join"


def delegation_tools(roles, standards):
    schemas = [standards[role.delegated_task_type].scope_schema for role in roles]
    options = ", ".join(f"{role.name}: {role.description}" for role in roles)
    tools = {"delegate": Tool("delegate", f"Assign independent work to a specialist. Available: {options}",
                              object_schema(agent={"enum": [role.name for role in roles]}, assignment=SHORT_TEXT,
                                            task_scope=schemas[0] if len(schemas) == 1 else {"anyOf": schemas}), dict)}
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
                jobs.append(Send(WORKER, {"parent": identify(state), "index": index, "args": args,
                                          "scope": scope, "child_id": child_id}))
            return jobs
        except ToolError:
            return "execute"

    def worker(job):
        args = job["args"]
        result, evidence = runtime.run_assignment(job["parent"], children[args["agent"]], args, job["scope"], job["child_id"])
        return {"parallel_results": [(job["index"], result | {"result": result["result"][:600]}, evidence)]}

    def join(state):
        call = state["messages"][-1]["tool_calls"][0]
        results = sorted(state["parallel_results"], key=lambda row: row[0])
        updates, receipt = runtime.run_tool(state, call, lambda: {"assignments": [result for _, result, _ in results]})
        updates["parallel_results"] = Overwrite([])
        if receipt["ok"]:
            updates["evidence"] = [*state.get("evidence", ()), *(item for _, _, evidence in results for item in evidence)]
        return updates

    builder.add_node(WORKER, worker)
    builder.add_node(JOIN, join)
    builder.add_edge(WORKER, JOIN)
    builder.add_conditional_edges(JOIN, after_action, outcomes)
    return route
