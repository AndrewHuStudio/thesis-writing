"""Run the controlled real-model Topology 03-B experiment with LangSmith evidence."""

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import trace

from core.model import ApiyiModel
from core.observability import observe, settings, trace_url
from core.store import Store
from experiments.phase09_topology import archive, copy_database, digest, read
from experiments.topology03a import controlled_tool
from experiments.topology03b_cases import CASE_DEFINITIONS, case_input
from experiments.topology03b_review import review
import mediplan as app
from tools.design_brief import BRIEF_KEY
from tools.spatial_topology import TOPOLOGY_KEY
from tools.topology_gcn import FROZEN_RUN, MODELS, TOOL_NAME, prediction_receipt


ARMS = ("agent-only", *MODELS)
STEPS = 60
REPEATS = 2
SCHEDULE_SEED = 20261208
SCOPE = {"operation": "design", "brief_revision": 1, "require_geometry_ready": True}
GOAL = (
    "合成单层门诊设计任务。请委派 Topology，根据正式任务书第1版交付初次空间拓扑并达到实例级几何交接条件。"
    "在首次概念拓扑发布前读取一次本次的盲化通行候选工具；允许候选为空，先独立核对任务书再决定采纳。"
    "保持正式房间、组团和实例数量，逐项落实已确认的空间要求，明确不同入口及患者、医护、洁供、污物等适用路线。"
    "对于同类多间房，请覆盖各实例。先发布概念并读回实例 ID，再完善实例级关系与流线。"
    "正式任务书保持原版；可使用词典和有效成果读取。无需外部检索、用户追加确认、几何生成或合规审查。"
)


def source_fingerprints():
    directory = Path(__file__).resolve().parent
    return {path.name: digest(path) for path in (
        Path(__file__), directory / "topology03b_cases.py", directory / "topology03b_review.py",
        directory / "topology03a.py", *sorted((directory.parent / "prompts").glob("*.md")))}


def prepare(folder):
    folder.mkdir(parents=True)
    values = settings()
    model = ApiyiModel.from_env(values)
    if not values.get("LANGSMITH_API_KEY"):
        raise ValueError("Topology 03-B requires the MediPlan-V2 LangSmith credential")
    for case_id, definition in CASE_DEFINITIONS.items():
        case = folder / case_id
        case.mkdir()
        brief, semantics, rubric = case_input(definition)
        database = case / "baseline.sqlite3"
        store = Store(database)
        store.seed({BRIEF_KEY: brief})
        archive(case / "brief.json", brief)
        archive(case / "rubric.json", rubric)
        args = {"brief_revision": 1, "room_semantics": semantics,
                "budget": sum(row["count"]["value"] for row in brief["rooms"])}
        receipts = {}
        for method in MODELS:
            start = perf_counter()
            receipt = prediction_receipt(args | {"model": method}, store, frozen_run=FROZEN_RUN)
            receipts[method] = receipt | {"prediction_seconds": round(perf_counter() - start, 3)}
        fingerprint, = {row["input_sha256"] for row in receipts.values()}
        if not all(len(row["raw_candidates"]) == row["budget"] == args["budget"] and
                   row["artifact"] == {"key": BRIEF_KEY, "revision": 1} and row["topology_base_revision"] == 0
                   for row in receipts.values()):
            raise ValueError("Frozen packets do not match the prescribed source or candidate budget")
        receipts["agent-only"] = {"model": "agent-only", "input_sha256": fingerprint, "budget": args["budget"],
                                 "raw_candidates": [], "candidates": [], "blocked_candidates": [],
                                 "prediction_seconds": 0}
        archive(case / "predictions.json", receipts)
        archive(case / "input.json", args | {"input_sha256": fingerprint})
        print(case_id, {arm: len(row["candidates"]) for arm, row in receipts.items()}, flush=True)
    schedule = []
    rng = random.Random(SCHEDULE_SEED)
    for replicate in range(1, REPEATS + 1):
        block = [(case, method, replicate) for case in CASE_DEFINITIONS for method in ARMS]
        rng.shuffle(block)
        schedule.extend(block)
    archive(folder / "protocol.json", {
        "experiment": folder.name, "arms": ARMS, "schedule": schedule, "schedule_seed": SCHEDULE_SEED,
        "goal": GOAL, "scope": SCOPE, "steps": STEPS, "role_steps": app.ROLE_STEP_BUDGETS,
        "language_model": model.name, "provider": "apiyi", "request_timeout_seconds": model.timeout,
        "max_completion_tokens": 9000, "language_seed": None, "langsmith_project": "MediPlan-V2",
        "cloud_payloads": "hidden", "freeze_sha256": digest(FROZEN_RUN / "freeze.json"),
        "source_sha256": source_fingerprints(),
        "case_sha256": {key: {path.name: digest(path) for path in (folder / key).iterdir()}
                        for key in CASE_DEFINITIONS},
    })


def stream_run(graph, protocol, config, event_file):
    events = []
    with event_file.open("x", encoding="utf-8") as stream:
        invocation = {"goal": protocol["goal"], "task_type": "topology", "task_scope": protocol["scope"],
                      "task_budget": protocol["steps"]}
        for namespace, event in graph.stream(invocation, config, stream_mode="custom", subgraphs=True,
                                             durability="sync", version="v1"):
            record = event | {"namespace": list(namespace)}
            events.append(record)
            stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            stream.flush()
    return graph.get_state(config).values, events


