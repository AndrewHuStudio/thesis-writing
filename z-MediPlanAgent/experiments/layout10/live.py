"""Run synthetic commissions on the original V2 LangGraph with the Layout10 research toolset."""

import argparse
import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith.utils import LangSmithError

from core.budget import TaskBudget
from core.model import ApiyiModel, decode, encode
from core.observability import observe, settings, trace_url
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from mediplan import continue_graph, graph_config
from tools import layout10
from tools.layout10.agents_runtime import MILESTONES, bundle

from .live_validation import next_request, validate
from .test_agent import BANDS, GROUPS, SERVICES, live

OUT = ACCEPTANCE / "layout10" / "live"
SEED = "live-20261218-v1"


def write(file, value):
    file.write_text(encode(value), encoding="utf-8")


def sources():
    files = [
        *ROOT.glob("prompts/layout10*.md"),
        *ROOT.glob("experiments/layout10/*.py"),
        *ROOT.glob("core/*.py"),
        ROOT / "mediplan.py",
        ROOT / "prompts/runtime.md",
        *(ROOT / f"agents/{role}.py" for role in ("analyst", "lead", "layout", "reviewer", "topology")),
    ]
    recorded = {f.relative_to(ROOT).as_posix(): sha256(f.read_bytes()).hexdigest() for f in files}
    recorded.update(
        {
            "tools/layout10/" + f.name: sha256(f.read_bytes()).hexdigest()
            for f in Path(layout10.__file__).parent.glob("*.py")
        }
    )
    return recorded


def commission(case):
    if case["source"] != "synthetic":
        raise ValueError("Only independent synthetic commissions are allowed here")
    keep = {k: case[k] for k in ("request", "project", "schedule", "required") if k in case}
    keep.update(band=BANDS[case["scale"]])
    if case["level"] == "B":
        keep.update(services=SERVICES[: GROUPS[case["scale"]]], kinds=["laboratory", "pharmacy_counter"])
    return keep


