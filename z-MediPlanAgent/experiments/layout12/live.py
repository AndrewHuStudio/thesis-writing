"""Synthetic open brief only. No patient or client data are accepted by this launcher."""

import argparse
import asyncio
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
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
from experiments.layout10.live import sources, write
from mediplan import graph_config
from tools.layout12.agents_runtime import MILESTONES, bundle
from tools.layout12.review import audit
from tools.layout_geometry.audit import fingerprint

OUT = ACCEPTANCE / "layout12/live"


def commission(scenario):
    frozen = scenario == "frozen"
    edge = [[0, 0], [96, 0], [96, 90], [0, 90]]
    feasible = [[5, 5], [91, 5], [91, 85], [5, 85]]
    if frozen:
        edge = [[0, 0], [117, 0], [117, 83], [93, 104], [0, 104]]
        feasible = [[6, 6], [111, 6], [111, 80], [90, 98], [6, 98]]
    site = {
        "units": "m",
        "boundary": {"polygon": {"exterior": edge, "holes": []}},
        "buildable_areas": [{"polygon": {"exterior": feasible, "holes": []}}],
        "entrance_anchors": [{"id": "main_gate", "point": [48, 0], "role": "patient", "primary": True}],
        "optional_anchors": [
            {"id": "team_gate", "point": [edge[1][0], 74], "roles": ["staff"]},
            {"id": "goods_gate", "point": [24, edge[-1][1]], "roles": ["logistics"]},
            {"id": "waste_gate", "point": [75, edge[-1][1]], "roles": ["waste"]},
        ],
    }
    services = ["内科", "儿科", "眼科"] if frozen else ["内科", "眼科"]
    brief = (
        "社区综合门诊的首层，楼上还有两层。" + ("本次临床科室仅设" if frozen else "") + "、".join(services)
    )
    brief += "都要有，设检验、挂号收费和门诊药房。请据此确定诊室数量和辅助用房，实体房30到60间，不计厅廊。"
    brief += "南侧到达，其他接近点可按需使用。请比较两种空间组织，尤其关注患者全程、员工穿候诊和洁污重叠。"
    if frozen:
        brief += "若首选仍有员工穿候诊，请审查者提出改进要求并至少复验一次新选案。若仍不能消除，可说明取舍和局限后附条件交付。"
    return {
        "source": "synthetic",
        "scenario": scenario,
        "request": brief,
        "services": services,
        "band": [30, 60],
        "floors": 3,
        "lab": True,
        "pharmacy": True,
        "project": {"layout_site": site, "fixed_objects": []},
        "requested_intents": 2,
        "require_retest": frozen,
        "fixed_departments": frozen,
    }


