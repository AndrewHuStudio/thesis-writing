"""Run from a blank Store. The experiment never imports an earlier floor or prescribes a repair."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor

from core.store import Store
from core.workspace import ACCEPTANCE
from experiments.coordination.run import execute
from experiments.spatial.sites import frozen
from layout_engine.validation import fingerprint
from tools.group_brief import PROJECT

DATA = ACCEPTANCE / "whole-1222"


def project(k):
    return frozen(k) | {"spatial": True, "whole_design": True}


def run(label, k):
    folder = DATA / label
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (k + ".sqlite3")
    if path.exists():
        raise FileExistsError(path)
    p = project(k)
    goal = (
        "请独立设计这座门诊首层并交付一份实测选案。以已给场地和冻结任务书为准。"
        "保持房间、面积、候诊座位、既定入口服务和全部行程，使用冻结 MediGraph 预测辅助判断。"
        "兼顾整体形态、大厅活动和服务界面、组团围合、公共与工作流线，实测室内路径。"
        "自主选择推敲尺度和修改时机，核对收益、代价和未解决问题。"
    )
    Store(path).seed({PROJECT: p})
    (folder / (k + ".input")).write_text(json.dumps({"sha": fingerprint(frozen(k)), "budget": 64}), "utf8")
    execute(k, label, folder, goal)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda k: run(sys.argv[1], k), sys.argv[2] if len(sys.argv) > 2 else "LMS"))
