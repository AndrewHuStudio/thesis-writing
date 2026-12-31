"""Use the optional local CP-SAT environment for the offline comparison."""
from importlib.util import find_spec
import unittest

from research.contact_trial import probe
from services.geometry.inputs import read
from services.geometry.fabric import build


@unittest.skipUnless(find_spec("ortools"), "offline trial requires OR-Tools")
class Trial(unittest.TestCase):
    def setUp(self):
        self.site = dict(units="m", redline=[[0, 0], [30, 0], [30, 30], [0, 30]],
                         buildable=[[2, 2], [28, 2], [28, 28], [2, 28]],
                         entrances=[dict(id="e", point=[12, 0], role="suggested")])
        self.brief = dict(rooms=[dict(id=i, name=i, function="test", department="test",
                                     min_side=3, min_area=10, max_area=15, access=["staff"])
                                 for i in "abc"], journeys=[dict(id="J", actor="staff", stops=["a", "c"])])
        self.org = dict(entrances=[dict(id="e", room="a", actors=["staff"])],
                        links=[dict(a=a, b=b, kind="door", actors=["staff"], reason="test")
                               for a, b in ("ab", "bc")])

    def test_no_trial_can_become_a_candidate_even_with_all_contacts(self):
        p = read(self.site, self.brief, self.org)
        rows = []
        report = probe(p, rows.append, work=1)
        self.assertNotIn("candidate", report)
        self.assertTrue(rows)
        self.assertEqual(report["trial"]["input_digest"], p.revision)
        self.assertEqual(report["trial"]["missing"], [])
        self.assertIsNone(build(p, report["trial"]["bounds_mm"])[1])

    def test_incompatible_sample_is_never_a_proof(self):
        self.brief["rooms"][0].update(min_area=10.001, max_area=10.002)
        result = probe(read(self.site, self.brief, self.org), self.fail, work=1)
        self.assertIsNone(result["trial"])
        self.assertEqual(result["status"], "no_sample")
