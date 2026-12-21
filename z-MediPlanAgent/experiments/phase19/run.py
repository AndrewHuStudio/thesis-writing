"""Reproducible headless run of the public CLI. Observe transport without changing agent decisions."""

import argparse
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import json
import os
import re
import sqlite3
import subprocess
import sys
from time import perf_counter

from core.workspace import ACCEPTANCE, ROOT
from core.model import ApiyiModel
from core.observability import settings
from .commission import GOAL, project

HOME = ACCEPTANCE / "phase19"
REVISION = """请在本项目现行首层平面和 Reviewer 报告上进行一次真实局部修改。仅重新设计 first 指定的入口公共服务组团，
在原边界内改变其服务组织和内部通行关系，解决审查提出的问题。不可只改名字或仅开一扇门，需有实际的房间重新组织。
锁定其他组团、场地接入、任务书和柱网。由 Topology 提案、Layout 局改、Reviewer 独立复验，Lead 决策并交付。
如不可行请基于冲突再研究同范围内的组织方案，保留失败证据。"""


def write(file, value):
    with file.open("x", encoding="utf8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


class BlockOld:
    def find_spec(self, fullname, path, target=None):
        if re.search(r"(^|\.)layout(?:0[1-9]|1[0-8])", fullname, re.I):
            raise RuntimeError(f"Unexpected historical layout dependency {fullname}")


def observe_cli(stage, command):
    from mediplan import main

    t = perf_counter()
    mon = sys.monitoring
    slot = mon.PROFILER_ID
    mon.use_tool_id(slot, "phase19")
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


def execute(name, action):
    if not re.fullmatch("[A-Za-z0-9_-]+", name):
        raise ValueError("Use a new project label")
    os.environ["LANGSMITH_TRACING"] = "false"
    sys.meta_path.insert(0, BlockOld())
    from mediplan import main
    from core.store import Store
    from tools.group_design import handoff

    base = HOME / name
    db = base / "project.sqlite3"
    if action == "design":
        base.mkdir(parents=True, exist_ok=False)
        write(base / "seed.json", {"project": project()})
        assert main(["--db", str(db), "seed", str(base / "seed.json")]) == 0
        args = ["start", GOAL]
    else:
        old = next(path for path in sorted(base.glob("*/result.json"), reverse=True) if path.stat().st_size)
        source = json.loads(old.read_bytes())
        args = ["resume", source["task_id"]]
        if action == "revise":
            if not source.get("delivery", {}).get("current"):
                # Restart only from an independently measured floor whose full lineage is still present.
                baseline = handoff(Store(db))
                prior = [
                    read
                    for folder in sorted(base.glob("*/verified.json"))
                    if (read := json.loads(folder.read_bytes())) == baseline
                ]
                if source["status"] not in ("blocked", "limit_reached"):
                    raise ValueError("Need reviewed prior design")
                if not prior:
                    from .records import snapshot
                    from layout_engine.validation import protected

                    state, _ = snapshot(old.parent)
                    floor = baseline["floor"]
                    change = floor["change"]
                    if (
                        not change
                        or state["floor_layout"] != floor
                        or state["floor_review_report"] != baseline["review"]
                    ):
                        raise ValueError("Missing audited intermediate")
                    original = Store(db).read_revision("floor_layout", change["base"])[0]
                    if change["previous"] != original["delivery"]["geometry_sha256"] or protected(
                        original["plan"], change["group"]
                    ) != protected(floor["plan"], change["group"]):
                        raise ValueError("Intermediate changed protected objects")
                args = [
                    "start",
                    REVISION
                    + "这是上一轮受阻后同一项目上的新委托。请使用最新已审 floor_revision 作为基准，新提案应明确回应本次复验目标。只需交付一版实质性重组并独立复验，记录尚未解决的取舍。",
                ]
            else:
                args += ["--message", REVISION]
        if action == "recheck":
            from tools.group_design import verified

            store = Store(db)
            n = store.read(["floor_layout"])["floor_layout"][0]
            f, _ = verified(store.read, n)
            report = store.read(["floor_review_report"])["floor_review_report"]
            if (
                source["status"] != "needs_input"
                or not f["change"]
                or f["change"]["report"] != report[0]
                or f["change"]["previous"] != report[1]["check"]["plan_id"]
            ):
                raise ValueError("Expected an interrupted revision awaiting independent recheck")
            args += [
                "--message",
                f"继续原委托。floor_layout 第 {n} 版已发布，旧报告过期是正常版本保护。现在委派 reviewer，task_scope 仅填 floor_revision={n}，由其独立量测、发布 review_floor_layout（expected_revision={report[0]}）。Lead 核对当前版本和实测，交付本次重排与遗留问题即可。无需继续改动或回退，禁止混用旧报告。",
            ]
    if action not in ("recover", "recheck"):
        args += [
            "--task-type",
            "ground_delivery",
            "--task-scope",
            json.dumps(dict(operation=action, review=True)),
            "--task-steps",
            "135" if action == "design" else "100",
        ]
    model = ApiyiModel.from_agent_config(settings())
    stage = base / (f"{len(list(base.glob('*/run.json'))):02}-" + action)
    stage.mkdir()
    write(
        stage / "run.json",
        dict(
            start=datetime.now(timezone.utc).isoformat(),
            args=args,
            version=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip(),
            model=model.name,
            provider=model.provider,
            output=model.max_output_tokens,
        ),
    )
    start = perf_counter()
    rc = observe_cli(stage, ["--db", str(db), "--events", *args])
    seconds = perf_counter() - start
    rows = [json.loads(s) for s in (stage / "usage.jsonl").read_bytes().splitlines()]
    total = sum((row["usage"] or {}).get("total_tokens", 0) for row in rows)
    timing = dict(seconds=seconds, exit=rc, usage=len(rows), total_tokens=total)
    write(stage / "timing.json", timing)
    with sqlite3.connect(db) as src, sqlite3.connect(stage / "checkpoint.sqlite3") as dest:
        src.backup(dest)
        assert dest.execute("pragma integrity_check").fetchone()[0] == "ok"
    print(name, action, timing, flush=True)
    if not (stage / "result.json").stat().st_size:
        return 2
    result = json.loads((stage / "result.json").read_bytes())
    print(result.get("status"), result.get("stop_reason"), result.get("delivery"), flush=True)
    if result.get("delivery", {}).get("current"):
        write(stage / "verified.json", handoff(Store(db)))
        return 0
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("action", choices=["design", "revise", "recover", "recheck"])
    opts = parser.parse_args()
    raise SystemExit(execute(opts.name, opts.action))
