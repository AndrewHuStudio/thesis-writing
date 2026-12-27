"""Air-gapped first-turn checks. The second input is an explicit sizing simulation."""
import sys


def deny_network(event, args):
    if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo", "subprocess.Popen"}:
        raise PermissionError("offline probe")


if __name__ == "__main__":
    sys.addaudithook(deny_network)

from pathlib import Path
import json
import tempfile
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith.utils import tracing_is_enabled
from core.store import Store
from experiments.campus.schedule import request
from mediplan import graph_config, mediplan
from tools.campus import expand
from .guard import Guard, Ledger


def probe():
    if tracing_is_enabled():
        raise RuntimeError("tracing must already be off")
    raw = request("S")
    simulated = expand(raw, dict(peak_hour=30, dwell_minutes=15, escorts=0.7, per_person=1.8,
                                adjust=[], sharing="保留原任务各单元及工位，未推定跨单元共享。",
                                decision="纯离线预检假设"))
    assert len(simulated["rooms"]) == 28
    tasks = [
        ("size", raw, "requirements", "program", 14,
         "根据原始委托编制首层任务书，保留全部需求、来向和行程，明确容量假设。"),
        ("design", simulated, "ground_delivery", "design", 54,
         "依据本轮冻结任务书设计首层，逐房落实入口、候诊、业务行程及结构。按实际校验反馈修订并交付可复验平面，说明未解决的问题。"),
    ]
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for stage, project, kind, operation, steps, goal in tasks:
            # Independent failed probes. A stopped size run cannot start a design run.
            db = Path(folder) / (stage + ".sqlite3")
            store = Store(db)
            store.seed({"project": project})
            config = graph_config(str(uuid4()))
            model = Guard(Ledger(), stage, store)
            with SqliteSaver.from_conn_string(str(db)) as saver:
                graph = mediplan(model, store, checkpointer=saver, local_research=True)
                assert not graph.get_state(config).values
                task = dict(goal=goal, task_type=kind, task_scope={"operation": operation}, task_budget=steps)
                events = [e for _, e in graph.stream(task, config, stream_mode="custom",
                          version="v1", subgraphs=True, durability="sync")]
                state = graph.get_state(config).values
            failures = [e for e in events if e["kind"] == "model_failed"]
            assert len(failures) == 1 and not failures[0]["retrying"]
            assert state["status"] == "failed" and model.ledger.attempts == 0
            assert state["result"] == "unverified_token_bounds"
            rows.append(dict(stage=stage, role=failures[0]["agent"], reason=state["result"],
                             external_requests=model.ledger.attempts, **model.audit))
    return dict(rooms=28, design_fixture="simulated 30 arrivals/h, 15 min, escorts 0.7, 1.8 m2/person",
                independent_first_turns=rows)


if __name__ == "__main__":
    print(json.dumps(probe(), ensure_ascii=False, indent=2))
