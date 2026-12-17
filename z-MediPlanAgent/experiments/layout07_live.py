"""Live model selects from fully synthetic alternatives. No proposed topology in the project state."""

import json
import sys
from functools import partial

from core.artifacts import validate_value
from core.store import Store
from core.workspace import ACCEPTANCE
from experiments.layout05_live import timed_cli
from experiments.layout05_scale import write
from experiments.layout07_cases import commission
from tools.design_brief import DESIGN_BRIEF
from tools.layout_tools import verify_current

ROOT = ACCEPTANCE / "layout07A-20261215"
REQUEST = (
    "基于已发布的 project r1 与 design_brief r1 完成单层综合门诊正式平面交付。不要改动项目和任务书。"
    "这是联合探索验收。先委派 layout，scope 使用 operation=explore 与 project_revision=1、brief_revision=1。"
    "读取 layout_options 的 comparison 看实测比较，委派 topology 用 design、brief_revision=1、"
    "require_geometry_ready=true 进行独立的组织判断并用 adopt_layout_option 采纳。候诊服务顺序固定，"
    "并未要求厅是唯一路径。比较普通就诊与含挂号取药全程 extended、组团、席位和交通后自行选案，说明取舍。"
    "用选中的原候选号及候选集版本委派 layout，scope 用 design 和三项正式来源版本，"
    "由其 realize_layout_option 落图，检查新 study、发布、测量。Lead 独立复测。只需几何和服务验证，"
    "不需要知识检索、GCN 或规范审查。只读必要字段，避免读取整个候选集。"
)


def start(folder, case):
    folder.mkdir(parents=True, exist_ok=False)
    db = folder / "project.sqlite3"
    store = Store(db)
    store.seed({"project": case["project"]})
    store.commit(
        "formal",
        key="design_brief",
        expected_revision=0,
        value=case["brief"],
        validate=partial(validate_value, "design_brief", DESIGN_BRIEF),
        dependencies=DESIGN_BRIEF.dependencies,
    )
    return store


def run(folder, message=REQUEST, tag="design"):
    store = start(folder, commission()) if tag == "design" else Store(folder / "project.sqlite3")
    args = [
        "--db",
        str(folder / "project.sqlite3"),
        "--events",
        "--local-research",
        "start",
        message,
        "--task-type",
        "plan_delivery",
        "--task-scope",
        json.dumps(dict(operation="design")),
        "--task-steps",
        "65",
    ]
    response = timed_cli(folder, tag, args)
    if response["status"] == "completed":
        state = store.read(["layout_options", "spatial_topology", "layout_study", "floor_layout"])
        write(folder / "state.json", state)
        write(folder / "measured.json", verify_current(store, dict(revision=state["floor_layout"][0])))


if __name__ == "__main__":
    run(ROOT / sys.argv[1], *sys.argv[2:])
