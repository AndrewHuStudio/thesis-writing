"""Verify the reference plan, its declared scale and the two generated alternatives."""

import json
import math
from pathlib import Path
from unittest import TestCase

from domain.inputs import boundary_from, validate_program
from integrations.resources import read_vocabulary
from orchestration.workflow import execute, result_from


BACKEND = Path(__file__).resolve().parents[1]
CASE = BACKEND / "examples" / "jiaxing_nuclear_medicine.json"


class JiaxingExampleTests(TestCase):
    def setUp(self):
        self.case = json.loads(CASE.read_text(encoding="utf-8"))
        self.vocab = read_vocabulary()
        self.program = validate_program(self.case["program"], self.vocab["types"])

    def test_brief_matches_annotated_spaces_and_explicit_door_openings(self):
        annotation = BACKEND.parents[1] / self.case["source_annotation"]
        source = json.loads(annotation.read_text(encoding="utf-8"))
        spaces = {space["id"]: space for space in source["spaces"]}
        rooms = self.program["rooms"]
        self.assertEqual({room["id"] for room in rooms},
                         {"S025", "S026", "S215", "S216", "S217", "S218", "S219", "S220"})
        for room in rooms:
            ref = spaces[room["id"]]
            self.assertEqual((room["name"], room["type"]), (ref["name"], ref["type"]))
            target = 16 * ref["area_ratio"] / spaces["S025"]["area_ratio"]
            self.assertEqual(room["min_area_m2"], math.floor(2 * target * 0.97) / 2)
            self.assertEqual(room["max_area_m2"], math.ceil(2 * target * 1.03) / 2)
        relations = {r["id"]: r for r in source["relations"]}
        for category, ids in [("required_connections", [("R289", "P205"), ("R290", "P206"), ("R334", "P281")]),
                              ("optional_connections", [("R335", "P282"), ("R339", "P286")])]:
            pairs = set()
            for relation_id, opening_id in ids:
                ref = relations[relation_id]
                self.assertEqual(ref["type"], "access")
                self.assertIn((opening_id, "door"), [(o["id"], o["kind"]) for o in ref["openings"]])
                pairs.add(tuple(sorted((ref["source"], ref["target"]))))
            self.assertEqual(set(map(tuple, self.program[category])), pairs)
        self.assertEqual(self.program["forbidden_connections"], [])

    def test_each_alternative_has_real_doors_and_uses_the_same_waiting_room_scenario(self):
        report = result_from(execute({"boundary": boundary_from(self.case), "program": self.program,
                                      "compare_schemes": self.case["compare_schemes"]},
                                     self.vocab, None, confirmed=True, emit=lambda event: None))
        self.assertEqual(report["program"]["case_name"], self.case["program"]["case_name"])
        self.assertEqual(report["program"]["assumptions"], self.case["program"]["assumptions"])
        first, second = report["schemes"]
        self.assertNotEqual(first["layout"]["rooms"], second["layout"]["rooms"])
        self.assertEqual(first["evaluation"]["simulation"]["arrivals_s"], second["evaluation"]["simulation"]["arrivals_s"])
        for scheme in (first, second):
            evaluation = scheme["evaluation"]
            self.assertEqual(scheme["status"], "completed")
            self.assertEqual(set(scheme["layout"]["rooms"]), {r["id"] for r in self.program["rooms"]})
            self.assertEqual(evaluation["unreachable_rooms"], [])
            doors = {tuple(sorted(d["pair"])) for d in scheme["layout"]["doors"]}
            self.assertTrue(set(map(tuple, self.program["required_connections"])) <= doors)
            self.assertEqual(evaluation["patient_route"]["endpoints"], ["@entry", "S219"])
            self.assertEqual(evaluation["staff_route"]["endpoints"], ["S218", "S217"])
            sim = evaluation["simulation"]
            self.assertEqual((sim["holding"], sim["destination"], len(sim["tracks"])), ("特殊候诊", "S219", 12))
