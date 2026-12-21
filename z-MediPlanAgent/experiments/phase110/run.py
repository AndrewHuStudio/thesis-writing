"""Independent CLI runs. Preserve each first delivery and role receipts."""

import os
import sys
import json
import sqlite3
import subprocess
import re
from time import perf_counter
from datetime import datetime, timezone
from hashlib import sha256
from core.workspace import ROOT, ACCEPTANCE
from core.observability import settings
from core.model import ApiyiModel
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

HOME = ACCEPTANCE / "phase110"
GOAL = """独立完成中型综合门诊 B 首层设计。60×80 米，四周退 5 米，南主路、东次路、北可后勤。候选接驳点与现有功能、规模、全部行程沿用委托。保留全科四诊、儿科两诊及必要的共享、辅助、后勤、医护、药房、检验和设备空间。由 Lead、Analyst、Topology、Layout 自主判断整体形态、交通组织、服务关系和开门策略。重点考虑建筑整体、人群使用、空间效率和场地联系，自行权衡并交付可核验的首版。"""


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def snapshot(source, target):
    with (
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as src,
        sqlite3.connect(target) as dst,
    ):
        src.backup(dst)
        assert dst.execute("pragma integrity_check").fetchone()[0] == "ok"


def frozen(name):
    base = HOME / name
    return {
        k: digest(base / k)
        for k in ("original.sqlite3", "original.json", "events.jsonl", "result.json", "usage.jsonl")
    }


def write(file, value):
    with file.open("x", encoding="utf8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


class BlockOld:
    def find_spec(self, fullname, path, target=None):
        if fullname.startswith(("tools.reviewer", "agents.reviewer", "experiments.circulation")) or re.search(
            r"(^|\.)layout(?:0[1-9]|1[0-8])", fullname, re.I
        ):
            raise RuntimeError(f"Unexpected historical layout dependency {fullname}")


def observe_cli(stage, command):
    from mediplan import main

    t = perf_counter()
    mon = sys.monitoring
    slot = mon.PROFILER_ID
    mon.use_tool_id(slot, "phase110")
    with (stage / "usage.jsonl").open("x", encoding="utf8") as log:

        def response(code, offset, value):
            if isinstance(value, dict):
                calls = [v["function"]["name"] for v in value.get("tool_calls", [])]
                print(
                    json.dumps(dict(seconds=perf_counter() - t, calls=calls, usage=value.get("usage"))),
                    file=log,
                    flush=True,
                )

        mon.register_callback(slot, mon.events.PY_RETURN, response)
        mon.set_local_events(slot, ApiyiModel.complete.__code__, mon.events.PY_RETURN)
        try:
            with (
                (stage / "result.json").open("x", encoding="utf8") as out,
                (stage / "events.jsonl").open("x", encoding="utf8") as err,
            ):
                with redirect_stdout(out), redirect_stderr(err):
                    return main(command)
        finally:
            mon.set_local_events(slot, ApiyiModel.complete.__code__, 0)
            mon.free_tool_id(slot)


def execute(name):
    if not re.fullmatch("[a-zA-Z0-9_-]+", name):
        raise ValueError(name)
    os.environ["LANGSMITH_TRACING"] = "false"
    sys.meta_path.insert(0, BlockOld())
    from mediplan import main, Store
    from tools.group_design import handoff

    model = ApiyiModel.from_agent_config(settings())
    stage = HOME / name
    stage.mkdir(parents=True)
    db = stage / "project.sqlite3"
    write(stage / "seed.json", {"project": read(Path(__file__).with_name("B.json"))})
    if main(["--db", str(db), "seed", str(stage / "seed.json")]) != 0:
        raise RuntimeError("seed failed")
    args = [GOAL, "--task-steps", "110"]
    write(
        stage / "run.json",
        dict(
            start=datetime.now(timezone.utc).isoformat(),
            goal=args,
            model=model.name,
            provider=model.provider,
            output=model.max_output_tokens,
            commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip(),
        ),
    )
    start = perf_counter()
    rc = observe_cli(stage, ["--db", str(db), "--events", "start", *args])
    elapsed = perf_counter() - start
    rows = [json.loads(row)["usage"] for row in (stage / "usage.jsonl").read_bytes().splitlines()]
    timing = dict(
        seconds=elapsed,
        exit=rc,
        requests=len(rows),
        missing=sum(not r for r in rows),
        **{
            k: sum((r or {}).get(k, 0) for r in rows)
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        },
    )
    write(stage / "timing.json", timing)
    print(name, timing, flush=True)
    if not (stage / "result.json").stat().st_size:
        return 2
    result = read(stage / "result.json")
    print(result["status"], result.get("delivery"), flush=True)
    log = [
        json.loads(a)
        for a in (stage / "events.jsonl").read_bytes().splitlines()
        if a.startswith(b"{") and a.endswith(b"}")
    ]
    roles = {"lead", "analyst", "topology", "layout"}
    agents = {e["agent"] for e in log if e["kind"] == "tool_result" and e["receipt"]["ok"]}
    assert not any(e.get("agent") and e["agent"] not in roles for e in log)
    if result["status"] != "completed" or not result.get("delivery", {}).get("current"):
        return 1
    data = handoff(Store(db))
    assert agents == roles and not data["check"]["errors"] and not timing["missing"]
    assert data["check"]["reachable"] == 69
    snapshot(db, stage / "original.sqlite3")
    write(stage / "original.json", data)
    write(stage / "seal.json", frozen(name))
    return 0


if __name__ == "__main__":
    raise SystemExit(execute(sys.argv[1]))
