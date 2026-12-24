"""Paired studies. Only the frozen schedule enters A. C sees the same-batch working draft, never a published floor."""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from experiments.spatial.sites import frozen
from layout_engine.coordination import brief, local_pass, readback
from layout_engine.validation import fingerprint
from tools.group_brief import PROJECT, STUDY, make
from tools.group_design import handoff

DATA = ACCEPTANCE / "cooperate-03"
GEOMETRY = "B2"


def write(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)


def paired(size):
    return json.loads((DATA / GEOMETRY / (size + ".json")).read_bytes())


def baseline(size):
    p = frozen(size)
    src = Store(DATA / "A1" / (size + ".sqlite3"))
    if src.read([PROJECT])[PROJECT][1] != p | {"spatial": True}:
        raise ValueError("A schedule drift")
    floor = handoff(src)["floor"]
    receipt = floor["delivery"]
    rev = receipt["study_revision"]
    idx = receipt["candidate"]
    s = src.read_revision(STUDY, rev)[0]
    a = s["trials"][idx - 1]
    intent = s["intent"]
    readback(p, intent, a)
    if a["metrics"]["plan_id"] != receipt["geometry_sha256"]:
        raise ValueError("baseline drift")
    start = time.monotonic()
    b, attempts = local_pass(p, intent, a)
    result = {
        "input_sha256": fingerprint(p),
        "study": rev,
        "candidate": idx,
        "seed": a["control"]["seed"],
        "original": a,
        "intent": intent,
        "attempts": attempts,
        "selected": next((i for i, row in enumerate(attempts, 1) if row is b), 0),
        "seconds": round(time.monotonic() - start, 3),
    }
    (DATA / GEOMETRY).mkdir(exist_ok=True)
    write(DATA / GEOMETRY / (size + ".json"), result)
    print(size, brief(a), brief(b), flush=True)


def chosen(record):
    return record["attempts"][record["selected"] - 1] if record["selected"] else record["original"]


def run(size, label):
    p = frozen(size)
    folder = DATA / label
    folder.mkdir(exist_ok=True)
    path = folder / (size + ".sqlite3")
    if path.exists():
        raise FileExistsError(path)
    seed = {PROJECT: p | {"spatial": True}}
    goal = (
        "独立完成本项目首层建筑空间设计和几何交付。任务书和行程冻结，areas 为空，候诊按 "
        + json.dumps(p["seats"], ensure_ascii=False)
        + "。请求冻结预测辅助设计。只统计由实际建筑门位起算的室内行程。"
    )
    if label.startswith("C"):
        r = paired(size)
        if r["input_sha256"] != fingerprint(p):
            raise ValueError("changed benchmark")
        b = chosen(r)
        readback(p, r["intent"], b)
        seed[STUDY] = make(
            {PROJECT: 1},
            decision="本次配对实验初排，未发布。",
            base=0,
            edit=0,
            paired=True,
            editable=None,
            intent=r["intent"],
            trials=[b],
            input_sha256=fingerprint(p),
        )
        goal += (
            "本次为配对推敲实验，ground_study r1 是本轮未发布工作底图。请新委派 Analyst 用 program_ground_floor 按冻结条件正式发布 design_brief。"
            "请保留这张图研究局部改进。Topology 依据实测提出组织修改，使用 from_study，允许无效时回退。"
            "Layout 在原底图上验证，不重新做全楼试排。至少完成一次真实的发布前反馈："
            "首轮 Layout 试算后先不 select，以 blocked 将实际问题与比较证据交给 Lead 转 Topology，"
            "收到首轮反馈后必须新委派 Topology (operation=organize, brief_revision=1，不用 edit、不用 resume_from)，"
            "Topology 再判断修改尺度，由 Layout 检查并选案。重视工作穿候诊、洁污共段、入口服务和边界。"
            "结合分流对照和原入口服务对象，避免无效折返与工作穿候诊，比较方案的实际得失。"
            "须保留几何调整已取得的连续界面与共墙成果，核对医疗街、邻接单元及交通核。"
            "最多两轮组织调整。第二轮若有有效候选，必须选出一张实验图交建筑师评阅（可回退），保留失败和遗留问题。不得虚报成效。"
        )
    else:
        goal += "根据实际使用效果推敲可行方案，检查入口服务、医患往返及污物流线。选案并说明遗留缺陷。"
    Store(path).seed(seed)
    execute(size, label, folder, goal)


def execute(size, label, folder, goal):
    path = folder / (size + ".sqlite3")
    (folder / (size + ".goal")).write_text(goal, "utf8")
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "mediplan.py",
        "--db",
        str(path),
        "--events",
        "start",
        goal,
        "--task-steps",
        "64",
    ]
    start = time.monotonic()
    with (folder / (size + ".events")).open("wb") as log, (folder / (size + ".result")).open("wb") as out:
        result = subprocess.run(cmd, cwd=ROOT, stdout=out, stderr=log, check=False)
    seconds = round(time.monotonic() - start, 2)
    (folder / (size + ".seconds")).write_text(str(seconds), "utf8")
    print(size, label, result.returncode, seconds, flush=True)
    result.check_returncode()


if __name__ == "__main__":
    label = sys.argv[1]
    sizes = sys.argv[2] if len(sys.argv) > 2 else "LMS"
    if label == GEOMETRY:
        for k in sizes:
            baseline(k)
    else:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda k: run(k, label), sizes))
