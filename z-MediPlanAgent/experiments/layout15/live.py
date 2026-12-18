"""Scripted offline V2 approval, revision and independent review; no model services."""

from datetime import datetime
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.store import Store
from experiments.layout12.commissions import questions
from experiments.layout14.batch import write
from experiments.layout14.live import RegressionModel, verify
from mediplan import graph_config
from tools.layout15.agents import bundle

from .survey import BASE


def main():
    folder = BASE / "v2" / datetime.now().strftime("%Y%m%d%H%M%S")
    folder.mkdir(parents=True)
    store = Store(folder / "offline.sqlite3")
    store.seed({"project": questions()["Mixed"]})
    model = RegressionModel(["fold", "linked"])
    config = graph_config(str(uuid4()))
    task = {
        "task_type": "commission",
        "task_scope": {},
        "task_budget": 42,
        "goal": "复核三科门诊功能、面积和后场。",
    }
    runtime = bundle(model, store)
    with SqliteSaver.from_conn_string(str(store.path)) as saver, tracing_context(enabled=False):
        graph = runtime.graph("lead", checkpointer=saver)
        graph.invoke(task, config)
        state = graph.get_state(config).values
    write(folder / "calls.json", model.calls)
    write(folder / "evidence.json", state["evidence"])
    receipt = verify(store, state)
    receipt.update(model="scripted", provider=None, task=task)
    if receipt["revisions"]["review"] > 1:
        receipt["first_review"] = store.read_revision("review", 1)[0]["issues"]
    write(folder / "receipt.json", receipt)
    print(receipt["revisions"], receipt["accepted"])
    if not receipt["accepted"]:
        raise ValueError("Incomplete approval")


if __name__ == "__main__":
    main()
