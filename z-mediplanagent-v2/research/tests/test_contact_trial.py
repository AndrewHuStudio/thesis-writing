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

    def test_requested_contacts_are_measured_in_real_coordinates(self):
        from agents.layout.placements import resolve, contacts
        p = read(self.site, self.brief, self.org)
        for side in ("x_min", "y_max"):
            directions = resolve(self.org, [dict(anchor="a", room="b", side=side)])
            result = probe(p, lambda _: None, decisions=directions, work=1)
            geo, error = build(p, result["trial"]["bounds_mm"])
            self.assertIsNone(error)
            self.assertGreater(contacts({"geometry": geo}, directions)[0], 0)
        with self.assertRaisesRegex(ValueError, "trial_direction"):
            probe(p, self.fail, decisions=[("a", "c", 1)])

    def test_gate_policy_is_optional_and_measured(self):
        self.org["links"][0]["kind"] = "controlled_door"
        p = read(self.site, self.brief, self.org)
        report = probe(p, lambda _: None, protect_controlled=True, work=1)
        self.assertEqual(report["trial"]["missing"], [])
        self.assertEqual(report["protected"], [["a", "b"]])
        self.assertEqual(probe(p, lambda _: None, work=1)["protected"], [])

    def test_all_declared_journeys_can_miss_a_controlled_door(self):
        self.org["links"][1]["kind"] = "controlled_door"
        self.brief["journeys"][0]["stops"] = ["a", "b"]
        p = read(self.site, self.brief, self.org)
        report = probe(p, lambda _: None, work=1, strict=True)
        self.assertEqual(report["controlled_outside_routes"], [["b", "c"]])
        self.assertEqual(report["trial"]["journeys"], 1)
        self.assertEqual(report["trial"]["missing"], [])
        self.assertTrue(report["trial"]["checked"])
        self.assertNotIn("candidate", report)
        self.assertEqual(sum(report["outcomes"].values()), report["samples"])
        self.brief["journeys"][0]["stops"] = ["a", "c"]
        self.assertEqual(probe(read(self.site, self.brief, self.org), lambda _: None,
                               work=1)["controlled_outside_routes"], [])

    def test_waiting_reachability_allows_detours_but_no_staff_shortcut(self):
        from ortools.sat.python import cp_model as cp
        from research.contact_trial import _waiting_access
        for room in self.brief["rooms"]:
            room["access"].append("patient")
        self.org["entrances"][0]["actors"].append("patient")
        self.org["waiting_services"] = [dict(room="a", serves=["b", "c"])]
        for link in self.org["links"]:
            link["actors"].append("patient")
        self.org["links"].append(dict(a="a", b="c", kind="door", actors=["patient"], reason="test"))
        for allowed in (True, False):
            if not allowed:
                self.org["links"][1]["actors"] = ["staff"]
            p = read(self.site, self.brief, self.org)
            model = cp.CpModel()
            # a-c is absent, so a patient has to be allowed through b-c.
            checked = {tuple(pair): model.new_constant(int(pair != "ac")) for pair in ("ab", "ac", "bc")}
            _waiting_access(model, p, checked)
            self.assertEqual(cp.CpSolver().solve(model), cp.OPTIMAL if allowed else cp.INFEASIBLE)
