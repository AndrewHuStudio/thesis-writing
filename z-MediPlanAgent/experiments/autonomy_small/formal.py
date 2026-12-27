"""Offline S integration. Token caps never authorize or enable network access."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from uuid import uuid4

from .run import offline
from .closure import SIZE_GOAL, verify


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(out, name, value):
    (out / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False), encoding="utf8")


def check_copy(expected, actual, path="project"):
    """Check every field and ordered stop, without logging the field contents."""
    require(type(expected) is type(actual), f"Type changed at {path}")
    if isinstance(expected, dict):
        for key in sorted(expected.keys() | actual.keys()):
            require(key in expected and key in actual, f"Missing or added {path}.{key}")
            check_copy(expected[key], actual[key], f"{path}.{key}")
    elif isinstance(expected, list):
        require(len(expected) == len(actual), f"Length changed at {path}")
        for i, pair in enumerate(zip(expected, actual)):
            check_copy(*pair, f"{path}[{i}]")
    else:
        require(expected == actual, f"Changed {path}")


def stage(out, name, project, budget, ledger, campus=None):
    from agents.group_design import progress
    from checkpoint_storage import PackedCheckpoints
    from core.store import Store
    from experiments.autonomy_guard.guard import Guard
    from langgraph.checkpoint.sqlite import SqliteSaver
    from mediplan import mediplan, graph_config, delivery_state
    from tools.group_brief import PROJECT

    require(not ledger.stopped, "run_stopped")
    sizing = name == "size"
    task, operation = ("requirements", "program") if sizing else ("ground_delivery", "design")
    goal = ("根据原始委托编制首层任务书，保留全部需求、来向和行程，明确容量假设。"
            if sizing else "依据本轮冻结任务书设计首层，逐房落实入口、候诊、业务行程及结构。"
            "按实际校验反馈修订并交付可复验平面，说明未解决的问题。")
    if sizing and campus is not None:
        goal = SIZE_GOAL
    db = out / (name + ".sqlite3")
    require(not db.exists(), "Expected a new stage database")
    save(out, name + "-input", {PROJECT: project})
    store = Store(db)
    store.seed({PROJECT: project})
    version, reloaded = store.read([PROJECT])[PROJECT]
    require(version == 1, "Wrong project revision")
    check_copy(project, reloaded)
    if campus is None:
        model = Guard(ledger, name, store)
    else:
        require(campus.ledger is ledger and budget is None, "Conflicting budget mode")
        model = campus.model(name, store)
    scope = {"operation": operation}
    task_id = str(uuid4())
    config = graph_config(task_id)
    inputs = dict(goal=goal, task_type=task, task_scope=scope, task_budget=14 if sizing else 54)
    if budget is not None:
        inputs["task_tokens"] = budget
    with SqliteSaver.from_conn_string(str(db)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(model, store, checkpointer=saver, local_research=True)
        for _ in graph.stream(inputs, config, stream_mode="custom", subgraphs=True,
                              durability="sync", version="v1"):
            pass
        snapshot = graph.get_state(config)
    state = snapshot.values
    result = dict(task_id=task_id, status=state["status"], stop_reason=state.get("stop_reason"),
                  pause_detail=state.get("pause_detail"), completion=state.get("completion_result"),
                  audit=model.audit, attempts=ledger.attempts, charged=ledger.charged)
    if state.get("stop_reason") == "model_error":
        result["model_error"] = state["result"]
    local = None
    if sizing and (state["status"] in ("completed", "blocked", "needs_input")
                   or ledger.stopped == "unverified_sizing_text"):
        try:
            require(ledger.stopped != "unverified_sizing_text",
                    f"size.attempts[{ledger.attempts}].content: Guard rejected extra text")
            require(state["task_id"] == task_id and state["goal"] == goal and not snapshot.next,
                    "size.task: unexpected source or unfinished checkpoint")
            result["closure"] = verify(state, store)
        except (ValueError, KeyError, IndexError, TypeError) as error:
            ledger.stop("sizing_review")
            location = str(error) if str(error).startswith("size.") else "size.finish: invalid record"
            result["review"] = dict(reason=location, checkpoint="size.sqlite3", task_id=task_id)
            save(out, name, result)
            raise ValueError(f"{location}. Review size.sqlite3 task {task_id}") from error
    if campus is not None:
        result["guard_stop"] = ledger.stopped
        try:
            local = campus.finish(name, snapshot)
        finally:
            save(out, name, result)
    if not sizing:
        result["delivery"] = delivery_state(store, state)
        if local is not None and ledger.stopped == "floor_published":
            result["local_revision"] = local["floor_revision"]
            save(out, name, result)
            return store, result
    save(out, name, result)
    if ledger.stopped not in (None, "verified_floor") or state["status"] != "completed" or snapshot.next:
        reason = result.get("model_error") or (result["pause_detail"] or {}).get("kind")
        ledger.stop(reason or "incomplete")
        raise ValueError(f"{name} stopped: {reason or ledger.stopped}")
    require(state["task_id"] == task_id and state["completion_type"] == task
            and state["completion_scope"] == scope and progress(store, state).get("ready"),
            f"{name} publication evidence invalid")
    return store, result


def freeze(store, project, revision):
    from tools.campus import expand
    from tools.group_brief import PROJECT, BRIEF, current
    from tools.access_policy import require_ready

    require(store.read([PROJECT])[PROJECT] == (1, project), "Changed commission")
    brief = current(store.read, BRIEF, revision)
    require(brief["sources"] == {PROJECT: 1} and not store.describe([BRIEF])[BRIEF][2],
            "Stale programme")
    require_ready(brief["prediction"])
    p = brief["problem"]
    require(p["brief"]["project_revision"] == 1, "Changed source revision")
    check_copy(expand(project, p["brief"]), p, "design_brief.problem")
    check_copy(brief["decision"], p["brief"]["decision"], "design_brief.decision")
    check_copy(brief["sharing"], p["brief"]["sharing"], "design_brief.sharing")
    check_copy({k: r["places"] for k, r in p["rooms"].items() if r["places"] > 1},
               brief["waiting"], "design_brief.waiting")
    require(p["rooms"] and p["trips"] and p["brief"]["lobby"] > 0, "Incomplete programme")
    return p


def deliver(store, result, project, out):
    from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR, current
    from layout_engine.boundaries import column_audit
    from tools.group_design import handoff
    from .sheet import render

    receipt = handoff(store)
    save(out, "handoff", receipt)
    revision = receipt["floor_revision"]
    if "local_revision" in result:
        require(result["local_revision"] == revision, "Local handoff changed")
        print("Local geometry only. Lead did not finish.")
    else:
        require(result["delivery"] == dict(current=True, revision=revision)
                and result["completion"]["artifact"] == dict(key=FLOOR, revision=revision),
                "Delivery not current")
    floor = current(store.read, FLOOR, revision)
    require(floor == receipt["floor"], "Handoff differs from publication")
    sources = floor["sources"]
    brief = current(store.read, BRIEF, sources[BRIEF])
    org = current(store.read, ORG, sources[ORG])
    study = current(store.read, STUDY, floor["delivery"]["study_revision"])
    require(store.read([PROJECT])[PROJECT] == (1, project) and brief["problem"] == project
            and study["sources"] == sources and study["intent"] == org["intent"] == floor["intent"],
            "Programme, organization or study changed")
    plan, check = floor["plan"], receipt["check"]
    require(not check["errors"] and set(project["rooms"]) <= plan["boxes"].keys()
            and plan["doors"] and plan["columns"] and len(plan["grid"]) == 2 and all(plan["grid"])
            and set(check["lengths"]) == {t["id"] for t in project["trips"]},
            "Missing room geometry, structure, openings or journeys")
    print("Column audit", column_audit(plan))
    render(out, project, plan, check)


def pipeline(out, size=None, design=None, *, campus=None):
    from experiments.autonomy_guard.guard import Ledger

    if campus is not None:
        from experiments.autonomy_guard.campus import CampusRun
        require(type(campus) is CampusRun and size is None and design is None,
                "Conflicting budget mode")
    ledger = campus.ledger if campus is not None else Ledger()
    try:
        execute(out, ledger, size, design, campus)
        ledger.stop("verified_floor")
    finally:
        ledger.stop("incomplete")
        save(out, "ledger", dict(attempts=ledger.attempts, charged=ledger.charged, stopped=ledger.stopped))
        if campus is not None:
            save(out, "attempts", campus.meter)


def execute(out, ledger, size, design, campus):
    from experiments.campus.schedule import request
    from layout_engine.validation import fingerprint
    from tools.group_brief import BRIEF

    raw = request("S")
    store, result = stage(out, "size", raw, size, ledger, campus)
    ref = result["completion"]["artifact"]
    require(ref["key"] == BRIEF and result["completion"]["sources"] == {"project": 1},
            "Wrong sizing publication")
    frozen = freeze(store, raw, ref["revision"])
    save(out, "transfer", dict(source_task=result["task_id"], source=result["completion"],
                               commission_sha256=fingerprint(raw), project_sha256=fingerprint(frozen),
                               destination=dict(key="project", revision=1),
                               conversion="tools.campus.expand",
                               derived=["rooms.short", "rooms.cap", "brief.occupants",
                                        "brief.lobby", "brief.room_net"],
                               trips="ordered source names map to the first matching room ID",
                               access="trip roles and gates only, no independent access matrix",
                               closure=result["closure"]))
    store, result = stage(out, "design", frozen, design, ledger, campus)
    deliver(store, result, frozen, out)
    print(out / "floor.pdf")


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorized-tokens", nargs=2, type=int, metavar=("SIZE", "DESIGN"),
                        help="Additional native per-task caps. Still offline.")
    args = parser.parse_args()
    if args.authorized_tokens and min(args.authorized_tokens) <= 0:
        parser.error("Both budgets must be positive")
    sys.addaudithook(offline)
    for flag in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        os.environ[flag] = "false"
    for key in ("APIYI_API_KEY", "AGENT_MODEL", "BaseURL", "API_KEY", "LANGSMITH_API_KEY"):
        os.environ.pop(key, None)
    require(os.getenv("MEDIPLAN_BUILDING_EXPERIMENT") in (None, "", "design"), "Wrong registry")
    from core.workspace import ACCEPTANCE, prepare_workspace

    prepare_workspace()
    out = Path(tempfile.mkdtemp(prefix="campus-S-formal-", dir=ACCEPTANCE))
    print(out, flush=True)
    pipeline(out, *(args.authorized_tokens or ()))


if __name__ == "__main__":
    try:
        run()
    except (ValueError, KeyError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(2)
