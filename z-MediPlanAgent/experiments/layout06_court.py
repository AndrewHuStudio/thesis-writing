"""A second real commission after observing the T1 handoff. Same frozen tools/model, new site."""

from argparse import ArgumentParser
from pathlib import Path
import json
from hashlib import sha256
from zipfile import ZipFile

from core.store import Store
from mediplan import main as cli
from experiments.layout05_scale import write
from experiments.layout05_live import timed_cli
from experiments.layout06_live import commission, run
from experiments.layout06_cases import matrix
from tools.layout_geometry.audit import fingerprint


def inputs():
    data = commission()
    project = matrix()["T2"]["project"]
    del project["layout_site"]["entrance_anchors"][0]["id"]
    data["site"] = {"project": project}
    original = data["design"]["message"]
    task = original.replace(
        "50×26米共1300㎡，可建上限992㎡，两块可建区仅由北侧窄段连接",
        "54×32米共1728㎡，四边各退1米后的可建范围1560㎡，中部保留12×20米固定庭院，建筑基底上限1320㎡",
    )
    task += (
        " 本次试验的交付口径请逐字传达给子任务。Analyst 只在 rooms 填确认的数量净面积，"
        "服务及场地硬条件保留在项目结构化记录并在 summary 引用原意，同时描述需要实测的全程往返。"
        "没有另外的文字要求。requirements 只能填唯一独立核对句‘按本版房间表逐项核对数量和单间净面积。’"
        "（ID inventory，kind other，全八种房间 ID）；不要额外填要求或关系、不要作知识检索。"
        "Topology 自主决定功能组织，请用 publish_access_network 精简发布，保留服务区，避免过长输出。"
        "Layout 比较可用候选，调用时指定 schedule_requirements 为 inventory。"
        "各角色以简短回执交接，一次一个工具，Lead 必须复测包括完整12条就诊往返、分厅席位及试摆。"
    )
    data["design"]["message"] = task
    data["revise"]["message"] += " 沿用原分组、项目硬条件与唯一清单核对句，保持短回执。"
    return data


def frozen_version():
    root = Path(__file__).resolve().parents[1]
    with ZipFile(root / "../docs/layout/layout06/evidence.zip") as archive:
        manifest = json.loads(archive.read("site06.json"))
    modified = [
        name
        for name, digest in manifest["files"].items()
        if sha256((root / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest
        and sha256((root / name).read_bytes()).hexdigest() != digest
    ]
    if modified:
        raise ValueError(f"Implementation differs from the archived experiment: {modified}")
    return manifest["sha256"]


def start(folder):
    version = frozen_version()
    folder.mkdir(parents=True, exist_ok=False)
    db = folder / "project.sqlite3"
    data = inputs()
    write(folder / "input.json", data)
    write(folder / "site.json", data["site"])
    write(folder / "freeze.json", dict(input_sha256=fingerprint(data), source=version))
    if cli(["--db", str(db), "seed", str(folder / "site.json")]):
        raise RuntimeError("Site seed")
    spec = data["design"]
    args = [
        "--db",
        str(db),
        "--local-research",
        "--events",
        "--trace",
        "start",
        spec["message"],
        "--task-type",
        "plan_delivery",
        "--task-scope",
        json.dumps(spec["scope"], ensure_ascii=False),
        "--task-steps",
        "140",
    ]
    result = timed_cli(folder, "design", args)
    if result["status"] == "completed":
        write(
            folder / "design.state.json",
            Store(db).describe(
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
        run(folder, "revise", "revise")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    start(parser.parse_args().directory)
