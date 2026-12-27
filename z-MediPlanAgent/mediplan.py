"""Assemble MediPlan V2 and provide its headless command-line entry point."""

import argparse
import asyncio
import sqlite3
import sys
from pathlib import Path
from uuid import UUID, uuid4

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import APIError
from langsmith.utils import LangSmithError

from checkpoint_storage import PackedCheckpoints
from core.budget import TASK_BUDGET, TaskBudget, positive_steps
from core.model import ApiyiModel, decode, encode
from core.observability import observe, settings, trace_url
from core.store import Store
from core.token_budget import (
    INSUFFICIENT_TOKENS,
    MISSING_REQUEST_BOUND,
    TOKEN_BUDGET,
    TokenBudget,
    token_limit,
    token_pause_kind,
)
from core.workspace import STATE, prepare_workspace

ROLE_STEP_BUDGETS = {"lead": 40, "analyst": 60, "topology": 80, "layout": 100}
DEFAULT_RECURSION_LIMIT = 1000


PROMPTS = Path(__file__).resolve().parent / "prompts"


def load_prompt(name):
    return "\n\n".join(
        (PROMPTS / f"{key}.md").read_text(encoding="utf-8-sig").strip()
        for key in (("group/protocol", name) if name.startswith("group/") else ("runtime", name))
    )


TASKS = (
    "area_analysis",
    "area_delivery",
    "requirements",
    "topology",
    "ground_delivery",
    "layout",
)


def __getattr__(name):
    # Preserve the general assembly's public inspection hooks without importing its old geometry stack.
    if name in {"Runtime", "COMPLETION_STANDARDS"}:
        from agents import general

        return getattr(general, name)
    raise AttributeError(name)


def group_project(store):
    records = store.read(["project", "design_brief", "floor_layout"])
    record = records["project"][1]
    if not isinstance(record, dict) or "layout_site" not in record:
        return False
    # Existing publications remain inspectable. New site commissions cannot opt into legacy synthesis.
    return all(
        not records[k][0] or records[k][1].get("engine") == "independent"
        for k in ("design_brief", "floor_layout")
    )


def mediplan(model, store, *, checkpointer=None, knowledge_service=None, local_research=False, **limits):
    if group_project(store):
        from agents.group_design import build

        if "max_steps" not in limits:
            limits.setdefault("agent_step_budgets", ROLE_STEP_BUDGETS)
        from os import environ
        if store.read(["project"])["project"][1].get("commission_contract"):
            from agents.commission_design import runtime
            return runtime(model,store,load_prompt,**limits).graph("lead",checkpointer=checkpointer)
        if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "brief09":
            from agents.brief_design import runtime

            handoff = environ.get("MEDIPLAN_HANDOFF_EXPERIMENT")
            if handoff in ("contacts11b", "decisions13"):
                if environ.get("MEDIPLAN_ROOM_TARGETS") != "programme-area/1":
                    raise ValueError("Structured handoff requires programme-area/1")
                limits.update(structure11=True, contacts11b="rank")
                if handoff == "decisions13":
                    limits["decisions13"] = True
            return runtime(model, store, load_prompt, **limits).graph("lead", checkpointer=checkpointer)
        if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "joint08":
            from agents.coop_design import runtime

            return runtime(model, store, load_prompt, **limits).graph("lead", checkpointer=checkpointer)
        if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "layers06":
            from agents.layer_design import runtime
            return runtime(model,store,load_prompt,**limits).graph("lead",checkpointer=checkpointer)
        if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "scale05":
            from agents.scale_design import runtime
            return runtime(model, store, load_prompt, **limits).graph("lead", checkpointer=checkpointer)
        return build(model, store, load_prompt, checkpointer, **limits)
    from agents.general import assemble

    return assemble(
        model,
        store,
        checkpointer=checkpointer,
        knowledge_service=knowledge_service,
        local_research=local_research,
        load_prompt=load_prompt,
        budgets=ROLE_STEP_BUDGETS,
        runtime_type=getattr(sys.modules[__name__], "Runtime"),
        **limits,
    )


def delivery_state(store, state):
    from agents.group_design import delivery_state as delivery
    return delivery(store, state)


def graph_config(task_id):
    return {
        "configurable": {"thread_id": task_id},
        "recursion_limit": DEFAULT_RECURSION_LIMIT,
        "metadata": {"thread_id": task_id, "task_id": task_id, "application": "mediplan-v2"},
    }


