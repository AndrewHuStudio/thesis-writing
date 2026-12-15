"""Frozen synthetic commissions. Only seed site data. Use the real CLI and its original checkpointer."""

from argparse import ArgumentParser
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from time import perf_counter
from threading import get_ident
import json
import sys

from core.model import ApiyiModel
from core.store import Store
from mediplan import main as cli
from experiments.layout05_scale import write

PROGRAMS = {
    10: (46, 17, 3, 2, 2, 15, "普通诊室", 4, 18),
    20: (59, 25.16, 10, 3, 4, 16, "候诊厅", 1, 30),
    35: (82, 30.88, 19, 6, 7, 17, "库房", 7, 15),
}


def commission(total):
    from experiments.layout05_cases import site

    w, d, count, storage, offices, unit, changed, new_count, new_area = PROGRAMS[total]
    project = site(w, d)
    del project["layout_site"]["entrance_anchors"][0]["id"]
    rooms = [
        dict(name=name, count=n, unit_net_m2=area)
        for name, n, area in [
            ("普通诊室", count, 18),
            ("候诊厅", 1, 36),
            ("库房", storage, 15),
            ("办公室", offices, unit),
        ]
    ]
    scope = dict(operation="design", confirmed_rooms=rooms)
    details = "，".join(f"{r['name']}{r['count']}间每间{r['unit_net_m2']}平方米" for r in rooms)
    common = (
        "仅交付该范围的单层示意方案。场地和最低席位由项目结构化条件负责。"
        "数量和净面积只在任务书房间字段记录，本次没有额外文字硬条件、总建面或法规审查任务。"
        "请自主设计并核验。无需案例检索、知识检索或模型预测。"
    )
    task = (
        f"请为社区全科门诊完成需求分析、正式任务书、可生成拓扑、平面和测量交付。用户确认仅需{details}。"
        f"红线为{w}×{d}米，确认面积{round(w*d,4)}平方米，退线后可建{w-2}×{round(d-2,4)}米，"
        f"面积上限{round((w-2)*(d-2),4)}平方米。西侧一个入口，场地以 project 的本地米制条件为准。"
        "建议由设计补充一处入口过渡空间和一条东西向主廊，房间均直接开向主廊。"
        "建议患者从入口先候诊再到诊最后原路离开，给出入口到候诊和每间诊室的路径，诊室家具试摆、候诊至少4席。"
        "除上述房间清单和项目条件外，组织方式由设计团队决定。" + common
    )
    change = (
        f"在同一任务上正式修订并交付平面和测量。用户确认把{changed}改为{new_count}间，每间净面积{new_area}平方米。"
        "其余原有房间、场地与座位要求均不变。保留不变的空间和通行关系标识。" + common
    )
    revision = dict(
        operation="revise", confirmed_rooms=[dict(name=changed, count=new_count, unit_net_m2=new_area)]
    )
    return dict(
        site=dict(project=project),
        design=dict(message=task, scope=scope),
        revise=dict(message=change, scope=revision),
    )


def timed_cli(folder, tag, args):
    metrics = []
    starts = {}

    def begin(code, *_):
        starts[get_ident()] = perf_counter()

    def end(code, *_):
        if code is ApiyiModel.complete.__code__ and get_ident() in starts:
            metrics.append(perf_counter() - starts.pop(get_ident()))

    watch = sys.monitoring
    ident = watch.PROFILER_ID
    watch.use_tool_id(ident, "Layout05 CLI timing")
    events = watch.events
    for event, callback in [(events.PY_START, begin), (events.PY_RETURN, end)]:
        watch.register_callback(ident, event, callback)
    watch.set_local_events(ident, ApiyiModel.complete.__code__, events.PY_START | events.PY_RETURN)
    # UNWIND cannot be enabled locally. Match successful returns to model_finished.
    started = perf_counter()
    write(folder / (tag + ".args.json"), args)
    try:
        with (folder / (tag + ".out")).open("x", encoding="utf8") as output, (
            folder / (tag + ".events")
        ).open("x", encoding="utf8") as log, redirect_stdout(output), redirect_stderr(log):
            exit_code = cli(args)
    finally:
        watch.set_local_events(ident, ApiyiModel.complete.__code__, 0)
        watch.free_tool_id(ident)
        write(
            folder / (tag + ".time.json"),
            dict(seconds=perf_counter() - started, completed_model_seconds=metrics),
        )
    if exit_code not in (0, 1):
        raise RuntimeError(f"CLI exit {exit_code}, see {folder}/{tag}.events")
    receipt = json.loads((folder / (tag + ".out")).read_text("utf8"))
    print(tag, receipt["status"], receipt["budget"], len(metrics), flush=True)
    return receipt


def run(folder, n):
    folder.mkdir(parents=True, exist_ok=False)
    inputs = commission(n)
    write(folder / "input.json", inputs)
    write(folder / "site.json", inputs["site"])
    db = folder / "project.sqlite3"
    base = ["--db", str(db)]
    if cli([*base, "seed", str(folder / "site.json")]):
        raise RuntimeError("Site seed failed")
    base.extend(["--local-research", "--events", "--trace"])
    task = None
    for name in ("design", "revise"):
        spec = inputs[name]
        command = ["resume", task, "--message", spec["message"]] if task else ["start", spec["message"]]
        args = [
            *base,
            *command,
            "--task-type",
            "plan_delivery",
            "--task-scope",
            json.dumps(spec["scope"], ensure_ascii=False),
            "--task-steps",
            "120",
        ]
        result = timed_cli(folder, name, args)
        task = result["task_id"]
        if result.get("stop_reason") == "task_budget":
            result = timed_cli(folder, name + "-extend", [*base, "resume", task, "--extend-steps", "60"])
        if result["status"] != "completed":
            break
        store = Store(db)
        write(
            folder / (name + ".state.json"),
            store.describe(
                [
                    "project",
                    "design_brief",
                    "spatial_topology",
                    "layout_study",
                    "floor_layout",
                    "design_issues",
                ]
            ),
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("size", type=int, choices=PROGRAMS)
    args = parser.parse_args()
    run(args.directory, args.size)
