"""Run only independently constructed synthetic commissions through V2's actual model."""

import argparse
import asyncio
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith.utils import LangSmithError

from core.budget import TaskBudget
from core.model import ApiyiModel, encode
from core.observability import observe, settings, trace_url
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from experiments.layout10 import test_agent
from experiments.layout10.live import commission, sources, write
from experiments.layout10.live_validation import validate
from experiments.layout10.sites import synthetic
from mediplan import graph_config
from tools.layout11.agents_runtime import MILESTONES, bundle

OUT = ACCEPTANCE / "layout11" / "live"


def draw(seed, form, scale):
    """A fixed client program, no geometry or proposal supplied by the designer."""
    rng = Random(seed)
    width, height, margin = test_agent.dimensions(rng, scale)
    site = synthetic(form, width + margin * 2, height + margin * 2, margin, rng)
    brief = test_agent.commission(scale, "C")
    brief["request"] += (
        "请根据场地提出并实测两种组织思路，重点比较候诊组织、不同科室区位和患者步行。"
        "挑一案交付，若仅一案可行，请说明另一方案受阻的原因。"
    )
    return dict(
        id=f"V{scale}-{form}",
        source="synthetic",
        scale=scale,
        level="C",
        seed=seed,
        form=form,
        setback_m=margin,
        project=test_agent.project(*site),
        **brief,
    )


def snapshot(folder):
    paths = {ROOT / source for source in sources()}
    for glob in (
        "prompts/layout11*.md",
        "tools/layout11/*.py",
        "tools/layout_geometry/*.py",
        "tools/layout07/*.py",
        "tools/layout09/*.py",
        "tools/layout_design.py",
        "experiments/layout11/live*.py",
    ):
        paths.update(ROOT.glob(glob))
    hashes = {}
    with ZipFile(folder / "sources.zip", "x", ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            data = path.read_bytes()
            name = path.relative_to(ROOT).as_posix()
            hashes[name] = sha256(data).hexdigest()
            archive.writestr(name, data)
    return hashes


def run(folder, seed, form, scale, trace, steps):
    """No external case input. Preserve attempts and independent remeasurement separately."""
    case = draw(seed, form, scale)
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / "input.json", case)
    task_id = str(uuid4())
    params = settings()
    model = ApiyiModel.from_agent_config(params)
    store = Store(folder / "project.sqlite3")
    store.seed({"project": commission(case) | {"requested_intents": 2}})
    runtime = bundle(model, store)
    task = {"goal": case["request"], "task_type": "commission", "task_scope": {}, "task_budget": steps}
    write(folder / "task.json", task)
    write(
        folder / "run.json",
        {
            "task_id": task_id,
            "model": model.name,
            "provider": model.provider,
            "model_seed": None,
            "trace": trace,
            "started": datetime.now(UTC).isoformat(),
            "sources": snapshot(folder),
            "role_steps": runtime.agent_step_budgets,
        },
    )
    config = graph_config(task_id)
    calls, errors, tokens = Counter(), 0, 0
    start = perf_counter()
    with (
        SqliteSaver.from_conn_string(str(store.path)) as saver,
        (folder / "events.jsonl").open("x", encoding="utf8") as log,
    ):
        graph = runtime.graph("lead", checkpointer=saver)
        with observe(params, task_id, enabled=trace, metadata={"phase": "layout11"}) as info:
            for namespace, event in graph.stream(
                task, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"
            ):
                log.write(
                    encode(dict(event, namespace=namespace, t_s=round(perf_counter() - start, 3))) + "\n"
                )
                log.flush()
                if event["kind"] == "model_finished":
                    calls[event["agent"]] += 1
                    tokens += (event.get("usage") or {}).get("total_tokens", 0)
                elif event["kind"] == "model_failed":
                    errors += 1
                elif event["kind"] == "tool_result":
                    receipt = event["receipt"]
                    print(
                        event["agent"],
                        receipt["tool"],
                        receipt.get("error", {}).get("code", "ok"),
                        flush=True,
                    )
        state = graph.get_state(config).values
        result = {k: state.get(k) for k in ("status", "stop_reason", "result", "completion_result")}
        result.update(
            task_id=task_id,
            calls=calls,
            model_errors=errors,
            tokens=tokens,
            budget=TaskBudget(store).inspect(state),
            elapsed_s=round(perf_counter() - start, 2),
        )
        write(folder / "result.json", result)
        write(folder / "decisions.json", state.get("evidence", []))
        artifacts = store.describe(list(MILESTONES))
        write(folder / "artifacts.json", artifacts)
        if result["status"] == "completed":
            audit, plan = validate(case, artifacts)
            write(folder / "audit.json", audit)
            write(folder / "issued.json", plan)
            result["client_passed"] = audit["ok"]
        if info:
            try:
                result["trace_url"] = asyncio.run(trace_url(*info))
            except (LangSmithError, OSError, ValueError) as exc:
                result["trace_error"] = type(exc).__name__
        write(folder / "result.json", result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    parser.add_argument("--seed", default="layout11-live-20261218")
    parser.add_argument("--form", default="notch", choices=["notch", "L", "skew", "courts", "urban"])
    parser.add_argument("--scale", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--steps", type=int, choices=range(1, 61), default=42)
    parser.add_argument("--offline-trace", action="store_true")
    args = parser.parse_args()
    folder = OUT / args.batch
    if not args.batch or Path(args.batch).name != args.batch or folder.resolve().parent != OUT.resolve():
        parser.error("Select a new batch name directly inside the Layout11 live archive.")
    try:
        result = run(folder, args.seed, args.form, args.scale, not args.offline_trace, args.steps)
    except Exception as error:
        if folder.is_dir() and (folder / "run.json").exists() and not isinstance(error, FileExistsError):
            write(folder / "error.json", {"type": type(error).__name__})
        raise
    print(result["status"], result["calls"], result.get("client_passed"))
    if not result.get("client_passed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
