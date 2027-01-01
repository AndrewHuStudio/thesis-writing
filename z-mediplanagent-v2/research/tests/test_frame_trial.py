"""Independent axes, room partitions, permissions and unchanged design constraints."""
from importlib.util import find_spec
import unittest

from services.geometry.inputs import read
from services.geometry.verification import inspect


@unittest.skipUnless(find_spec("ortools"), "requires the research CP-SAT environment")
class FrameTrial(unittest.TestCase):
    def setUp(self):
        site = dict(units="m", redline=[[0, 0], [30, 0], [30, 30], [0, 30]],
                    buildable=[[2, 2], [28, 2], [28, 28], [2, 28]],
                    column_grid=dict(max_span=8, column_size=.3),
                    entrances=[dict(id="e", point=[12, 0], role="suggested")])
        brief = dict(rooms=[dict(id=i, name=i, function="test", department="test",
                     min_side=3, min_area=9, max_area=9, access=["patient"]) for i in "abcd"],
                     journeys=[dict(id="J", actor="patient", stops=["a", "d"])])
        org = dict(entrances=[dict(id="e", room="a", actors=["patient"])],
                   links=[dict(a=a, b=b, kind="door", actors=["patient"], reason="test")
                          for a, b in ("ab", "bc", "cd")],
                   waiting_services=[dict(room="a", serves=["d"])])
        self.p = read(site, brief, org)

    def test_one_bay_many_partitions_and_indirect_patient_access(self):
        from research.frame_trial import study
        result = study(self.p, bays=(1, 1), span_mm=(6000, 6000), step=300, seconds=4)
        g = result["geometry"]
        self.assertEqual(len(g["column_grid"]["columns"]), 4)
        self.assertEqual(len(g["rooms"]), 4)
        self.assertEqual(len(g["openings"]), 3)
        self.assertEqual(g["entrances"][0]["actors"], ["patient"])
        receipt, measured = inspect(self.p, g)
        self.assertEqual(receipt["input_digest"], self.p.revision)
        self.assertEqual(measured["journey_paths"]["J"], list("abcd"))
        self.assertEqual(measured["structure"]["max_rooms_per_bay"], 4)
        self.assertNotIn("candidate", result)

    def test_unusable_grid_does_not_override_site_limit_or_claim_no_solution(self):
        from research.frame_trial import study
        result = study(self.p, bays=(1, 1), span_mm=(8100, 8500), step=300)
        self.assertIsNone(result["geometry"])
        self.assertEqual(result["status"], "no_sample")
        self.assertIn("span_domain", result["outcomes"])