def execute(
    folder,
    case,
    *,
    pilot=False,
    trace=True,
    initial=None,
    edit_seed=None,
    resume=False,
    move=False,
    recover=False,
    role_limit=14,
    task_limit=40,
):
    folder.mkdir(exist_ok=False, parents=True)
    write(folder / "input.json", case)
    params = settings()
    model = ApiyiModel.from_agent_config(params)
    edit, order = None, None
    if initial:
        previous = decode((initial / ("run.json" if recover else "result.json")).read_text("utf8"))
        if (
            not recover
            and not resume
            and (previous["status"] != "completed" or not previous["client_passed"])
        ):
            raise ValueError("Do not edit an unaccepted delivery")
        if resume and previous["stop_reason"] != "task_budget":
            raise ValueError("Only an exhausted research budget can be extended here")
        source = initial / "project.sqlite3"
        if not source.is_file():
            raise FileNotFoundError(source)
        with (
            closing(sqlite3.connect(str(source))) as original,
            closing(sqlite3.connect(str(folder / "project.sqlite3"))) as copy,
        ):
            original.backup(copy)
        store = Store(folder / "project.sqlite3")
        task_id = previous["task_id"]
        if (resume or recover) and (initial / "change.json").exists():
            edit = decode((initial / "change.json").read_text("utf8"))
            reference = initial
            while (reference / "change.json").exists() and decode(
                (reference / "change.json").read_text("utf8")
            ) == edit:
                source_batch = decode((reference.parent / "inputs.json").read_text("utf8"))["parent_batch"]
                reference = OUT / source_batch / case["id"]
            baseline = decode((reference / "artifacts.json").read_text("utf8"))
            original_request, order = next_request(baseline, edit["seed"], move="first_id" in edit)
            if original_request != edit:
                raise ValueError("Edit no longer matches the client request")
            write(folder / "change.json", edit)
        elif not (resume or recover):
            edit, order = next_request(store.describe(list(MILESTONES)), edit_seed, move=move)
            write(folder / "change.json", edit)
    else:
        task_id = str(uuid4())
        store = Store(folder / "project.sqlite3")
        store.seed({"project": commission(case)})
    run = {
        "task_id": task_id,
        "model": model.name,
        "provider": model.provider,
        "started": datetime.now(UTC).isoformat(),
        "sources": sources(),
        "pilot": pilot,
        "trace": trace,
        "model_seed": None,
        "role_limit": role_limit,
    }
    write(folder / "run.json", run)
    runtime = bundle(model, store, pilot=pilot, order=order, role_limit=role_limit)
    config = graph_config(task_id)
    request = case["request"] + ("本次预实验只需功能策划与组织决策，止于几何设计前。" if pilot else "")
    task = {
        "goal": edit["request"] if edit else request,
        "task_type": "commission",
        "task_scope": {},
        "task_budget": 18 if pilot else task_limit,
    }
    start = perf_counter()
    tokens, models, retries = 0, 0, 0
    with (
        SqliteSaver.from_conn_string(str(store.path)) as saver,
        (folder / "events.jsonl").open("x", encoding="utf-8") as events,
    ):
        graph = runtime.graph("lead", checkpointer=saver)
        if recover:
            snapshot = graph.get_state(config)
            if not snapshot.next or snapshot.interrupts:
                raise ValueError("Expected an unfinished checkpoint without a budget pause")
            ready, task = continue_graph(snapshot, None)
            if not ready or task is not None:
                raise ValueError("Resume only pending graph work, without replacing the request")
            write(folder / "task.json", {"resume_pending": list(snapshot.next)})
        elif resume:
            extension = {
                "message": "继续未完委托，保留原始条件。专业工具执行后 project_work 已更新，"
                "可直接依据当前方案摘要决策。请把后续额度集中于尚缺的实质成果，避免重复读取。"
                "关注选案是否仍是当前版本，必要时交给相关专业处理。",
                "additional_steps": 26,
            }
            write(folder / "task.json", extension)
            ready, task = continue_graph(graph.get_state(config), **extension)
            if not ready:
                raise ValueError("Task checkpoint refused extension")
        else:
            write(folder / "task.json", task)
        with observe(params, task_id, enabled=trace, metadata={"phase": "layout10"}) as run_info:
            for namespace, event in graph.stream(
                task, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"
            ):
                events.write(
                    encode(dict(event, namespace=list(namespace), t_s=round(perf_counter() - start, 3)))
                    + "\n"
                )
                events.flush()
                if event["kind"] == "model_finished":
                    models += 1
                    tokens += event.get("usage", {}).get("total_tokens", 0)
                elif event["kind"] == "model_failed":
                    retries += 1
                elif event["kind"] == "tool_result":
                    receipt = event["receipt"]
                    print(
                        case["id"],
                        event["agent"],
                        receipt["tool"],
                        receipt.get("error", {}).get("code", "ok"),
                        flush=True,
                    )
        state = graph.get_state(config).values
        result = {k: state.get(k) for k in ("status", "result", "stop_reason", "completion_result")}
        result.update(
            task_id=task_id,
            budget=TaskBudget(store).inspect(state),
            model_calls=models,
            tokens=tokens,
            model_errors=retries,
            elapsed_s=round(perf_counter() - start, 3),
        )
        write(folder / "result.json", result)
        write(folder / "decisions.json", state["evidence"])
        snapshot = store.describe(list(MILESTONES))
        write(folder / "artifacts.json", snapshot)
        if not pilot and result["status"] == "completed":
            verdict, plan = validate(case, snapshot, task=edit, order=order)
            write(folder / "audit.json", verdict)
            write(folder / "issued.json", plan)
            result["client_passed"] = verdict["ok"]
            write(folder / "result.json", result)
        if run_info:
            try:
                result["trace_url"] = asyncio.run(trace_url(*run_info))
            except (LangSmithError, OSError, ValueError) as exc:
                result["trace_error"] = type(exc).__name__
            write(folder / "result.json", result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    parser.add_argument("cases", nargs="*")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pilot", action="store_true")
    parser.add_argument("--offline-trace", action="store_true")
    mode.add_argument("--amend", help="Continue previously accepted cases in this original live batch.")
    mode.add_argument("--resume", help="Extend unfinished budget-limited initial cases in this batch.")
    mode.add_argument(
        "--recover", help="Continue crashed graph nodes from durable checkpoints, without new goals."
    )
    parser.add_argument("--repeat-change", help="Use this earlier edit batch name for the exact client draw.")
    parser.add_argument(
        "--move", action="store_true", help="Client commissions a room exchange after a door edit."
    )
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    if (args.repeat_change or args.move) and not args.amend:
        parser.error("--repeat-change and --move require --amend")
    seed = "pilot-10" if args.pilot else SEED
    parent = args.amend or args.resume or args.recover
    cases = decode((OUT / parent / "inputs.json").read_text("utf8"))["cases"] if parent else live(seed)
    folder = OUT / args.batch
    folder.mkdir(exist_ok=False, parents=True)
    write(
        folder / "inputs.json",
        {
            "seed": seed,
            "cases": cases,
            "selected": args.cases,
            "parent_batch": parent,
            "resuming": bool(args.resume),
            "recovering": bool(args.recover),
            "repeat_change": args.repeat_change,
            "move": args.move,
        },
    )
    chosen = [c for c in cases if not args.cases or c["id"] in args.cases]
    if not chosen or set(args.cases) - {c["id"] for c in chosen}:
        raise ValueError("Select valid commissions from inputs.json")
    errors = []
    with ThreadPoolExecutor(args.jobs) as pool:
        pending = {
            pool.submit(
                execute,
                folder / c["id"],
                c,
                pilot=args.pilot,
                initial=OUT / parent / c["id"] if parent else None,
                resume=bool(args.resume),
                move=args.move,
                recover=bool(args.recover),
                edit_seed=f"{seed}/{args.repeat_change or args.batch}/{c['id']}",
                trace=not args.offline_trace,
            ): c["id"]
            for c in chosen
        }
        for job in as_completed(pending):
            key = pending[job]
            if job.exception() is not None:
                exc = job.exception()
                write(folder / key / "error.json", {"error_type": type(exc).__name__})
                errors.append(exc)
                print(key, type(exc).__name__, flush=True)
            else:
                res = job.result()
                print(key, res["status"], res["model_calls"], res["elapsed_s"], flush=True)
    if errors:
        raise errors[0]


if __name__ == "__main__":
    main()
