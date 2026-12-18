"""Actual CLI, one clean project per commission. No topology, brief or tool substitution."""

import json
import sys
from core.store import Store
from core.model import ApiyiModel
from core.observability import settings
from experiments.layout05_live import timed_cli
from experiments.layout05_scale import write
from tools.layout_tools import verify_current
from . import ROOT
from .cases import job


def run(label, tag):
    folder = ROOT / tag
    folder.mkdir(parents=True, exist_ok=False)
    case = job(label)
    db = folder / "project.sqlite3"
    store = Store(db)
    project = case["project"]
    project["joint_program"]["hall_minima"] = {
        r["hall"]: r["minimum_seats"] for r in project.pop("waiting_units")
    }
    store.seed({"project": project})
    rooms = [
        dict(name=r["name"], count=r["count"]["value"], unit_net_m2=r["unit_net_m2"]["value"])
        for r in case["brief"]["rooms"]
    ]
    listing = "、".join(
        f'{r["id"]} {r["name"]} {r["count"]["value"]}×{r["unit_net_m2"]["value"]}'
        for r in case["brief"]["rooms"]
    )
    message = (
        "综合门诊单层后端实测，仅提供 project r1。请 Lead 委派 Analyst 形成正式任务书，Topology 独立比较、决策，"
        "Layout 联合探索与落图，交付后 Lead 必须调用 measure_floor_layout 独立复测。"
        "用户确认全部房间 ID 名称 数量×单间净面积㎡为 " + listing + "。"
        "请保留英文ID，场地见 project，数量和面积仅记入清单，无附加文字条件，不核总建面。"
        "候诊厅最低席位见 joint_program.hall_minima。只做几何和路径交付，不需检索、GCN 和法规审查。"
        "请使用项目联合探索工具。Layout 的 explore 任务须有 project_revision 和 brief_revision，"
        "候选交给 Topology 用 adopt_layout_option 采纳，再由 Layout 用 realize_layout_option 实现，检查、发布和复测。"
        "简短汇报关键距离、席位和未核项目，不读整份几何数组。"
    )
    options = dict(operation="design", confirmed_rooms=rooms)
    model = ApiyiModel.from_agent_config(settings())
    write(
        folder / "commission.json",
        dict(
            project=project,
            message=message,
            scope=options,
            model=model.name,
            limit=model.max_output_tokens,
            provider=model.provider,
        ),
    )
    args = [
        "--db",
        str(db),
        "--events",
        "--local-research",
        "start",
        message,
        "--task-type",
        "plan_delivery",
        "--task-scope",
        json.dumps(options, ensure_ascii=False),
        "--task-steps",
        "130",
    ]
    result = timed_cli(folder, "joint", args)
    state = store.describe(
        ["design_brief", "spatial_topology", "layout_options", "layout_study", "floor_layout"]
    )
    write(folder / "state.json", state)
    if state["floor_layout"][0] and not state["floor_layout"][2]:
        write(
            folder / "script_recheck.json", verify_current(store, dict(revision=state["floor_layout"][0]))
        )
    print(result["status"], result["stop_reason"], {k: v[0] for k, v in state.items()})


if __name__ == "__main__":
    run(*sys.argv[1:])
