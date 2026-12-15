"""Actual CLI. Only the site and service specifications are seeded into a new database."""

from argparse import ArgumentParser
from pathlib import Path
import json

from core.store import Store
from mediplan import main as cli
from experiments.layout05_live import timed_cli
from experiments.layout05_scale import write
from experiments.layout06_cases import matrix, POLICY


def commission():
    inputs = matrix()["T1"]
    project = inputs["project"]
    del project["layout_site"]["entrance_anchors"][0]["id"]
    rows = inputs["brief"]["rooms"]
    rooms = [
        dict(name=r["name"], count=r["count"]["value"], unit_net_m2=r["unit_net_m2"]["value"]) for r in rows
    ]
    programme = "，".join(
        f"{r['name']}（房间ID {src['id']}）{r['count']}间各{r['unit_net_m2']}㎡"
        for r, src in zip(rooms, rows)
    )
    design = (
        "请从需求分析到正式任务书、空间组织、平面比选和实测，交付一层社区门诊示意方案。"
        "红线50×26米共1300㎡，可建上限992㎡，两块可建区仅由北侧窄段连接，西侧一个入口。实际边界和入口接近点见项目米制资料。"
        "用户仅确认以下房间及数量与单间净面积，请保留给定的 ID、名称和全科、专科两组。" + programme + "。"
        "两区分别候诊，各至少4席。患者从西入口先到所属候诊，再到本区任一诊室，最后返回原入口。候诊可供本区通行。诊室、库房、办公室不得借道。"
        "服务范围、禁穿实例和最低席位由 project 的结构化条件给出，请实测逐室路径、席位和诊室家具。其余均由设计团队自主决定。"
        "清单数量和单间面积只按房间字段，不另增文字硬条件。不需要总建面、法规审查、检索和预测。"
    )
    change = (
        "请在同一任务上正式修订并重新交付。全科诊室 clinicA 由6间增加至7间，每间仍18㎡，新增诊室同样只作终点。"
        "其余房间、服务范围、项目条件和名称不变。保留原有实例 ID。请再比较可行的组织和候诊往返，复测后交付。"
    )
    return dict(
        site={"project": project},
        design=dict(scope=dict(operation="design", confirmed_rooms=rooms), message=design),
        revise=dict(
            scope=dict(operation="revise", confirmed_rooms=[dict(name="全科诊室", count=7, unit_net_m2=18)]),
            message=change,
        ),
    )


def run(path, tag, phase, guidance="", extra=0):
    initial = tag == "design"
    db = path / "project.sqlite3"
    if initial:
        path.mkdir(parents=True, exist_ok=False)
        inputs = commission()
        write(path / "input.json", inputs)
        write(path / "site.json", inputs["site"])
        if cli(["--db", str(db), "seed", str(path / "site.json")]):
            raise RuntimeError("site seed")
    data = json.loads((path / "input.json").read_text(encoding="utf8"))
    spec = data[phase]
    args = ["--db", str(db), "--local-research", "--events", "--trace"]
    if initial:
        args += ["start", spec["message"]]
    else:
        root = json.loads((path / "design.out").read_text("utf8"))
        args += ["resume", root["task_id"]]
        if guidance or not extra:
            args += ["--message", guidance or spec["message"]]
    if extra:
        args += ["--extend-steps", str(extra)]
    else:
        args += [
            "--task-type",
            "plan_delivery",
            "--task-scope",
            json.dumps(spec["scope"], ensure_ascii=False),
            "--task-steps",
            str(POLICY["live_steps"]),
        ]
    result = timed_cli(path, tag, args)
    if result["status"] == "completed":
        state = Store(db).describe(
            ["project", "design_brief", "spatial_topology", "layout_study", "floor_layout", "design_issues"]
        )
        write(path / (phase + ".state.json"), state)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    options = parser.parse_args()
    for phase in ("design", "revise"):
        receipt = run(options.directory, phase, phase)
        if receipt.get("stop_reason") == "task_budget":
            receipt = run(options.directory, phase + "-extend", phase, extra=POLICY["extension"])
        if receipt["status"] != "completed":
            break
