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

from agents.analyst import ANALYST
from agents.area_completion import AREA_DELIVERY, AREA_REVIEW
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.requirements_completion import REQUIREMENTS, TASK_TYPE as REQUIREMENTS_TASK
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from agents.topology_completion import TOPOLOGY_COMPLETION, TASK_TYPE as TOPOLOGY_TASK
from core.budget import TASK_BUDGET, TaskBudget, positive_steps
from core.budget import TASK_BUDGET, TaskBudget, positive_steps
from core.budget import TASK_BUDGET, TaskBudget, positive_steps
from core.budget import TASK_BUDGET, TaskBudget, positive_steps
from core.model import ApiyiModel, decode, encode
from core.observability import observe, settings, trace_url
from core.runtime import Runtime
from core.store import Store
from core.workspace import STATE, prepare_workspace
from knowledge.service import KnowledgeService
from tools.area import AREA_MEMO, area_tool
from tools.area_report import AREA_REPORT, AREA_REPORT_KEY, PUBLISH_AREA_REVIEW
from tools.brief_areas import read_brief_areas_tool
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT, DRAFT_KEY, PUBLISH_BRIEF, UPDATE_BRIEF_DRAFT
from tools.professional_knowledge import knowledge_tools
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.read_brief_draft import read_brief_draft_tool
from tools.requirements_analysis import REPORT_ANALYSIS
from tools.spatial_topology import SPATIAL_TOPOLOGY, TOPOLOGY_KEY
from tools.topology_semantics import READ_TAXONOMY
from tools.web_search import SEARCH_EXTERNAL_CASES


ROLE_STEP_BUDGETS = {'lead': 40, 'analyst': 60, 'topology': 80, 'layout': 100, 'reviewer': 40}
DEFAULT_RECURSION_LIMIT = 1000


ROLE_STEP_BUDGETS = {'lead': 40, 'analyst': 60, 'topology': 80, 'layout': 100, 'reviewer': 40}
DEFAULT_RECURSION_LIMIT = 1000


ROLE_STEP_BUDGETS = {'lead': 40, 'analyst': 60, 'topology': 80, 'layout': 100, 'reviewer': 40}
DEFAULT_RECURSION_LIMIT = 1000


ROLE_STEP_BUDGETS = {'lead': 40, 'analyst': 60, 'topology': 80, 'layout': 100, 'reviewer': 40}
DEFAULT_RECURSION_LIMIT = 1000


PROMPTS = Path(__file__).resolve().parent / "prompts"
COMPLETION_STANDARDS = {"area_review": AREA_REVIEW, "area_delivery": AREA_DELIVERY,
                        REQUIREMENTS_TASK: REQUIREMENTS, TOPOLOGY_TASK: TOPOLOGY_COMPLETION}


def load_prompt(name):
    return "\n\n".join((PROMPTS / f"{key}.md").read_text(encoding="utf-8-sig").strip()
                       for key in ("runtime", name))


def mediplan(model, store, *, checkpointer=None, **limits):
    if "max_steps" not in limits:
        limits.setdefault("agent_step_budgets", ROLE_STEP_BUDGETS)
    if "max_steps" not in limits:
        limits.setdefault("agent_step_budgets", ROLE_STEP_BUDGETS)
    if "max_steps" not in limits:
        limits.setdefault("agent_step_budgets", ROLE_STEP_BUDGETS)
    if "max_steps" not in limits:
        limits.setdefault("agent_step_budgets", ROLE_STEP_BUDGETS)
    runtime = Runtime(model, store, (LEAD, ANALYST, TOPOLOGY, LAYOUT, REVIEWER),
                      (area_tool(store), PUBLISH_AREA_REVIEW, REPORT_ANALYSIS, CREATE_BRIEF_DRAFT,
                       read_brief_draft_tool(store), read_brief_areas_tool(store), UPDATE_BRIEF_DRAFT, PUBLISH_BRIEF,
                       *knowledge_tools(KnowledgeService()), SEARCH_EXTERNAL_CASES, READ_TAXONOMY, PUBLISH_TOPOLOGY),
                      load_prompt=load_prompt,
                      artifacts={"area_memo": AREA_MEMO, AREA_REPORT_KEY: AREA_REPORT, BRIEF_KEY: DESIGN_BRIEF,
                                 DRAFT_KEY: DRAFT, TOPOLOGY_KEY: SPATIAL_TOPOLOGY},
                      completion_standards=COMPLETION_STANDARDS, **limits)
    return runtime.graph(LEAD.name, checkpointer=checkpointer)