def snapshot(folder):
    paths = {ROOT / source for source in sources()}
    for pattern in (
        "prompts/layout12*.md",
        "tools/layout12/*.py",
        "tools/layout11/structure.py",
        "tools/layout_geometry/*.py",
        "tools/layout07/*.py",
        "tools/layout09/*.py",
        "tools/layout_design.py",
        "tools/topology*.py",
        "experiments/layout12/live*.py",
        "docs/layout12/priors.json",
    ):
        paths.update(ROOT.glob(pattern))
    hashes = {}
    with ZipFile(folder / "sources.zip", "x", ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            name = path.relative_to(ROOT).as_posix()
            data = path.read_bytes()
            hashes[name] = sha256(data).hexdigest()
            archive.writestr(name, data)
    return hashes


def validate(client, artifacts):
    if any(not rev or stale for rev, _, stale in artifacts.values()):
        raise ValueError("Missing or stale publication")
    outputs = {key: value for key, (_, value, _) in artifacts.items()}
    brief = outputs["program"]["case"]
    chosen = outputs["selection"]
    plan = outputs["study"]["plans"][chosen["candidate"] - 1]
    report = audit(brief, plan)
    issues = list(report["issues"])
    if plan["project"] != brief["project"] or chosen["digest"] != fingerprint(plan):
        issues.append("source_changed")
    for field in ("floors", "lab", "pharmacy", "request", "services"):
        if client[field] != brief[field]:
            issues.append("client_field:" + field)
    if not set(client["services"]) <= brief["departments"].keys():
        issues.append("missing_department")
    if client.get("fixed_departments") and set(client["services"]) != set(brief["departments"]):
        issues.append("added_department")
    lower, upper = client["band"]
    if not lower <= report["metrics"]["rooms"] <= upper:
        issues.append("band")
    if outputs["review"]["verdict"] != "accept" or outputs["review"]["issues"]:
        issues.append("unaccepted")
    if outputs["review"]["metrics"] != report["metrics"] or plan["metrics"] != report["metrics"]:
        issues.append("independent_measurements_disagree")
    if len(outputs["study"]["method"]["trials"]) < client["requested_intents"]:
        issues.append("comparison")
    return report | {"ok": not issues, "issues": issues}, plan


def run(folder, scenario, steps):
    client = commission(scenario)
    write(folder / "input.json", client)
    task_id = str(uuid4())
    params = settings()
    trace = params.get("LANGSMITH_TRACING", "").lower() in ("true", "1") and bool(
        params.get("LANGSMITH_API_KEY")
    )
    model = ApiyiModel.from_agent_config(params)
    store = Store(folder / "project.sqlite3")
    store.seed({"project": client})
    runtime = bundle(model, store)
    task = {"goal": client["request"], "task_type": "commission", "task_scope": {}, "task_budget": steps}
    write(folder / "task.json", task)
    hashes = snapshot(folder)
    write(
        folder / "run.json",
        {
            "task_id": task_id,
            "model": model.name,
            "provider": model.provider,
            "model_seed": None,
            "trace": trace,
            "started": datetime.now(UTC).isoformat(),
            "sources": hashes,
            "role_steps": runtime.agent_step_budgets,
        },
    )
    config = graph_config(task_id)
    calls, errors, tokens = Counter(), 0, 0
    start = perf_counter()
    with (
        SqliteSaver.from_conn_string(str(store.path)) as saver,
        (folder / "events.jsonl").open("x", encoding="utf8") as events,
    ):
        graph = runtime.graph("lead", checkpointer=saver)
        with observe(params, task_id, enabled=trace, metadata={"phase": "layout12"}) as info:
            for namespace, event in graph.stream(
                task, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"
            ):
                events.write(
                    encode(dict(event, namespace=namespace, t_s=round(perf_counter() - start, 3))) + "\n"
                )
                events.flush()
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
            changed_files=[k for k, v in hashes.items() if sha256((ROOT / k).read_bytes()).hexdigest() != v],
        )
        write(folder / "result.json", result)
        write(folder / "decisions.json", state.get("evidence", []))
        artifacts = store.describe(list(MILESTONES))
        write(folder / "artifacts.json", artifacts)
        for key, (rev, _, _) in artifacts.items():
            if rev > 1:
                write(
                    folder / (key + "-history.json"), [store.read_revision(key, i) for i in range(1, rev + 1)]
                )
        if result["status"] == "completed":
            report, plan = validate(client, artifacts)
            write(folder / "audit.json", report)
            write(folder / "issued.json", plan)
            result["client_passed"] = report["ok"]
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
    parser.add_argument("--scenario", default="pilot", choices=["pilot", "frozen"])
    parser.add_argument("--steps", type=int, choices=range(1, 61), default=50)
    args = parser.parse_args()
    folder = OUT / args.batch
    if Path(args.batch).name != args.batch or folder.resolve().parent != OUT.resolve():
        parser.error("Use a new batch name directly inside the Layout12 live archive")
    folder.mkdir(parents=True, exist_ok=False)
    try:
        result = run(folder, args.scenario, args.steps)
    except Exception as exc:
        write(folder / "error.json", {"type": type(exc).__name__})
        raise
    print(result["status"], result["calls"], result.get("client_passed"))
    if not result.get("client_passed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
