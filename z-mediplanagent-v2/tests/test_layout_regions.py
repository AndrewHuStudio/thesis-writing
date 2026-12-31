"""New synthetic commissions. Geometry in replay fixtures is never a search input."""
from copy import deepcopy
import unittest

from services.documents.requirements import bind
from services.geometry.inputs import read
from services.geometry.verification import inspect
from services.documents.spatial_program import derive


def rect(x, y, right, top):
    return [[x, y], [right, y], [right, top], [x, top]]


def problem_for(text, count=4, minimum=9, maximum=27, size=16):
    site = dict(units="m", redline=rect(0, 0, size, size), buildable=rect(1, 1, size-1, size-1),
                entrances=[dict(id="start", point=[size / 2, 0], role="patient")],
                column_grid=dict(max_span=5, column_size=0.3))
    names = [str(i) for i in range(count)]
    rooms = [dict(id=r, name=r, department="诊疗", function="测试", access=["patient"], positions=0,
                  min_side=3, min_area=minimum, max_area=maximum) for r in names]
    brief = dict(rooms=rooms, journeys=[dict(id="visit", actor="patient", stops=[names[0], names[-1]])])
    if text:
        facts = bind(dict(commission=text), 1)
        brief["basis"] = dict(departments=[])
        brief["audit"] = dict(requirements=facts, spatial_program=derive(facts, brief["basis"], rooms))
    topology = dict(entrances=[dict(id="start", room="0", actors=["patient"])],
                    links=[dict(a=a, b=b, kind="door", actors=["patient"], reason="测试")
                           for a, b in zip(names, names[1:])])
    return dict(site=site, brief=brief, topology=topology)


def enclosure():
    inputs = problem_for("模拟设计委托，保留一处内庭和一处后院的采光与休憩功能。"
                         "模拟设计委托，一处内庭及一处后院均作为室外留白，合计参考约20m²。"
                         "本次拟设计的单层面积策划目标为100至120m²。")
    problem = read(**inputs)
    rooms = [rect(3, 3, 12, 6), rect(9, 6, 12, 9), rect(3, 9, 12, 12), rect(3, 6, 6, 9)]
    outdoors = [rect(6, 6, 9, 9), rect(3, 12, 6, 15)]
    return inputs, problem, dict(units="m", representation="orthogonal",
        rooms=[dict(id=str(i), polygon=p) for i, p in enumerate(rooms)],
        outdoor=[dict(requirement=i, instance=0, kind=s["kind"], uses=s["uses"], sources=s["sources"],
                      polygon=outdoors[i]) for i, s in enumerate(problem.outdoor)])


class Boundaries(unittest.TestCase):
    def test_a_rear_yard_cannot_excuse_a_partial_courtyard(self):
        _, problem, g = enclosure()
        self.assertEqual(len(g["outdoor"]), 2)
        g["outdoor"][0]["polygon"] = rect(6, 6, 9, 8)
        with self.assertRaisesRegex(ValueError, "courtyard_enclosure"):
            inspect(problem, g)

    def test_two_outdoor_uses_and_a_real_opening_survive_verification(self):
        from services.geometry.fabric import fit_regions
        from services.geometry.regions import partition
        from services.geometry.verification import verify
        inputs, problem, g = enclosure()
        rooms, _ = partition(problem, g)
        fittings, issue = fit_regions(problem, rooms)
        self.assertIsNone(issue)
        g.update(fittings)
        receipt, values = inspect(problem, g)
        measured = values["partition"]
        self.assertEqual(measured["indoor_union_m2"], 72)
        self.assertEqual(measured["courtyard_m2"], 9)
        self.assertEqual(measured["enclosed_outline_m2"], 81)
        self.assertIsNone(measured["gross_area_m2"])
        self.assertEqual(measured["references"][0]["delta_m2"], -2)
        self.assertEqual(measured["outdoor"][0]["faces_m"], dict.fromkeys("0123", 3))
        self.assertEqual(values["journey_paths"]["visit"], list("0123"))
        self.assertLessEqual(values["max_wall_span"], 5)
        self.assertIn("outdoor_use_review", receipt["pending"])
        self.assertIn("gross_area_review", receipt["pending"])
        candidate = dict(id=receipt["candidate_id"], geometry=g, receipt=receipt)
        self.assertEqual(verify(**inputs, candidate=candidate), receipt)
        for key in ("column_grid", "entrances", "openings"):
            bad = deepcopy(g)
            bad[key] = []
            with self.assertRaisesRegex(ValueError, key):
                inspect(problem, bad)

    def test_unassigned_hole_cannot_be_a_yard_or_ignored(self):
        _, _, g = enclosure()
        for text in ("模拟设计委托，保留一处后院。", ""):
            problem = read(**problem_for(text))
            g["outdoor"] = []
            if text:
                spec, = problem.outdoor
                g["outdoor"].append(dict(requirement=0, instance=0, kind=spec["kind"], uses=spec["uses"],
                                          sources=spec["sources"], polygon=rect(6, 6, 9, 9)))
            with self.assertRaisesRegex(ValueError, "unassigned_void"):
                inspect(problem, g)

    def test_no_missing_duplicate_swapped_or_invented_outdoor_evidence(self):
        _, problem, original = enclosure()
        for issue, changes in [
            ("outdoor_count", lambda a: a.pop()),
            ("outdoor_identity", lambda a: a.__setitem__(1, a[0])),
            ("outdoor_identity", lambda a: a[0].update(instance=False)),
            ("outdoor_purpose", lambda a: a[0].update(uses=[])),
            ("outdoor_purpose", lambda a: a[0].update(sources=[66])),
            ("outdoor_purpose", lambda a: a[0].update(kind="landscape")),
            ("no_overlap", lambda a: a[1].update(polygon=rect(3, 11, 6, 14))),
            ("no_overlap", lambda a: a[1].update(polygon=a[0]["polygon"])),
            ("outdoor_boundary", lambda a: a[1].update(polygon=rect(3, 12, 6, 17))),
            ("courtyard_enclosure", lambda a: a[0].update(polygon=rect(6, 12, 9, 15))),
        ]:
            g = deepcopy(original)
            changes(g["outdoor"])
            with self.subTest(issue=issue), self.assertRaisesRegex(ValueError, issue):
                inspect(problem, g)

    def test_concave_width_is_measured_in_both_directions(self):
        _, problem, g = enclosure()
        g["rooms"][0]["polygon"] = [[3, 3], [12, 3], [12, 6], [6, 6], [6, 5], [3, 5]]
        with self.assertRaisesRegex(ValueError, "min_side"):
            inspect(problem, g)
        for polygon, issue in [([[3, 3], [12, 3], [11, 6], [3, 6]], "orthogonal"),
                               ([[3, 3], [12, 6], [12, 3], [3, 6]], "polygon")]:
            g["rooms"][0]["polygon"] = polygon
            with self.assertRaisesRegex(ValueError, issue):
                inspect(problem, g)