def graph_config(task_id):
    return {"configurable": {"thread_id": task_id}, "recursion_limit": DEFAULT_RECURSION_LIMIT,
            "metadata": {"thread_id": task_id, "task_id": task_id, "application": "mediplan-v2"}}


def continue_graph(snapshot, message, task_options=None, *, additional_steps=None):
    status = snapshot.values.get("status")
    task_options = task_options or {}
    if not snapshot.values:
        raise ValueError("No saved task matched this ID in the selected project database")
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
        if "task_budget" in task_options:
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
    parser.add_argument("--db", type=Path, default=STATE / "project.sqlite3",
                        help="Project SQLite file (default: workspace/state/project.sqlite3)")
    parser.add_argument("--env-file", type=Path, help="Use this file instead of the default local settings")
    parser.add_argument("--events", action="store_true", help="Emit JSONL graph events to stderr")
    parser.add_argument("--trace", action="store_true", help="Send private-payload traces to MediPlan-V2 and verify the link")
    parser.add_argument("--synthetic-trace", action="store_true",
                        help="Include input/output content; use only with synthetic test data")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed").add_argument("context", type=Path)
    start = commands.add_parser("start")
    start.add_argument("goal")
    resume = commands.add_parser("resume")
    resume.add_argument("task_id", type=UUID)
    resume.add_argument("--message")
    resume.add_argument("--extend-steps", type=int, help="Authorize additional model steps for an exhausted task")
    for task in (start, resume):
        task.add_argument("--task-type", choices=["conversation", "read_state", *COMPLETION_STANDARDS])
        task.add_argument("--task-scope", help="JSON scope for the selected task type")
        task.add_argument("--task-steps", type=int, help="Cumulative model step budget for a new task")
    commands.add_parser("inspect").add_argument("task_id", type=UUID)
    args = parser.parse_args(argv)
    try:
        prepare_workspace()
        store = Store(args.db)
        if args.command == "seed":
            context = decode(args.context.read_text(encoding="utf-8-sig"))
            store.seed(context)
            print(encode({"keys": list(context)}))
            return 0
        values = settings(args.env_file)
        model = None if args.command == "inspect" else ApiyiModel.from_env(values)
        task_id = str(getattr(args, "task_id", None) or uuid4())
        config = graph_config(task_id)
        with SqliteSaver.from_conn_string(str(args.db)) as saver:
            graph = mediplan(model, store, checkpointer=saver)
            snapshot = graph.get_state(config)
            if args.command == "inspect":
                if not snapshot.values:
                    raise ValueError("Task not found in this project")
                print(encode(dict(snapshot.values) | {"pending_nodes": list(snapshot.next),
                                                      "budget": TaskBudget(store).inspect(snapshot.values)}))
                return 0
            task_options = {}
            if args.task_type is not None:
                task_options["task_type"] = args.task_type
            if args.task_scope is not None:
                task_options["task_scope"] = decode(args.task_scope)
            if args.task_steps is not None:
                task_options["task_budget"] = positive_steps(args.task_steps)
            ready, graph_input = ((True, {"goal": args.goal, **task_options}) if args.command == "start"
                                  else continue_graph(snapshot, args.message, task_options,
                                                      additional_steps=args.extend_steps))
            run_info = None
            if ready:
                print(encode({"kind": "task_started", "task_id": task_id}), file=sys.stderr, flush=True)
                enabled = args.trace or args.synthetic_trace or values.get("LANGSMITH_TRACING", "").lower() == "true"
                with observe(values, task_id, enabled=enabled, synthetic=args.synthetic_trace) as run_info:
                    for namespace, event in graph.stream(graph_input, config, stream_mode="custom",
                                                         subgraphs=True, durability="sync", version="v1"):
                        if args.events:
                            print(encode(dict(event, namespace=list(namespace))), file=sys.stderr, flush=True)
                snapshot = graph.get_state(config)
            result = {"task_id": task_id, "model": model.name, "status": snapshot.values.get("status"),
                      "result": snapshot.values.get("result"), "stop_reason": snapshot.values.get("stop_reason"),
                      "budget": TaskBudget(store).inspect(snapshot.values)}
            if snapshot.values.get("completion_result") is not None:
                result["completion"] = snapshot.values["completion_result"]
            if run_info:
                result["trace_url"] = asyncio.run(trace_url(*run_info))
            print(encode(result))
            return 1 if result["status"] in {"failed", "limit_reached"} else 0
    except (ValueError, OSError, sqlite3.Error, LangSmithError, APIError) as error:
        print(f"MediPlan: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("MediPlan: interrupted; use the task ID from task_started to resume", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
