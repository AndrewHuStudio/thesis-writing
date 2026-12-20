"""Measure the unmodified CLI in an isolated project. Python 3.12, synthetic inputs only."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import get_ident
from time import perf_counter
from zipfile import ZipFile

HERE = Path(__file__).resolve()
sys.path.insert(0, str(Path.cwd()))
from core.workspace import ACCEPTANCE, ROOT

OUT = ACCEPTANCE / "performance"
INPUT = ROOT / "docs/phase1/evidence/phase1.zip"
MODEL = "deepseek-v4.1-flash-1214/bd3"


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def save(path, value):
    path.write_text(dump(value), encoding="utf8")


def load(path):
    return json.loads(path.read_text("utf8"))


def size(item):
    return len(dump(item).encode())


def database_bytes(path):
    return {k: p.stat().st_size if p.exists() else 0
            for k, p in (("db", path), ("wal", Path(str(path) + "-wal")))}


def request_sizes(messages, tools):
    parts = Counter()
    for row in messages:
        role = row["role"]
        if role == "tool":
            role += "/" + json.loads(row["content"]).get("tool", "?")
        parts[role] += size(row)
    parts["definitions"] = size(tools)
    parts["request"] = size([messages, tools])
    return dict(parts)


def observe(args):
    # Passive function events. No monkeypatches, mocks, graph substitutions or prompt logging.
    t0 = perf_counter()
    import mediplan
    from core.model import ApiyiModel
    from core.runtime import emit
    from tools.layout17.agents import reassess
    from tools.layout18.design import explore
    from tools.layout18.revisions import refine_plan
    from tools.layout18 import relations
    from tools.reviewer.floor import build_report
    from agents.project_context import project_context
    from langgraph.checkpoint.sqlite import SqliteSaver

    db = Path(args[0])
    output = Path(args[1])
    clock = sys.monitoring
    slot = clock.PROFILER_ID
    clock.use_tool_id(slot, "mediplan bench")
    pending, records = {}, []
    calls = (ApiyiModel.complete, reassess, explore, refine_plan, relations.predict, relations.predict_local,
             build_report, project_context, SqliteSaver.put, SqliteSaver.put_writes, emit)
    if hasattr(relations, "predict_groups"):
        calls += (relations.predict_groups, relations.score_batch)
    labels = {f.__code__: f.__qualname__ for f in calls}

    def enter(code, offset):
        frame = sys._getframe(1)
        start = perf_counter()
        if code is emit.__code__:
            local = frame.f_locals
            if local["kind"] in ("tool_started", "tool_result", "delegated", "model_failed"):
                state = local["state"]
                records.append(dict(kind=local["kind"], role=state["agent"], task=state["task_id"],
                                    at=round(start-t0, 6), thread=get_ident()))
            return
        row = dict(kind=labels[code], at=round(start-t0, 6), thread=get_ident())
        if code is ApiyiModel.complete.__code__:
            local = frame.f_locals
            caller = frame.f_back
            while caller and caller.f_code.co_name != "complete_turn":
                caller = caller.f_back
            state = caller.f_locals["state"] if caller else {}
            row.update(role=state.get("agent"), task=state.get("task_id"),
                       parts=request_sizes(local["messages"], local["tools"]), **database_bytes(db))
        pending[id(frame)] = row
        records.append(row)

    def leave(code, offset, value):
        if code is emit.__code__:
            return
        row = pending.pop(id(sys._getframe(1)))
        row["end"] = round(perf_counter()-t0, 6)
        if code is ApiyiModel.complete.__code__:
            usage = value.get("usage") or {}
            details = usage.get("prompt_tokens_details") or {}
            row["cached"] = usage.get("prompt_cache_hit_tokens", details.get("cached_tokens"))
            row["actions"] = [c["function"]["name"] for c in value.get("tool_calls", [])]

    clock.register_callback(slot, clock.events.PY_START, enter)
    clock.register_callback(slot, clock.events.PY_RETURN, leave)
    for code in labels:
        clock.set_local_events(slot, code, clock.events.PY_START | clock.events.PY_RETURN)
    try:
        return mediplan.main(["--db", str(db), "--env-file", os.environ["MP_CONFIG_FILE"], "--events", *args[2:]])
    finally:
        for code in labels:
            clock.set_local_events(slot, code, 0)
        clock.free_tool_id(slot)
        save(output, records)


def fixture(key):
    with ZipFile(INPUT) as z:
        case = json.loads(z.read(key + ".json"))
        name = case["stages"][0]["name"]
        raw = next(r for r in json.loads(z.read("runs.json")) if r["name"] == name)
        assert raw["input"] == case["commission"] and case["model"] == MODEL
        return raw["input"], raw["seed"], [s["budget"]["limit"] for s in case["stages"] if s.get("budget")]


def worker(source, db, folder, command):
    environment = os.environ | {"PYTHONUTF8": "1", "LANGSMITH_TRACING": "false", "PYTHONDONTWRITEBYTECODE": "1"}
    base = [sys.executable, str(HERE), "probe", str(db), str(folder/"profile.json")]
    start = perf_counter()
    before = database_bytes(db)
    with (folder/"events.jsonl").open("xb") as err, (folder/"result.json").open("xb") as out:
        code = subprocess.run(base + command, cwd=source, env=environment, stderr=err, stdout=out).returncode
    wall = perf_counter()-start
    path = folder/"result.json"
    result = load(path) if path.stat().st_size else {}
    info = dict(seconds=round(wall, 3), exit=code, before=before, after=database_bytes(db),
                status=result.get("status", "exception"), stop=result.get("stop_reason"), budget=result.get("budget"))
    save(folder/"timing.json", info)
    print(folder.parent.name, folder.name, info, flush=True)
    if result and result.get("model") != MODEL:
        raise ValueError("Different model")
    return result


def run(group, key, source, *, follow=None):
    root = OUT / group / key
    db = root/"project.sqlite3"
    stage = "design"
    raw, seed, budgets = fixture(key)
    if follow:
        result = load(root/"design"/"result.json")
        task = result["task_id"]
        if follow in ("read", "read-again", "read-3", "read-4"):
            command = ["resume", task, "--message", "请只读当前成果，简短报告患者室内平均和最长行程、路径总数及医护穿候诊数，不做设计改动。",
                       "--task-type", "read_state", "--task-scope", dump({"keys": ["floor_review_report"]}),
                       "--task-steps", "30"]
        elif follow == "retry":
            command = ["resume", task]
        else:
            with ZipFile(INPUT) as z:
                actions = {r["name"]: r["input"] for r in json.loads(z.read("runs.json"))}
            command = ["resume", task, *actions[follow]["action"][2:]]
        stage = follow
    else:
        root.mkdir(parents=True, exist_ok=False)
        if seed:
            save(root/"seed.json", seed)
            subprocess.run([sys.executable, "-B", "mediplan.py", "--db", str(db), "seed", str(root/"seed.json")],
                           cwd=source, check=True, stdout=subprocess.DEVNULL)
        command = ["start", "--task-type", "ground_delivery", "--task-scope", dump(raw["scope"]),
                   "--task-steps", str(budgets[0]), raw["goal"]]
    folder = root/stage
    folder.mkdir(exist_ok=False)
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).decode().strip()
    save(folder/"run.json", dict(commit=rev, action=command, model=MODEL,
                                 input_sha256=sha256(dump([seed, raw]).encode()).hexdigest()))
    answer = worker(source, db, folder, command)
    if not follow and answer.get("stop_reason") == "task_budget" and len(budgets) > 1:
        extra = root/"extend"
        extra.mkdir()
        command = ["resume", answer["task_id"], "--extend-steps", str(budgets[1]-budgets[0])]
        save(extra/"run.json", dict(commit=rev, action=command, model=MODEL))
        answer = worker(source, db, extra, command)
    return answer.get("status") == "completed"


if __name__ == "__main__":
    if sys.argv[1:2] == ["probe"]:
        sys.exit(observe(sys.argv[2:]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group")
    parser.add_argument("cases", nargs="+", choices=list("ABCDEFGI"))
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--follow")
    parser.add_argument("--jobs", type=int, default=2)
    options = parser.parse_args()
    with ThreadPoolExecutor(options.jobs) as pool:
        ok = list(pool.map(lambda k: run(options.group, k, options.source.resolve(), follow=options.follow),
                           options.cases))
    sys.exit(0 if all(ok) else 1)
