"""One targeted follow-up on each demonstrably affected 05 thread, only within unused steps."""

import os
import sys
import subprocess
from hashlib import sha256
from datetime import datetime
from core.model import ApiyiModel
from core.observability import settings
from core.store import Store
from core.workspace import ROOT
from agents.scale_design import target, KEYS
from tools.group_brief import PROJECT, BRIEF, ORG
from .scale_tasks import LABELS, validate_task
from .scale_run import BATCH, STEPS, load, write, log, local_env


def retest(label):
    local_env()
    if label not in LABELS:
        raise ValueError(label)
    folder = BATCH / label
    first = folder / "cold"
    db = folder / "project.sqlite3"
    before = load(folder / "gate-before.json")
    after = load(folder / "gate-fixed.json")
    result = load(first / "result.json")
    n = result["budget"]["remaining"]
    if not (
        before["denied"]
        and not before["visible"]
        and after["visible"]
        and after["validation"] == "access"
        and before["missing"] == after["missing"]
        and after["db_sha256"] == before["db_sha256"] == sha256(db.read_bytes()).hexdigest()
        and not after["stored_org"]
        and n > 0
        and n + result["budget"]["used"] == STEPS
        and result["status"] == "blocked"
    ):
        raise ValueError("no reproducible permission failure with unused allowance")
    if db.with_name(db.name + "-wal").exists():
        raise ValueError("open database")
    model = ApiyiModel.from_agent_config(settings())
    host = target(model)
    run = folder / "repair"
    run.mkdir(exist_ok=False)
    # Preserve the original checkpoint, task, draft and event history unchanged.
    copy = run / db.name
    with copy.open("xb") as out:
        out.write(db.read_bytes())
    assert sha256(copy.read_bytes()).hexdigest() == before["db_sha256"]
    store = Store(copy)
    state = store.read(KEYS)
    assert not state[ORG][0] and state[BRIEF][0] == 1
    assert validate_task(label, state[PROJECT][1]) == load(folder / "preflight.json")["project"]
    note = (
        "仅补测修复的组织发布接口。原权限报错源于程序隐藏发布工具，现已恢复，同一草稿仍需自行解决 access_feedback 中的接入缺口。"
        "project_work 是实时摘要，typology_review 是发布参数。请在本次验收内让 Analyst 重新确认同一冻结委托，"
        "再由 Topology 自主设计，Layout 如收到有效组织再试排，选择须有同版真实证据。"
        "不能代写他人决定。达到剩余预算或反复无进展就停止。"
    )
    args = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        "mediplan.py",
        "--db",
        str(copy),
        "--events",
        "resume",
        result["task_id"],
        "--message",
        note,
        "--task-type",
        "ground_delivery",
        "--task-scope",
        '{"operation":"design"}',
        "--task-steps",
        str(n),
    ]
    write(
        run / "start.json",
        dict(
            time=str(datetime.now()),
            mode="same-thread follow-up after action visibility fix",
            original=before["db_sha256"],
            previous_used=result["budget"]["used"],
            host=host,
            model=model.name,
            cap=n,
            arguments=args[4:],
            trace=False,
        ),
    )
    log(f"{label} 只读复现隐藏发布项，修复后同稿仍因 access 被拒。原线程副本做一次针对性续测，最多剩余 {n} 步。")
    with (run / "events.jsonl").open("xb") as err, (run / "result.json").open("xb") as out:
        proc = subprocess.run(
            args,
            env=os.environ | dict(MEDIPLAN_SCALE_RUN="authorized"),
            cwd=ROOT,
            stdout=out,
            stderr=err,
            check=False,
        )
    output = load(run / "result.json") if (run / "result.json").stat().st_size else {}
    summary = dict(
        time=str(datetime.now()),
        exit=proc.returncode,
        status=output.get("status"),
        stop=output.get("stop_reason"),
        steps=output.get("budget"),
        versions={k: r[0] for k, r in store.read(KEYS).items()},
    )
    if output.get("delivery", {}).get("current"):
        with (run / "handoff.json").open("xb") as out, (run / "handoff-errors.log").open("xb") as err:
            h = subprocess.run(
                [sys.executable, "-B", "mediplan.py", "--db", str(copy), "handoff"],
                cwd=ROOT,
                stdout=out,
                stderr=err,
                check=False,
            )
        summary["handoff"] = h.returncode == 0
    write(run / "end.json", summary)
    print(label, summary, flush=True)
    log(f"{label} 补测停止 {summary}")


if __name__ == "__main__":
    retest(sys.argv[1])
