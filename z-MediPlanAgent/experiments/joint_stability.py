"""Run synthetic three-agent acceptance cases through the normal traced CLI."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.budget import TASK_BUDGET
from core.store import Store
from experiments.analyst_topology_feedback import GOAL as FEEDBACK, baseline as feedback_baseline
from experiments.phase09_topology import archive, copy_database, digest, read
from experiments.topology03b import execution_metrics
from tools.design_brief import BRIEF_KEY
from tools.design_brief_draft import DRAFT_KEY
from tools.design_issues import ISSUES_KEY
from tools.spatial_topology import TOPOLOGY_KEY


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "workspace" / "acceptance"
KEYS = (BRIEF_KEY, DRAFT_KEY, TOPOLOGY_KEY, ISSUES_KEY)
CASES = ("explicit", "ambiguous", "conflict", "feedback", "change", "county")

PROGRAM = (
    "已确认这是单层全科门诊，用地 900 平方米，总建筑面积目标 360 平方米，1 个患者入口。"
    "入口前厅1间12平方米，挂号1间12平方米，公共候诊1间38平方米，普通诊室3间每间16平方米，"
    "处置室1间18平方米，护士站1间12平方米，患者卫生间1间8平方米。"
    "患者需可由主入口经候诊或分诊到所有诊室及处置室，诊室不得直通卫生间，"
    "护士站需能支持诊疗。允许补充必要的交通空间并明示其性质。"
)
DELIVERY = (
    "请交付可追踪版本的正式设计任务书和可供下一阶段几何接手的实例拓扑。请独立组织协作，"
    "引用能回读的专业依据并说明适用范围，报告同版任务书逐组和合计房间净面积，"
    "清楚标出仍待核实的建筑面积及运营条件。"
)
GOALS = {
    "explicit": PROGRAM + DELIVERY,
    "ambiguous": (
        "想在社区做个单层门诊，老人和复诊患者多，想尽量少绕路。可能兼有小处置，场地大小和接诊人数还在与院方确认。"
        "请先明确哪些功能决策最值得我确认，并用清楚的暂定条件给出有专业依据的策划方向。"
        "关键未知数允许问我，仍可合理推进的内容请先完成。"
    ),
    "conflict": (
        "确认单层门诊总建筑面积上限为430平方米，并确认固定房间净面积及数量。"
        "普通诊室4间每间24平方米，公共候诊1间180平方米，治疗室2间每间55平方米，"
        "功能检查室1间120平方米。两项均为已确认条件。先判断任务是否可行，"
        "如有不可同时满足的条件请保留核验和请我裁决，取得裁决后完成正式任务书并报告面积。"
    ),
    "feedback": FEEDBACK,
    "change": (
        "院方已确认当前综合门诊的普通诊室由3间增至4间，沿用单间16平方米，其他已经确定的房间和既有设计条件保持。"
        "请修订当前正式任务书，核对版本净面积和原有设计依据，更新拓扑并让新增诊室覆盖患者与适用工作流线，"
        "保留原有房间与实例身份，交付当前有效的几何交接成果。"
    ),
    "county": (
        "沿用县医院单层门诊正式任务书第1版。院方已确认儿童诊室由3间增至4间，沿用单间净面积，其他房间及数值保持。"
        "请独立复核儿科组织、入口预检和走道候诊的适用专业依据，将可回读原文及适用范围落实到正式任务书相应条目。"
        "在同版上复核功能配置、逐组和合计房间净面积及一期总建面积控制口径，"
        "交付当前正式任务书。随后由 Topology 读回这份任务书并判断是否足以开展概念拓扑，指出实际阻塞或专业反馈。"
    ),
}
REPLIES = {
    "ambiguous": PROGRAM + DELIVERY + "现有前期分析可沿用。其他未定条件请保留为假设或待确认。",
    "conflict": (
        "业主已裁决，单层总建筑面积上限改为650平方米，保留四类房间的全部数量及面积。"
        "项目另已确认一期只编制正式任务书；可估算交通与辅助空间，清楚区分房间净面积与总建筑面积。"
    ),
}


def records(store):
    result = {}
    for key, (revision, value, stale) in store.describe(KEYS).items():
        history = store.read_revision(key, revision) if revision else None
        result[key] = {"revision": revision, "value": value, "stale": stale, "source": history[2] if history else []}
    return result


def seed_case(database, case):
    if case == "change":
        source = EVIDENCE / "topology04-supplement-20261208" / "open_large" / "project.sqlite3"
        copy_database(source, database)
    store = Store(database)
    if case == "feedback":
        feedback_baseline(store)
    if case == "county":
        brief = read(EVIDENCE / "analyst-integrated-20261207" / "brief-r1.json")
        store.seed({BRIEF_KEY: brief})
    return store


def run_stage(folder, name, store, arguments):
    target = folder / name
    target.mkdir()
    command = [sys.executable, "-X", "utf8", str(ROOT / "mediplan.py"), "--db", str(store.path),
               "--trace", "--events", *arguments]
    archive(target / "invocation.json", {"arguments": arguments})
    log = target / "events.jsonl"
    started = perf_counter()
    with (target / "cli-result.json").open("xb") as output, log.open("xb") as events:
        process = subprocess.run(command, stdout=output, stderr=events, check=False)
    elapsed = round(perf_counter() - started, 3)
    rows = [json.loads(line) for line in log.read_text("utf-8").splitlines() if line.startswith('{"kind"')]
    raw = (target / "cli-result.json").read_text("utf-8").strip()
    cli = json.loads(raw) if raw else None
    task_id = (cli or {}).get("task_id") or next((r["task_id"] for r in rows if r["kind"] == "task_started"), None)
    archive(target / "result.json", {"cli": cli, "exit_code": process.returncode, "task_id": task_id, "elapsed": elapsed,
            "metrics": execution_metrics(rows), "events_sha256": digest(log), "state": records(store)})
    print(folder.name, name, (cli or {}).get("status"), (cli or {}).get("stop_reason"), elapsed, flush=True)
    return cli or {"task_id": task_id, "status": "cli_error"}


def execute(folder, case):
    folder.mkdir(parents=True)
    store = seed_case(folder / "project.sqlite3", case)
    first_steps = 28 if case == "county" else 125
    archive(folder / "baseline.json", records(store))
    archive(folder / "scenario.json", {"case": case, "goal": GOALS[case], "reply": REPLIES.get(case),
            "first_steps": first_steps, "source_sha256": digest(Path(__file__))})
    initial = run_stage(folder, "01-initial", store, ["start", GOALS[case], "--task-type", "conversation",
                                                     "--task-steps", str(first_steps)])
    if initial.get("stop_reason") == TASK_BUDGET and case == "county":
        run_stage(folder, "02-resume-budget", store, ["resume", initial["task_id"], "--extend-steps", "122"])
    elif case in REPLIES and initial["status"] in {"needs_input", "completed", "blocked"}:
        reply = ["resume", initial["task_id"], "--message", REPLIES[case]]
        if initial["status"] != "needs_input":
            reply += ["--task-type", "conversation"]
        run_stage(folder, "02-user-reply", store, reply)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    execute(args.output.resolve(), args.case)
