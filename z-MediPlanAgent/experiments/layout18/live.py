"""V2 acceptance with a synthetic commission only. Preserve failure receipts separately."""

import sys
from collections import Counter
from datetime import datetime
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.model import ApiyiModel
from core.observability import settings
from core.store import Store
from experiments.layout14.batch import write
from experiments.layout17.live import Model, verify
from mediplan import graph_config
from tools.layout14.agents import MILESTONES
from tools.layout18.agents import bundle

from .batch import BASE, problems


def run(online, steps=36):
    label = "live" if online else "script"
    folder = BASE / "v2" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + label)
    folder.mkdir(parents=True)
    client = problems()["Base"] | {
        "requested_intents": 2,
        "request": "按给定的二科任务和场地，为每科安排六间诊室。比较至少两种构思，平衡患者全程、实际外窗、医护穿越和后场交接。交付一份概念选案，保留需要进一步核实的问题。",
    }
    model = ApiyiModel.from_agent_config(settings()) if online else Model(["0", "1"])
    store = Store(folder / "local.sqlite3")
    store.seed({"project": client})
    app = bundle(model, store)
    task = {"task_type": "commission", "task_scope": {}, "task_budget": steps, "goal": client["request"]}
    config = graph_config(str(uuid4()))
    write(
        folder / "input.json",
        {
            "task": task,
            "client": client,
            "provider": getattr(model, "provider", None),
            "model": getattr(model, "name", label),
            "model_seed": None,
            "trace": False,
            "role_limits": app.agent_step_budgets,
        },
    )
    calls = Counter()
    events = []
    with SqliteSaver.from_conn_string(str(folder / "checkpoints.sqlite3")) as saver, tracing_context(
        enabled=False
    ):
        graph = app.graph("lead", checkpointer=saver)
        try:
            for _, e in graph.stream(
                task, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"
            ):
                if e["kind"] == "model_finished":
                    calls[e["agent"]] += 1
                if e["kind"] == "tool_result":
                    receipt = e["receipt"]
                    event = {
                        "agent": e["agent"],
                        "tool": receipt["tool"],
                        "ok": receipt["ok"],
                        "error": receipt.get("error", {}).get("code"),
                    }
                    events.append(event)
                    print(event, flush=True)
        except Exception as error:
            write(folder / "stop.json", {"error_type": type(error).__name__})
            raise
        finally:
            state = graph.get_state(config).values
            write(
                folder / "events.json",
                {
                    "model_calls": calls,
                    "tools": events,
                    "status": state.get("status"),
                    "stop_reason": state.get("stop_reason"),
                },
            )
            for key, (v, obj, stale) in store.describe(list(MILESTONES)).items():
                if not v:
                    continue
                for i in range(1, v + 1):
                    write(folder / f"{key}-{i}.json", store.read_revision(key, i)[0])
    result = verify(store, state)
    result.update(kind=label, model_calls=calls)
    write(folder / "receipt.json", result)
    print(label, calls, result["status"], result["accepted"])


if __name__ == "__main__":
    if sys.argv[1:] not in (["online"], ["script"], ["online", "extended"], ["online", "standard"]):
        raise SystemExit("Use script or online")
    run(sys.argv[1] == "online", {"standard": 100, "extended": 84}.get(sys.argv[-1], 36))
