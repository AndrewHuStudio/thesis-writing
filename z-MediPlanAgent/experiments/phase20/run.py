"""Immutable first deliveries; separate database for every independent audit."""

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
from experiments.phase19.commission import project
from experiments.phase19.records import events, read
from experiments.phase19.run import observe_cli, write, BlockOld

HOME = ACCEPTANCE / "phase20"
GOAL = """独立完成中型综合门诊 B 首层设计。60×80 米，四周退 5 米，南主路、东次路、北可后勤。候选接驳点与现有功能、规模、全部行程沿用委托。保留全科四诊、儿科两诊及必要的共享、辅助、后勤、医护、药房、检验和设备空间。由 Lead、Analyst、Topology、Layout 自主判断整体形态、交通组织、服务关系和开门策略。重点考虑建筑整体、人群使用、空间效率和场地联系，自行权衡并交付可核验的首版。"""
AUDIT = """独立审查此已冻结原案，评估建筑整体、入口、诊区组织、门厅与联系、实际使用条件及医疗流线。指出具体冲突、证据及建议，禁止改动设计。"""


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


def seal(names):
    assert len(set(names)) == len(names) == 3
    write(
        HOME / "freeze.json",
        dict(time=datetime.now(timezone.utc).isoformat(), files={k: frozen(k) for k in names}),
    )


def execute(name, review):
    assert re.fullmatch("[a-zA-Z0-9_-]+", name)
    os.environ["LANGSMITH_TRACING"] = "false"
    sys.meta_path.insert(0, BlockOld())
    from mediplan import main, Store
    from tools.group_design import handoff

    model = ApiyiModel.from_agent_config(settings())
    base = HOME / name
    if review:
        manifest = read(HOME / "freeze.json")["files"]
        assert name in manifest and all(frozen(n) == d for n, d in manifest.items())
        stage = base / "review"
        stage.mkdir()
        db = stage / "project.sqlite3"
        snapshot(base / "original.sqlite3", db)
        n = read(base / "original.json")["floor_revision"]
        args = [
            AUDIT,
            "--task-type",
            "floor_review",
            "--task-scope",
            json.dumps(dict(floor_revision=n)),
            "--task-steps",
            "24",
        ]
    else:
        stage = base
        stage.mkdir(parents=True)
        db = stage / "project.sqlite3"
        write(stage / "seed.json", {"project": project()})
        assert main(["--db", str(db), "seed", str(stage / "seed.json")]) == 0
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
    log = events(stage)
    agents = {e["agent"] for e in log if e["kind"] == "tool_result" and e["receipt"]["ok"]}
    if not review:
        assert not any(e.get("agent") == "reviewer" for e in log)
    if result["status"] != "completed" or not result.get("delivery", {}).get("current"):
        return 1
    data = handoff(Store(db))
    if review:
        assert agents == {"reviewer"} and data["floor"] == read(base / "original.json")["floor"]
        assert all(frozen(n) == d for n, d in manifest.items())
        write(stage / "audit.json", data["review"])
    else:
        assert agents == {"analyst", "lead", "topology", "layout"} and data["review"] is None
        snapshot(db, stage / "original.sqlite3")
        write(stage / "original.json", data)
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        seal(sys.argv[2:])
    else:
        assert sys.argv[1] in ("design", "audit")
        raise SystemExit(execute(sys.argv[2], sys.argv[1] == "audit"))
