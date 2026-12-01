import json
from pathlib import Path
import unittest
from unittest.mock import patch

from domain.brief_boundary import extract_design_boundary
from domain.inputs import boundary_from


RECT = ("可布置范围为东西向 12.0 m、南北向 16.0 m 的矩形，面积 192 m²。"
        "以西南角为原点，向东为 X 轴正向，向北为 Y 轴正向。"
        "入口中心固定在南边中点（6.0，0.0）。")


class BriefBoundaryTests(unittest.TestCase):
    def test_rectangle_and_fixed_entry_survive_handoff(self):
        result = extract_design_boundary(RECT)
        self.assertEqual(result["boundary"], [[0, 0], [12, 0], [12, 16], [0, 16], [0, 0]])
        self.assertEqual(result["entrance_edge"], 0)
        frame = boundary_from(result)
        self.assertEqual(frame["origin"], [6, 0])
        self.assertEqual(frame["summary"]["area_m2"], 192)

    def test_noncentral_entry_and_polygon(self):
        result = extract_design_boundary("建筑外轮廓顶点（米）：(10,20)、(22,20)、(20,36)、(10,36)。入口中心为(13,20)。")
        self.assertEqual(result["scope"], "建筑外轮廓")
        self.assertEqual(boundary_from(result)["origin"], [13, 20])
        self.assertEqual(result["boundary"][0], result["boundary"][-1])

    def test_scaled_coordinates_and_unspecified_entry(self):
        result = extract_design_boundary("建筑外轮廓顶点（毫米）：(0,0)、(12000,0)、(12000,16000)、(0,16000)。")
        self.assertEqual(result["area_m2"], 192)
        self.assertNotIn("entrance_point", result)
        self.assertTrue(boundary_from(result)["entrance_suggested"])

    def test_confirmed_draft_can_generate_without_manual_geometry(self):
        from run import run_request

        sample = (Path(__file__).resolve().parents[1] / "examples") / "l_shape.json"
        rooms = json.loads(sample.read_text(encoding="utf-8"))["program"]
        brief = RECT.replace("中点（6.0", "（5.0")
        with patch("run.api_config", return_value=("test", "test", "test")), patch(
            "integrations.ai.ask_json", return_value=rooms
        ) as model, patch("run.emit") as events:
            run_request("propose", {"boundary": None, "entrance_edge": -1}, brief, None, True)
            self.assertEqual(model.call_args.args[2]["boundary_summary"]["area_m2"], 192)
            draft = events.call_args.args[0]["draft"]
            self.assertEqual(draft["design_boundary"]["entrance_point"], [5, 0])
            run_request("run", {}, "", draft, False)
            report = events.call_args.args[0]["report"]
            self.assertEqual(report["boundary"]["origin"], [5, 0])
            self.assertEqual(report["layout"]["entry"], [5, 0])

    def test_explicit_rhino_boundary_keeps_priority_over_brief(self):
        from run import run_request

        sample = (Path(__file__).resolve().parents[1] / "examples") / "l_shape.json"
        manual = json.loads(sample.read_text(encoding="utf-8"))
        with patch("run.api_config", return_value=("test", "test", "test")), patch(
            "integrations.ai.ask_json", return_value=manual["program"]
        ) as model, patch("run.emit") as events:
            run_request("propose", manual, RECT, None, True)
            self.assertEqual(model.call_args.args[2]["boundary_summary"], boundary_from(manual)["summary"])
            self.assertNotIn("design_boundary", events.call_args.args[0]["draft"])

    def test_no_invented_footprint_or_entry(self):
        for brief in ("单元面积192平方米。", "候诊室为东西向12米、南北向16米的矩形。",
                      "场地红线为东西向12米、南北向16米的矩形。",
                      "设计范围内，候诊室为东西向12米、南北向16米的矩形。",
                      "建筑外轮廓顶点（米）：(0,0)、(4,4)、(0,4)、(4,0)。",
                      RECT.replace("192", "198"), RECT.replace("西南角", "东北角"),
                      RECT.replace("向东为 X 轴正向", "X轴向西"),
                      RECT.replace("6.0，0.0", "5.0，0.0"), RECT.replace("6.0，0.0", "6.0，2.0"),
                      RECT + "另一可布置范围为东西向10米、南北向8米的矩形。"):
            with self.subTest(brief=brief):
                self.assertNotIn("boundary", extract_design_boundary(brief))


if __name__ == "__main__":
    unittest.main()
