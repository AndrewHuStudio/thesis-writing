"""Scripted offline V2 approval, revision and independent review; no model services."""

from datetime import datetime
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.store import Store
from experiments.layout12.commissions import questions
from experiments.layout14.batch import write
from experiments.layout14.live import RegressionModel
from mediplan import graph_config
from tools.layout14.agents import MILESTONES
from tools.layout17.agents import bundle, reassess
from tools.layout_geometry.audit import fingerprint

from .survey import BASE


class Model(RegressionModel):
    def choose(self, names, state):
        name, args = super().choose(names, state)
        if name == "organize_care":
            args.update(
                weights={"proximity": 1.2, "concentration": 1.1, "edge": 1.0, "branch": 1.0, "garden": 1.3}
            )
        return name, args


def verify(store, state):
    entries = store.describe(list(MILESTONES))
    approved = entries["program"][1]
    study = entries["study"][1]
    chosen = entries["selection"][1]
    review = entries["review"][1]
    result = {
        "revisions": {k: r for k, (r, _, _) in entries.items()},
        "stale": [k for k, (_, _, stale) in entries.items() if stale],
        "status": state["status"],
        "completion": state.get("completion_result"),
        "comparison": study["comparison"] if study else [],
        "accepted": False,
    }
    if review and chosen:
        i = chosen["candidate"] - 1
        case, plan = study["method"]["cases"][i], study["plans"][i]
        org = study["method"]["resolved"][i]
        issues, metrics, _ = reassess(approved["case"], case, plan, org)
        if review["selected"] != fingerprint(plan) or chosen["digest"] != fingerprint(plan):
            raise ValueError("Selection and independently reread plan disagree")
        if fingerprint(review["metrics"]) != fingerprint(metrics):
            raise ValueError("Reread audit disagrees with reviewer")
        result.update(
            issues=issues,
            warnings=metrics["hospital"]["warnings"],
            verdict=review["verdict"],
            accepted=not result["stale"]
            and not issues
            and review["verdict"] == "accept"
            and not review["issues"],
        )
    if (result["status"] == "completed") != result["accepted"]:
        raise ValueError("Inconsistent lead delivery")
    return result


def main():
    folder = BASE / "v2" / datetime.now().strftime("%Y%m%d%H%M%S")
    folder.mkdir(parents=True)
    store = Store(folder / "offline.sqlite3")
    store.seed({"project": questions()["Campus"]})
    model = Model(["0", "1"])
    config = graph_config(str(uuid4()))
    task = {
        "task_type": "commission",
        "task_scope": {},
        "task_budget": 42,
        "goal": "复核十科综合医院的全院分配、首层和多主体行程。",
    }
    runtime = bundle(model, store)
    with (
        SqliteSaver.from_conn_string(str(folder / "checkpoints.sqlite3")) as saver,
        tracing_context(enabled=False),
    ):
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
