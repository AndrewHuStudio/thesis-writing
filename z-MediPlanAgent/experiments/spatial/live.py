"""Run an unprompted tool sequence chosen by the configured four-role graph."""

import sys
import subprocess
import json
import time
from core.store import Store
from core.workspace import ROOT
from .sites import frozen, ROOT as DATA


def run(size, label, focus=""):
    folder = DATA / label
    folder.mkdir(exist_ok=True)
    db = folder / (size + ".sqlite3")
    if db.exists():
        raise FileExistsError(db)
    p = frozen(size)
    Store(db).seed({"project": p | dict(spatial=True)})
    goal = (
        "独立完成本项目首层建筑空间设计和几何交付。任务书和行程冻结，areas 为空，候诊按 "
        + json.dumps(p["seats"], ensure_ascii=False)
        + "。请求冻结预测辅助设计。"
        "根据真实使用效果推敲可行方案，尤其检查入口服务、医患往返及污物流线。"
        "明显不合理时在选案前重新设计。保留通过硬约束的候选供建筑师判断，推敲后选出相对较好的方案作为实验图纸并说明遗留缺陷，不要求最优或合规。全失败可重新组织。"
    )
    if focus:
        goal += focus
        (folder / (size + ".focus")).write_text(focus, "utf8")
    (folder / (size + ".goal")).write_text(goal, "utf8")
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "mediplan.py",
        "--db",
        str(db),
        "--events",
        "start",
        goal,
        "--task-steps",
        "64",
    ]
    start = time.monotonic()
    with (folder / (size + ".events")).open("wb") as log, (folder / (size + ".result")).open("wb") as out:
        r = subprocess.run(cmd, cwd=ROOT, stdout=out, stderr=log)
    duration = round(time.monotonic() - start, 2)
    (folder / (size + ".seconds")).write_text(str(duration), "utf8")
    print(label, size, r.returncode, duration, flush=True)


if __name__ == "__main__":
    run(*sys.argv[1:])
