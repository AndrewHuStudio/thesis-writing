"""Check what the coordinator can observe and when its handoff can execute."""

import unittest
from unittest.mock import patch

from agents.boundary_plan import plan_boundary, read_handoff
from domain.inputs import DesignError


class BoundaryPlanTests(unittest.TestCase):
    def test_reads_verified_geometry_before_delegating(self):
        source = {"boundary": [[0, 0], [8, 0], [6, 4], [0, 4], [0, 0]],
                  "space_count": 0, "has_program": False, "has_brief": True, "missing_dimensions": [],
                  "message": "生成建筑平面", "brief": "私有原文"}
        chunks = []

        def model(config, instruction, data, publish, *, reader):
            self.assertEqual(data["boundary"]["area_m2"], 28)
            self.assertEqual(data["boundary"]["edge_lengths_m"], [8, 4.47, 6, 4])
            self.assertTrue(data["has_brief"])
            self.assertNotIn("私有原文", str(data))
            self.assertNotIn("boundary_coordinates", data)
            return reader(iter(["pro", "pose\r\n这块边界一侧收窄。", "我先请需求分析智能体整理任务书里的房间。"]), publish)

        with patch("agents.boundary_plan.stream_chat", side_effect=model):
            result = plan_boundary(None, source, chunks.append)
        self.assertEqual(result["action"], "propose")
        self.assertEqual(chunks, ["这块边界一侧收窄。", "我先请需求分析智能体整理任务书里的房间。"])
        self.assertEqual(result["message"], "".join(chunks))

    def test_never_dispatches_on_invalid_route_or_interrupted_answer(self):
        with self.assertRaises(DesignError):
            read_handoff(iter(["generate\n开始排布。"]), self.fail, "propose")

        def interrupted():
            yield "propose\n先核对这块边界。"
            raise DesignError("连接中断")

        visible = []
        with self.assertRaises(DesignError):
            read_handoff(interrupted(), visible.append, "propose")
        self.assertEqual(visible, ["先核对这块边界。"])

    def test_routes_existing_rooms_and_missing_dimensions(self):
        source = {"boundary": [[0, 0], [6, 0], [6, 5], [0, 0]], "has_program": True,
                  "space_count": 4, "message": "生成建筑平面", "has_brief": False}
        for missing, expected in [([], "generate"), (["门宽"], "review")]:
            with self.subTest(missing=missing), patch("agents.boundary_plan.stream_chat") as model:
                model.side_effect = lambda config, prompt, data, publish, *, reader: reader(
                    iter([expected + "\n我先核对空间与边界。"]), publish)
                self.assertEqual(plan_boundary(None, dict(source, missing_dimensions=missing),
                                               lambda _: None)["action"], expected)
