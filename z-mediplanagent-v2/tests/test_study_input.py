"""The local study starts from the commission. No original plans or project paths."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agents.layout.layout_engine.field import read_bound
from infrastructure.data import Denied


SAMPLE = """# 骨科设计任务书
本次拟设计的单层面积策划目标为160至220m²。
模拟设计委托，总计8个室内单元。
设置骨科诊室2间。
设置门诊入口厅1间。
设置候诊厅1间。
设置预留功能房2间。
设置护理观察室2间。
骨科每日32人次，首诊峰时4人次，其他峰时2人次，开诊8小时，每人次15分钟。
患者从门诊入口厅到候诊厅到骨科诊室。
模拟设计委托，K11为门诊患者接驳。
模拟设计委托，护理观察室各设一个短时观察位，合计两个。
模拟设计委托，预留功能房仅保留规模，未核实用途前不分配接诊能力。
模拟设计委托，保留一处约 27 m² 的药用植物景观，不计入室内面积。"""


class StudyInput(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "commission.json"
        self.site = dict(units="m", redline=[[0, 0], [30, 0], [30, 32], [0, 32]],
                         buildable=[[2, 2], [28, 2], [28, 30], [2, 30]],
                         entrances=[dict(id="K11", role="patient", point=[0, 7])])

    def prepare(self, text=SAMPLE, signature=None):
        from agents.analyst.study_input import prepare

        project = dict(commission=text, source_sha256=signature or sha256(text.encode()).hexdigest(),
                       layout_site=self.site)
        self.path.write_text(json.dumps(dict(project=project)), encoding="utf8")
        return prepare(self.path)

    def test_schedule_routes_and_dimensions_use_survey_and_counted_functions(self):
        data = self.prepare()
        self.assertEqual(data["site"], self.site)
        self.assertEqual((data["target_m2"], data["outdoor_goal_m2"]), (190, 27))
        brief, org = data["brief"], data["organization"]
        self.assertEqual(org["links"], [])
        problem, _ = read_bound(data["site"], brief, org)
        self.assertEqual(list(problem.rooms), list("12345678"))
        self.assertEqual(set(data["dimensions"]), set(problem.rooms))
        self.assertEqual(data["connectors"], ["3"])
        self.assertEqual(problem.entries[0]["room"], "3")
        self.assertEqual(problem.journeys["J1"]["stops"], ["3", "4", "1"])
        self.assertEqual(problem.waiting_services["4"], ["1", "2"])
        self.assertTrue(all(r["positions"] == 0 and r["access"] == ["staff"]
                            for r in brief["rooms"] if r["function"] == "预留功能房"))
        self.assertEqual(brief["audit"]["spatial_program"]["floor"]["observation_places"], 2)
        self.assertEqual(brief["basis"]["departments"][0]["daily"], 32)
        self.assertEqual(len(problem.outdoor), 1)

    def test_reordered_clauses_change_ids_but_not_service(self):
        text = SAMPLE.replace("设置骨科诊室2间。", "").replace("患者从", "设置骨科诊室2间。患者从")
        data = self.prepare(text)
        self.assertEqual(data["brief"]["journeys"][0]["stops"], ["1", "2", "7"])
        self.assertEqual(data["organization"]["waiting_services"], [dict(room="2", serves=["7", "8"])])

    def test_assigns_arrivals_and_does_not_use_waiting_for_staff_or_day_care(self):
        text = SAMPLE.replace("总计8", "总计10") + """
设置日间照护入口厅1间。设置康复训练室1间。
模拟设计委托，D1为日间照护接驳。
模拟设计委托，让日间照护人群到康复训练区时不必穿过普通候诊。
患者从日间照护入口厅到康复训练室。医护从骨科诊室到护理观察室。"""
        self.site["entrances"].append(dict(id="D1", point=[20, 32], role="patient"))
        data = self.prepare(text)
        problem, _ = read_bound(data["site"], data["brief"], data["organization"])
        self.assertEqual(problem.journey_routes["J2"]["entrance"], "D1")
        self.assertEqual(problem.journey_routes["J2"]["avoid"], {"4"})
        self.assertEqual(problem.journey_routes["J3"]["avoid"], {"4"})

    def test_refuses_inconsistent_room_count_or_source(self):
        with self.assertRaisesRegex(ValueError, "indoor_count"):
            self.prepare(SAMPLE.replace("总计8", "总计9"))
        with self.assertRaisesRegex(Denied, "source_changed"):
            self.prepare(signature="0" * 64)
