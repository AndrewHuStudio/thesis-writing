"""Exercise room-specific brief areas through the production layout model."""
import unittest
from unittest.mock import patch

from domain.inputs import boundary_from, validate_program
from integrations.models import infer
from integrations.resources import read_vocabulary
from orchestration.generation_request import generation_input
from orchestration.workflow import execute, result_from
from tools.program_draft import draft_program


class BriefAreaTests(unittest.TestCase):
    def test_only_named_room_receives_its_area_requirement(self):
        vocabulary = read_vocabulary()
        boundary = boundary_from({"boundary": [[0, 0], [22.5, 0], [22.5, 20], [0, 20], [0, 0]]})
        for area in (12, 18):
            rooms = [{"id": name, "name": name, "type": "consultation",
                      "min_area_m2": target, "max_area_m2": target}
                     for name, target in (("second", 15), ("first", area))]
            program = validate_program({"rooms": rooms, "door_width_m": 1.2, "corridor_width_m": 2.5},
                                       vocabulary["types"])
            boxes = infer(boundary, program, vocabulary, access_scores=[])["layout_boxes_local_m"]
            for room_id, expected in (("first", area), ("second", 15)):
                self.assertAlmostEqual(boxes[room_id][2] * boxes[room_id][3], expected, places=4)

    def test_missing_and_partial_areas_survive_geometry_and_review(self):
        vocab = read_vocabulary()
        rooms = [dict(id=rid, name=rid, type="consultation", **bounds) for rid, bounds in
                 (("unknown", {}), ("lower", {"min_area_m2": 12}), ("upper", {"max_area_m2": 8}),
                  ("target", {"target_net_m2": 15}))]
        program = dict(rooms=rooms, door_width_m=1.2, corridor_width_m=2.5)
        state = generation_input({"boundary": [[0, 0], [22.5, 0], [22.5, 20], [0, 20], [0, 0]]}, program, vocab)
        report = result_from(execute(state, vocab, None, confirmed=True, emit=lambda event: None))
        self.assertEqual(report["status"], "completed", report["attempts"])
        first = report["prediction"]
        self.assertNotIn("unknown", first["brief_area_ranges_m2"])
        self.assertEqual(first["brief_area_ranges_m2"]["lower"], [12, None])
        self.assertEqual(first["brief_area_ranges_m2"]["upper"], [None, 8])
        self.assertIsNone(report["program"]["rooms"][0]["min_area_m2"])
        boxes = first["layout_boxes_local_m"]
        self.assertGreater(boxes["unknown"][2] * boxes["unknown"][3], 0)
        self.assertAlmostEqual(boxes["target"][2] * boxes["target"][3], 15, places=4)
        final = {r["id"]: r["area_m2"] for r in report["evaluation"]["rooms"]}
        self.assertGreaterEqual(final["lower"], 12)
        self.assertLessEqual(final["upper"], 8)
        self.assertAlmostEqual(final["target"], 15)

    def test_boundary_alone_cannot_supply_room_area_requirements(self):
        vocab = read_vocabulary()
        rooms = [dict(id=rid, name=rid, type="consultation", min_area_m2=12, max_area_m2=18)
                 for rid in ("A", "B")]
        with patch("integrations.ai.ask_json", return_value=dict(rooms=rooms, door_width_m=1, corridor_width_m=2)):
            program = draft_program(None, {"area_m2": 450}, "", vocab)
        self.assertTrue(all(room["min_area_m2"] is None and room["max_area_m2"] is None
                            for room in program["rooms"]))
