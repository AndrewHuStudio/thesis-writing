"""Frozen synthetic follow-ups. Real CLI, independent databases, no automated choice of a floor."""

import argparse
from hashlib import sha256
import json
import os
import subprocess
import sys
from time import perf_counter
from zipfile import ZipFile

from core.budget import usage
from core.store import Store
from experiments.performance_coordination import artifacts, events
from experiments.performance_run import INPUT, MODEL, OUT, ROOT, dump, load, save, worker


REPORT = "floor_review_report"
FLOOR = "floor_layout"


def read(text, *keys, steps=30):
    return text, "read_state", {"keys": list(keys)}, steps


def revise(text, restore=None, steps=85):
    scope = {"operation": "revise", "review": True}
    if restore:
        scope["restore_revision"] = restore
    return text, "ground_delivery", scope, steps


ROUNDS = {
    "02-area": read("仅查看本版功能组成、科室诊室数、房间和空间对象总数、任务书净面积、目标建筑面积及实际占地。"
                    "简述各自口径，暂不改图。", "design_brief", FLOOR),
    "03-routes": read("只分析医患、洁污流线。列出每类路径任务数、全部与对照数、医护穿候诊、"
                      "接触洁物的污物任务、医患共线，以及患者平均和最长室内行程。暂不改案。", REPORT),
    "04-revise": revise("请针对眼科诊区尝试一次局部改案，减少医护穿候诊和洁污接触，其他科室尽量不动。保留全科五间、"
                        "眼科四间、检验、药房和服务对象，不要整体重排。选案后复验，指出连带影响。", steps=100),
    "05-compare": "B-compare",
    "06-restore": "B-return",
    "07-reselect": "B-reselect",
    "08-limit": revise("锁定全科五间诊室的位置和数量，保留眼科四间、检验和药房。请在现行方案上再尝试一次局部调整，"
                       "优先减少后勤洁污接触。禁止整体重排，不能保证锁定条件就保留当前图并说明原因。调整后复验。", steps=100),
    "09-issues": read("仅解释当前遗留的穿候诊与洁污问题、原因和可做的调整，区分实测和推断。不要自动改图。", REPORT),
    "10-final": "B-final",
}
FOLLOW = {
    "B": ROUNDS,
    "F": {"02-local": revise("请在当前组织上只做一次针对审查反馈的局部改案，减少医护穿候诊和洁污接触。保留全部诊区、"
                             "急诊、医技、住院联系及服务对象，不整体重排。无可行局改就保留当前图。改后独立审查，说明代价。",
                             steps=100),
          "03-check": read("只读核对医患共线长度、穿候诊的医护路径数、与净物接触的污物路径数和患者平均室内行程，"
                           "说明口径和报告版本。不要改图。", REPORT)},
    "I": {"02-history": revise("保留概念场地假设和五间诊室。重新采用本项目初版，按原几何重新测量发布，独立复核。", 1),
          "03-check": read("只读确认当前平面与报告版本、患者平均和最长室内行程、总路径数、主服务台对照数，不改图。", REPORT)},
    "C": {"02-groups": read("只查现行报告，分诊区说出患者室内任务数、均程与最长路径及其编号，列出未评估项。", REPORT)},
}


def command(task, spec):
    if isinstance(spec, str):
        with ZipFile(INPUT) as z:
            source = next(r for r in json.loads(z.read("runs.json")) if r["name"] == spec)
        return ["resume", task, *source["input"]["action"][2:]]
    text, kind, scope, budget = spec
    return ["resume", task, "--message", text, "--task-type", kind, "--task-scope", dump(scope),
            "--task-steps", str(budget)]


def record(folder, args):
    folder.mkdir()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    save(folder/"run.json", dict(commit=commit, model=MODEL, action=args,
                                 input_sha256=sha256(dump(args[2:]).encode()).hexdigest()))


def interrupt_edit(db, folder, args):
    """Only used against the isolated B recovery project. Stop after a real candidate commit."""
    base = [sys.executable, "-B", "mediplan.py", "--db", str(db), "--env-file", os.environ["MP_CONFIG_FILE"], "--events"]
    start = perf_counter()
    stopped = False
    with (folder/"events.jsonl").open("xb") as log, (folder/"result.json").open("xb") as out, subprocess.Popen(
            base+args, cwd=ROOT, stdout=out, stderr=subprocess.PIPE,
            env=os.environ | {"LANGSMITH_TRACING": "false", "PYTHONUTF8": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
        for line in child.stderr:
            log.write(line)
            if not line.startswith(b"{"):
                continue
            event = json.loads(line)
            rec = event.get("receipt", {})
            if rec.get("ok") and rec["tool"] == "study_ground_floor":
                child.terminate()
                stopped = True
                break
    save(folder/"timing.json", dict(seconds=round(perf_counter()-start, 3), status="interrupted" if stopped
                                     else load(folder/"result.json")["status"]))
    if not stopped:
        return load(folder/"result.json")
    work = event["work_id"]
    before = artifacts(db)
    used = usage(Store(db).execution_record(work))
    resume = folder.with_name(folder.name+"-resume")
    record(resume, args[:2])
    result = worker(ROOT, db, resume, args[:2])
    after = artifacts(db)
    save(resume/"continuity.json", dict(task=args[1], work=work, before=before, after=after, spent=used,
                                       same_work=any(e.get("work_id") == work for e in events(resume))))
    assert result["task_id"] == args[1] and before.items() <= after.items()
    assert used["limit"] == result["budget"]["limit"] and used["used"] <= result["budget"]["used"]
    return result


def follow(group, key, recovery=False):
    if not group.isalnum() or (recovery and key != "B"):
        raise ValueError("Use a dedicated group and an existing synthetic fixture")
    root = OUT/group/key
    db = root/"project.sqlite3"
    start = next(p for p in (root/"extend", root/"resume", root/"design") if (p/"result.json").is_file())
    initial = load(start/"result.json")
    assert initial["status"] == "completed" and initial["model"] == MODEL
    if recovery:
        assert load(root/"recovery.json")["same_work"]
    rounds = {"edit": "B-revise", "compare": "B-compare"} if recovery else FOLLOW[key]
    for name, spec in rounds.items():
        args = command(initial["task_id"], spec)
        folder = root/name
        before = artifacts(db)
        if spec == "B-reselect" and "floor_layout@2" not in before:
            raise ValueError("No second floor to reselect")
        record(folder, args)
        answer = interrupt_edit(db, folder, args) if name == "edit" else worker(ROOT, db, folder, args)
        after = artifacts(db)
        save(folder/"history.json", dict(before=before, after=after))
        assert before.items() <= after.items() and answer["task_id"] == initial["task_id"]
        if "read_state" in args:
            assert before == after
        if answer["status"] not in ("completed", "blocked"):
            print(name, answer["status"], answer["stop_reason"])
            break
        if name == "04-revise" and "floor_layout@2" not in after:
            print("No revised floor for the historical comparison")
            break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group")
    parser.add_argument("key", choices=FOLLOW)
    parser.add_argument("--recovery", action="store_true")
    options = parser.parse_args()
    follow(options.group, options.key, options.recovery)