def continue_graph(snapshot, message, task_options=None, *, additional_steps=None, additional_tokens=None):
    status = snapshot.values.get("status")
    task_options = task_options or {}
    if not snapshot.values:
        raise ValueError("No saved task matched this ID in the selected project database")
    cause = snapshot.values.get("stop_reason")
    token_pause = token_pause_kind(snapshot.values) if cause == TOKEN_BUDGET and snapshot.interrupts else None
    if additional_tokens is not None:
        token_limit(additional_tokens)
        if token_pause != INSUFFICIENT_TOKENS:
            raise ValueError("Use --extend-tokens only at an insufficient-token pause")
        if task_options or additional_steps is not None:
            raise ValueError(
                "Authorize tokens on the same task without changing its classification or step budget"
            )
        return True, Command(resume={"message": message, "additional_tokens": additional_tokens})
    if cause == TOKEN_BUDGET and token_pause != MISSING_REQUEST_BOUND:
        if message or task_options or additional_steps is not None:
            if token_pause == INSUFFICIENT_TOKENS:
                raise ValueError("Use --extend-tokens to authorize additional tokens for this task")
            raise ValueError("Inspect the saved token stop and reconcile the prior attempt before continuing")
        return False, None
    exhausted = bool(snapshot.interrupts) and snapshot.values.get("stop_reason") == TASK_BUDGET
    if additional_steps is not None:
        positive_steps(additional_steps)
        if not exhausted:
            raise ValueError("Use --extend-steps only for an exhausted task budget")
        if task_options:
            raise ValueError("Continue the same task when authorizing additional steps")
        return True, Command(resume={"message": message, "additional_steps": additional_steps})
    if exhausted:
        if message or task_options:
            raise ValueError("Use --extend-steps to authorize a budget extension for this task")
        return False, None
    if snapshot.interrupts:
        if {"task_budget", "task_tokens"} & task_options.keys():
            raise ValueError("The starting budget cannot change when resuming an interrupted task")
        if status == "needs_input" and message is None:
            return False, None
        if task_options and snapshot.values.get("completion_type"):
            raise ValueError("Use the existing standard when resuming an interrupted classified task")
        answer = {"message": message or "", **task_options} if task_options else message or ""
        return True, Command(resume=answer)
    if snapshot.next:
        if message or task_options:
            raise ValueError("Resume the unfinished graph step before adding a follow-up message")
        return True, None
    if task_options and not message:
        raise ValueError("Pass --message with the completion standard for the follow-up task")
    return (True, {"goal": message, **task_options}) if message else (False, None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        type=Path,
        default=STATE / "project.sqlite3",
        help="Project SQLite file (default: workspace/state/project.sqlite3)",
    )
    parser.add_argument("--env-file", type=Path, help="Use this file instead of the default local settings")
    parser.add_argument("--events", action="store_true", help="Emit JSONL graph events to stderr")
    parser.add_argument(
        "--trace", action="store_true", help="Send private-payload traces to MediPlan-V2 and verify the link"
    )
    parser.add_argument(
        "--local-research", action="store_true", help="Use local-only knowledge retrieval for this run"
    )
    parser.add_argument(
        "--synthetic-trace",
        action="store_true",
        help="Include input/output content; use only with synthetic test data",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed").add_argument("context", type=Path)
    start = commands.add_parser("start")
    start.add_argument("goal")
    resume = commands.add_parser("resume")
    resume.add_argument("task_id", type=UUID)
    resume.add_argument("--message")
    resume.add_argument(
        "--extend-steps", type=int, help="Authorize additional model steps for an exhausted task"
    )
    resume.add_argument(
        "--extend-tokens", type=int, help="Authorize additional tokens for the current paused task"
    )
    for task in (start, resume):
        task.add_argument("--task-type", choices=["conversation", "read_state", *TASKS])
        task.add_argument("--task-scope", help="JSON scope for the selected task type")
        task.add_argument("--task-steps", type=int, help="Cumulative model step budget for a new task")
        task.add_argument("--task-tokens", type=int, help="Hard cumulative chat token limit for a new task")
    commands.add_parser("inspect").add_argument("task_id", type=UUID)
    commands.add_parser("handoff", help="Export the current floor with geometry checks")
    args = parser.parse_args(argv)
    try:
        prepare_workspace()
        if args.command == "handoff":
            if not args.db.is_file():
                raise ValueError("Project database not found")
            store = Store(args.db)
            from tools.group_design import handoff
            if not group_project(store):
                raise ValueError("Open an independent ground-floor project")
            print(encode(handoff(store)))
            return 0
        store = Store(args.db)
        if args.command == "seed":
            context = decode(args.context.read_text(encoding="utf-8-sig"))
            from tools.commission_contract import normalize_context
            store.seed(normalize_context(context))
            print(encode({"keys": list(context)}))
            return 0
        from tools.application_configuration import apply_settings
        apply_settings(args.env_file)
        values = settings(args.env_file)
        model = None if args.command == "inspect" else ApiyiModel.from_agent_config(values)
        task_id = str(getattr(args, "task_id", None) or uuid4())
        config = graph_config(task_id)
        with SqliteSaver.from_conn_string(str(args.db)) as saver:
            saver.serde = PackedCheckpoints(saver.serde)
            graph = mediplan(model, store, checkpointer=saver, local_research=args.local_research)
            snapshot = graph.get_state(config)
            if args.command == "inspect":
                if not snapshot.values:
                    raise ValueError("Task not found in this project")
                summary = {
                    "pending_nodes": list(snapshot.next),
                    "budget": TaskBudget(store).inspect(snapshot.values),
                }
                if snapshot.values.get("task_token_limit"):
                    summary["token_budget"] = TokenBudget(store).inspect(snapshot.values)
                if snapshot.values.get("completion_type") == "ground_delivery":
                    summary["delivery"] = delivery_state(store, snapshot.values)
                print(encode(dict(snapshot.values) | summary))
                return 0
            task_options = {}
            if args.command=="start" and args.task_type is None and group_project(store):
                task_options.update(task_type="ground_delivery",task_scope=dict(operation="design"))
            if args.task_type is not None:
                task_options["task_type"] = args.task_type
            if args.task_scope is not None:
                task_options["task_scope"] = decode(args.task_scope)
            if args.task_steps is not None:
                task_options["task_budget"] = positive_steps(args.task_steps)
            if args.task_tokens is not None:
                task_options["task_tokens"] = token_limit(args.task_tokens)
            ready, graph_input = (
                (True, {"goal": args.goal, **task_options})
                if args.command == "start"
                else continue_graph(
                    snapshot,
                    args.message,
                    task_options,
                    additional_steps=args.extend_steps,
                    additional_tokens=args.extend_tokens,
                )
            )
            run_info = None
            if ready:
                print(encode({"kind": "task_started", "task_id": task_id}), file=sys.stderr, flush=True)
                enabled = (
                    args.trace
                    or args.synthetic_trace
                    or values.get("LANGSMITH_TRACING", "").lower() == "true"
                )
                with observe(values, task_id, enabled=enabled, synthetic=args.synthetic_trace) as run_info:
                    for namespace, event in graph.stream(
                        graph_input,
                        config,
                        stream_mode="custom",
                        subgraphs=True,
                        durability="sync",
                        version="v1",
                    ):
                        if args.events:
                            print(encode(dict(event, namespace=list(namespace))), file=sys.stderr, flush=True)
                snapshot = graph.get_state(config)
            result = {
                "task_id": task_id,
                "model": model.name,
                "status": snapshot.values.get("status"),
                "result": snapshot.values.get("result"),
                "stop_reason": snapshot.values.get("stop_reason"),
                "budget": TaskBudget(store).inspect(snapshot.values),
            }
            result["work_id"] = snapshot.values.get("work_id")
            if snapshot.values.get("completion_type") == "ground_delivery":
                result["delivery"] = delivery_state(store, snapshot.values)
            if snapshot.values.get("handoff_details"):
                result["handoff_details"] = snapshot.values["handoff_details"]
            if snapshot.values.get("completion_result") is not None:
                result["completion"] = snapshot.values["completion_result"]
            if snapshot.values.get("pause_detail"):
                result["pause_detail"] = snapshot.values["pause_detail"]
            if snapshot.values.get("task_token_limit"):
                result["token_budget"] = TokenBudget(store).inspect(snapshot.values)
            if run_info:
                result["trace_url"] = asyncio.run(trace_url(*run_info))
            print(encode(result))
            return (
                1
                if result["status"] in {"failed", "limit_reached"} or result["stop_reason"] == TOKEN_BUDGET
                else 0
            )
    except (ValueError, OSError, sqlite3.Error, LangSmithError, APIError) as error:
        print(f"MediPlan: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("MediPlan: interrupted; use the task ID from task_started to resume", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