def execution_metrics(events):
    usage = Counter()
    calls = Counter()
    failures = Counter()
    successful_models = usage_models = 0
    predicts, publishes = [], []
    for index, row in enumerate(events):
        kind = row["kind"]
        if kind == "model_finished":
            successful_models += 1
            usage_models += bool(row["usage"])
            usage.update(row["usage"])
        if kind == "model_failed":
            failures[row["message"]] += 1
        if kind == "tool_started":
            calls[row["tool"]] += 1
        if kind == "tool_result":
            receipt = row["receipt"]
            tool = receipt["tool"]
            if not receipt["ok"]:
                failures[f'{tool}:{receipt["error"]["code"]}'] += 1
            elif tool == TOOL_NAME:
                predicts.append(index)
            elif tool == "publish_spatial_topology":
                publishes.append(index)
    return {"tool_calls": sum(calls.values()), "tools": dict(calls), "exceptions": dict(failures),
            "model_calls": successful_models, "model_calls_with_usage": usage_models, "tokens": dict(usage),
            "delegations": sum(row["kind"] == "delegated" for row in events),
            "prediction_before_initial_publication": len(predicts) == 1 and bool(publishes) and predicts[0] < publishes[0],
            "prediction_reads": len(predicts), "publications": len(publishes)}


def run_arm(folder, case_id, method, repeat):
    protocol = read(folder / "protocol.json")
    case = folder / case_id
    if source_fingerprints() != protocol["source_sha256"] or any(
        digest(case / name) != value for name, value in protocol["case_sha256"][case_id].items()
    ):
        raise ValueError("The frozen trial protocol or case files changed")
    values = settings()
    model = ApiyiModel.from_env(values)
    if model.name != protocol["language_model"] or model.timeout != protocol["request_timeout_seconds"]:
        raise ValueError("Model configuration changed")
    packet = read(case / "predictions.json")[method]
    brief = read(case / "brief.json")
    rubric = read(case / "rubric.json")
    target = case / method / f"run-{repeat:02d}"
    target.mkdir(parents=True)
    database = target / "project.sqlite3"
    copy_database(case / "baseline.sqlite3", database)
    store = Store(database)
    task_id = str(uuid4())
    config = app.graph_config(task_id)
    metadata = {"experiment_id": protocol["experiment"], "case_id": case_id, "prediction_method": method,
                "model_provider": protocol["provider"], "language_model": model.name, "run_number": repeat,
                "step_budget": protocol["steps"], "prediction_input_sha256": packet["input_sha256"]}
    config["metadata"].update(metadata)
    with observe(values, task_id, enabled=True, metadata=metadata) as (client, project_id, run_id):
        archive(target / "trace.json", metadata | {"id": str(run_id), "project_id": project_id, "task_id": task_id})
        start = perf_counter()
        event_file = target / "events.jsonl"
        with (SqliteSaver.from_conn_string(str(database)) as saver,
              patch.object(app, "predict_access_tool", lambda target_store: controlled_tool(target_store, packet))):
            graph = app.mediplan(model, store, checkpointer=saver)
            state, events = stream_run(graph, protocol, config, event_file)
        elapsed = round(perf_counter() - start, 3)
        revision, topology, stale = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
        metrics = execution_metrics(events)
        with trace("topology03b_independent_review", metadata=metadata | {"artifact_revision": revision}) as span:
            evaluation = review(brief, rubric, topology if not stale else None)
            summary = {key: [value["passed"], value["total"]] for key, value in evaluation.items()
                       if isinstance(value, dict) and "passed" in value}
            span.add_metadata({"checks": summary, "geometry_status": evaluation["geometry"]["status"],
                               "professional_geometry_ready": evaluation["professional_geometry_ready"],
                               "task_status": state["status"], "elapsed_seconds": elapsed,
                               "tool_calls": metrics["tool_calls"], "tokens": metrics["tokens"],
                               "exceptions": metrics["exceptions"]})
        archive(target / "evaluation.json", evaluation)
        archive(target / "result.json", metadata | metrics | {
            "task_id": task_id, "state": state["status"], "stop_reason": state.get("stop_reason"),
            "completion": state.get("completion_result"), "summary": state["result"], "version": revision,
            "stale": stale, "final_topology": topology, "elapsed_seconds": elapsed,
            "prediction_seconds": packet["prediction_seconds"], "events_sha256": digest(event_file)})
    url = asyncio.run(trace_url(client, project_id, run_id))
    archive(target / "trace-url.json", {"url": url, "id": str(run_id)})
    print(case_id, method, repeat, state["status"], revision, evaluation["geometry"]["status"], elapsed, flush=True)


def run_batch(folder, workers):
    protocol = read(folder / "protocol.json")

    def run(entry):
        case_id, method, repeat = entry
        command = [sys.executable, "-X", "utf8", str(Path(__file__)), "run", str(folder),
                   case_id, method, str(repeat)]
        with (folder / f"{case_id}-{method}-{repeat:02d}.log").open("x", encoding="utf-8") as output:
            return subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, check=False).returncode

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(run, protocol["schedule"]))
    archive(folder / "batch-exit-codes.json", [row + [code] for row, code in zip(protocol["schedule"], results, strict=True)])
    if any(results):
        raise SystemExit("One or more runs have nonzero exit codes; inspect the per-run logs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "batch", "run"))
    parser.add_argument("output", type=Path)
    parser.add_argument("case", nargs="?", choices=CASE_DEFINITIONS)
    parser.add_argument("arm", nargs="?", choices=ARMS)
    parser.add_argument("repeat", nargs="?", type=int, choices=range(1, REPEATS + 1))
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 9))
    args = parser.parse_args()
    folder = args.output.resolve()
    if args.action == "prepare":
        prepare(folder)
    elif args.action == "batch":
        run_batch(folder, args.workers)
    elif args.case and args.arm and args.repeat:
        run_arm(folder, args.case, args.arm, args.repeat)
    else:
        parser.error("run requires a case, an arm and a repeat number")


if __name__ == "__main__":
    main()
