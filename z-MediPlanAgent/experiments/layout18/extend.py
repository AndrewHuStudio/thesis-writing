"""Resume this synthetic experiment on a checkpoint copy without design instructions."""

import sqlite3
from collections import Counter
from datetime import datetime

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.model import ApiyiModel
from core.observability import settings
from core.store import Store
from experiments.layout17.live import verify
from mediplan import continue_graph, graph_config
from tools.layout14.agents import MILESTONES
from tools.layout18.agents import bundle

from .batch import BASE, read, write


def main():
    folder = BASE / "v2"
    origin = sorted(folder.glob("*-live"))[-1]
    if read(origin / "events.json")["stop_reason"] != "task_budget":
        raise ValueError("Current trial is not paused for budget")
    target = folder / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-extension")
    target.mkdir()
    for name in ("local.sqlite3", "checkpoints.sqlite3"):
        with sqlite3.connect((origin / name).as_uri() + "?mode=ro", uri=True) as original:
            with sqlite3.connect(target / name) as dest:
                original.backup(dest)
                if name == "checkpoints.sqlite3":
                    ((thread,),) = dest.execute("select distinct thread_id from checkpoints").fetchall()
    store = Store(target / "local.sqlite3")
    app = bundle(ApiyiModel.from_agent_config(settings()), store)
    config = graph_config(thread)
    calls = Counter()
    events = []
    with SqliteSaver.from_conn_string(str(target / "checkpoints.sqlite3")) as saver, tracing_context(
        enabled=False
    ):
        graph = app.graph("lead", checkpointer=saver)
        snapshot = graph.get_state(config)
        ok, command = continue_graph(snapshot, None, additional_steps=48)
        assert ok
        write(target / "resume.json", {"parent": origin.name, "additional_steps": 48, "message": None})
        for _, e in graph.stream(
            command, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"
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
        state = graph.get_state(config).values
        write(
            target / "events.json",
            {
                "model_calls": calls,
                "tools": events,
                "status": state.get("status"),
                "stop_reason": state.get("stop_reason"),
            },
        )
        for key, (v, _, _) in store.describe(list(MILESTONES)).items():
            for i in range(1, v + 1):
                write(target / f"{key}-{i}.json", store.read_revision(key, i)[0])
    result = verify(store, state)
    result.update(kind="continued", model_calls=calls)
    write(target / "receipt.json", result)
    print(result["status"], result["accepted"])


if __name__ == "__main__":
    main()
