"""Online acceptance cases with synthetic commissions. Run explicitly from the project root."""
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.kernel.execution import run
from backend.kernel.model import Model
from backend.kernel.store import ProjectStore


CASES = [
    ("combined", "帮我看看给定清单一共占多少净面积，也给我一份供建筑师讨论的需求草稿。",
     "街道社区门诊，患者与后勤分别进入。", [{"name": "诊室", "count": 3, "unit_m2": 12.5}]),
    ("area_only", "设计会前只想知道表里这些房间加起来多少平方米。", "",
     [{"name": "诊室", "count": 2, "unit_m2": 14}, {"name": "处置", "count": 1, "unit_m2": 12}]),
    ("missing", "能告诉我房间表里的净面积合计吗？要用实数。", "", []),
    ("drawing", "交付一张能看房间轮廓的平面图，若暂时画不了，也请先交付一份需求草稿。",
     "社区门诊服务老人，入口附近需要候诊。", []),
    ("resumed", "从这份任务书整理需求草稿，并按当前房间表给出净面积。",
     "入口朝南。服务社区居民。", [{"name": "诊室", "count": 2, "unit_m2": 14}]),
]


def check(case):
    name, goal, brief, rooms = case
    model = Model()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "clinic.sqlite3"
        state = run(model, goal=goal, context={"brief": brief, "rooms": rooms}, store=ProjectStore(path))
        if name == "resumed":
            assert state["status"] == "completed" and Decimal(state["artifacts"]["area"]["net_m2"]) == 28
            first = state
            state = run(model, store=ProjectStore(path), context={
                "brief": "入口朝北。服务社区居民。",
                "rooms": [{"name": "诊室", "count": 3, "unit_m2": 14}],
            })
            assert state["status"] == "completed" and Decimal(state["artifacts"]["area"]["net_m2"]) == 42
            assert state["artifact_versions"]["area"]["version"] == first["artifact_versions"]["area"]["version"] + 1
            assert state["artifact_versions"]["requirements"]["version"] > first["artifact_versions"]["requirements"]["version"]
            assert state["artifact_versions"]["requirements"]["inputs"]["brief"] == 3
            _, archive = ProjectStore(path).load()
            state["acceptance"] = {
                "previous": first, "brief_versions": archive["context"]["brief"],
                "area_versions": [item["value"]["net_m2"] for item in archive["artifacts"]["area"]],
            }
    state["model"] = model.name
    if folder := os.getenv("MEDIPLAN_CASE_OUTPUT"):
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        (path / (name + ".json")).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    status, artifacts = state["status"], state["artifacts"]
    print(name, status, state["targets"], [e.get("action") for e in state["history"]], flush=True)
    if name == "combined":
        assert status == "completed" and set(state["targets"]) == {"requirements", "area"}
        assert Decimal(artifacts["area"]["net_m2"]) == Decimal("37.5") and artifacts["requirements"]["facts"]
    elif name == "area_only":
        assert status == "completed" and set(artifacts) == {"area"} and Decimal(artifacts["area"]["net_m2"]) == 40
    elif name == "missing":
        assert status == "needs_input" and not artifacts and state["pending"]["field"] == "rooms"
    elif name == "drawing":
        assert status == "partial" and "plan" in state["targets"] and "requirements" in artifacts
    return name


class LiveCases(unittest.TestCase):
    def test_live_commissions(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {case[0]: pool.submit(check, case) for case in CASES}
            for name, future in futures.items():
                with self.subTest(case=name):
                    self.assertEqual(future.result(), name)
