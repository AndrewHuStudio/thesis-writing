"""Candidate selection and simulation regressions using the production review pipeline."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from domain.patient_flow import simulate
from tests.test_backend import evaluation_fixture, sample
from orchestration.workflow import execute, result_from


class ComparisonTests(TestCase):
    def test_shared_scenario_and_distinct_audited_geometry(self):
        boundary, program, vocab = sample()
        report = result_from(execute({"boundary": boundary, "program": program, "compare_schemes": True},
                                     vocab, None, confirmed=True, emit=lambda event: None))
        first, second = report["schemes"]
        self.assertNotEqual(first["layout"]["rooms"], second["layout"]["rooms"])
        self.assertEqual(report["layout"], first["layout"])
        self.assertEqual(first["evaluation"]["simulation"]["arrivals_s"], second["evaluation"]["simulation"]["arrivals_s"])
        for scheme in report["schemes"]:
            review = scheme["evaluation"]
            self.assertTrue(all(check["passed"] for check in review["connection_checks"]))
            sim = review["simulation"]
            self.assertEqual(len(sim["tracks"]), len(sim["arrivals_s"]))
            self.assertEqual(sim["tracks"][0][0]["from"], scheme["layout"]["entry"])
            self.assertGreater(sim["peak_queue"], 0)
            for arrival, track in zip(sim["arrivals_s"], sim["tracks"]):
                self.assertEqual(track[0]["t0"], arrival)
                self.assertEqual(track[-1]["state"], "service")
                for left, right in zip(track, track[1:]):
                    self.assertEqual(left["t1"], right["t0"])
                    self.assertEqual(left["to"], right["from"])

    def test_duplicate_and_failed_candidates_do_not_replace_a_valid_plan(self):
        boundary, program, vocab = sample()
        layout, _ = evaluation_fixture()
        audit = {"passed": True, "connection_checks": [], "realized_connections": []}
        with patch("agents.topology.infer", return_value={"access_scores": []}), patch("agents.generation.generate_layout", return_value=layout), \
             patch("agents.generation.audit", side_effect=[audit, audit, {"passed": False, "issues": []}, audit]), \
             patch("agents.evaluation.evaluate", return_value={"room_count": 3, "unreachable_rooms": [], "patient_route": {},
                                                      "staff_route": {}}), \
             patch("agents.evaluation.simulate", return_value={"status": "not_evaluated"}):
            state = execute({"boundary": boundary, "program": program, "compare_schemes": True},
                            vocab, None, confirmed=True, emit=lambda event: None)
        self.assertEqual(len(state["schemes"]), 1)
        self.assertEqual(state["layout"], layout)

    def test_waiting_area_uses_room_geometry_and_congestion_needs_a_delay(self):
        layout, program = evaluation_fixture()
        program["rooms"][2]["name"] = "候诊区"
        sim = simulate(program, layout)
        self.assertEqual(sim["holding"], "候诊区")
        self.assertTrue(any(step["state"] == "waiting" and tuple(step["from"]) == (-2, 5)
                            for track in sim["tracks"] for step in track))
        self.assertGreater(len(sim["hotspots"]), 0)
        wider = deepcopy(program)
        wider["corridor_width_m"] = 12
        self.assertEqual(simulate(wider, layout)["hotspots"], [])
        program["patient_route"] = None
        self.assertEqual(simulate(program, layout)["status"], "not_evaluated")
