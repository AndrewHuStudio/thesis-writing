"""Search from the contract and empty site only. No supplied layout or reference coordinates."""
import unittest
from copy import deepcopy

from agents.layout.layout_engine import solve
from services.geometry.verification import verify
from test_layout_regions import problem_for


def ring_task():
    return problem_for("模拟设计委托，保留一处内庭的采光功能。", count=8, minimum=9, maximum=9, size=12)


class PartitionSearch(unittest.TestCase):
    def test_full_ring_is_found_from_an_empty_site_and_preserves_baseline(self):
        from agents.layout.layout_engine.study import explore
        inputs = ring_task()
        before = deepcopy(inputs)
        baseline = solve(**inputs)
        self.assertEqual(baseline["conflicts"][0]["code"], "outdoor_geometry")
        result = explore(**inputs, method="partition")
        self.assertEqual(result["status"], "feasible", result["measurements"])
        c, = result["candidates"]
        self.assertEqual(verify(**inputs, candidate=c), c["receipt"])
        self.assertEqual(len(c["geometry"]["rooms"]), 8)
        self.assertEqual(len(c["geometry"]["openings"]), 7)
        self.assertEqual(result["measurements"]["partition"]["courtyard_m2"], 9)
        self.assertEqual(inputs, before)
        self.assertEqual(solve(**inputs), baseline)

    def test_two_independent_courts_and_rear_yard_are_not_counted_as_indoor(self):
        from agents.layout.layout_engine.study import explore
        inputs = two_courts()
        result = explore(**inputs, method="propagate")
        self.assertEqual(result["status"], "feasible", result["measurements"]["rejected"])
        c, = result["candidates"]
        self.assertEqual(verify(**inputs, candidate=c), c["receipt"])
        m = result["measurements"]
        self.assertEqual(m["partition"]["indoor_union_m2"], 117)
        self.assertEqual(m["partition"]["courtyard_m2"], 18)
        self.assertEqual([r["kind"] for r in m["partition"]["outdoor"]], ["courtyard"]*2 + ["rear_yard"])
        self.assertEqual(len(m["room_areas"]), 13)
        self.assertGreater(m["pruned"], 0)

    def test_different_pitch_and_actual_concavity(self):
        from agents.layout.layout_engine.study import explore
        inputs = problem_for("", count=2, minimum=9, maximum=9, size=9)
        inputs["brief"]["rooms"][1].update(min_area=27, max_area=27)
        inputs["site"]["column_grid"]["max_span"] = 6
        result = explore(**inputs, method="propagate", pitches=[(4000, 3000), (3000, 3000)])
        self.assertEqual(result["status"], "feasible", result["measurements"])
        c, = result["candidates"]
        self.assertEqual(len(c["geometry"]["rooms"][1]["polygon"]), 6)
        self.assertEqual(result["measurements"]["partition"]["indoor_union_m2"], 36)
        self.assertEqual(result["measurements"]["shared_walls"][0]["length"], 6)
        self.assertEqual(len(result["measurements"]["trials"]), 2)
        self.assertEqual(verify(**inputs, candidate=c), c["receipt"])

    def test_tight_budget_has_no_partial_witness_or_negative_proof(self):
        from agents.layout.layout_engine.study import explore
        result = explore(**ring_task(), method="propagate", attempt_limit=2)
        self.assertEqual((result["status"], result["candidates"]), ("unknown", []))
        self.assertEqual(result["conflicts"][0]["code"], "attempt_limit")
        self.assertEqual(result["measurements"]["attempts"], 2)


    def test_local_rearrangement_changes_exposure_without_replacing_the_rooms(self):
        from agents.layout.layout_engine.study import explore
        inputs = two_courts()
        first = explore(**inputs, method="propagate")
        change = [(1, 0, "11")]
        self.assertNotIn("11", first["measurements"]["partition"]["outdoor"][2]["faces_m"])
        second = explore(**inputs, method="propagate", revise=change)
        c, = second["candidates"]
        m = second["measurements"]
        self.assertEqual(m["partition"]["outdoor"][2]["faces_m"]["11"], 3)
        self.assertEqual(first["candidates"][0]["geometry"]["rooms"], c["geometry"]["rooms"])
        self.assertEqual(m["repair"][0]["fixed"], 15)
        self.assertEqual(verify(**inputs, candidate=c), c["receipt"])
        stopped = explore(**inputs, method="propagate", revise=change,
                          attempt_limit=first["measurements"]["attempts"])
        self.assertEqual((stopped["status"], stopped["candidates"]), ("unknown", []))

    def test_cannot_change_published_permissions_or_call_a_window_a_door(self):
        from agents.layout.layout_engine.study import explore
        inputs = ring_task()
        inputs["topology"]["links"][3].update(kind="window", actors=[])
        result = explore(**inputs, method="propagate")
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["conflicts"][0]["scope"], "declared_doors")
        self.assertEqual(result["measurements"]["attempts"], 0)


    def test_repair_expands_only_after_a_recorded_blocker(self):
        from agents.layout.layout_engine.study import explore
        inputs = ring_task()
        result = explore(**inputs, method="propagate", revise=[(0, 0, "0")])
        m = result["measurements"]
        self.assertIn("0", m["partition"]["outdoor"][0]["faces_m"])
        self.assertGreater(len(m["repair"]), 1)
        for earlier, later in zip(m["repair"], m["repair"][1:]):
            self.assertEqual(set(later["released"]), set(earlier["released"] + earlier["blockers"]))
        self.assertNotEqual(m["initial_candidate_id"], result["candidates"][0]["id"])
        self.assertTrue(verify(**inputs, candidate=result["candidates"][0])["checks"]["journeys"])

    def test_jump_skips_only_choices_absent_from_failure_evidence(self):
        from agents.layout.layout_engine.study import explore
        inputs = problem_for("", count=6, minimum=9, maximum=9, size=12)
        links = inputs["topology"]["links"]
        for a, b in (("0", "5"), ("1", "3")):
            links.append(dict(a=a, b=b, kind="wall", actors=[], reason="共享界面"))
        result = explore(**inputs, method="propagate", attempt_limit=65)
        self.assertEqual((result["status"], result["candidates"]), ("unknown", []))
        skipped = [e for e in result["measurements"]["events"] if e.get("skipped")]
        self.assertTrue(skipped)
        for e in skipped:
            self.assertTrue(e["backtrack"])
            self.assertNotIn(e["key"], e["backtrack"])


    def test_offset_supports_recover_a_door_blocked_by_equal_subdivision(self):
        from agents.layout.layout_engine.study import explore
        inputs = problem_for("", count=2, minimum=3.36, maximum=3.36, size=6)
        for r in inputs["brief"]["rooms"]:
            r["min_side"] = 1.4
        inputs["site"]["column_grid"]["max_span"] = 1.5
        result = explore(**inputs, method="propagate", pitches=[(1400, 2400)])
        self.assertEqual(result["status"], "feasible", result["measurements"]["rejected"])
        candidate, = result["candidates"]
        g = candidate["geometry"]
        opening, = g["openings"]
        a, b = opening["segment"]
        self.assertEqual(a[0], b[0])
        self.assertAlmostEqual(b[1]-a[1], 1)
        along = sorted(y for x, y in g["column_grid"]["columns"] if x == a[0])
        # Two equal 1.2 m bays would give under 0.9 m between 0.3 m posts.
        self.assertAlmostEqual(along[-1]-along[0], 2.4)
        self.assertGreater(max(y-x for x,y in zip(along, along[1:])), 1.3)
        self.assertLessEqual(result["measurements"]["max_wall_span"], 1.5)
        self.assertEqual(verify(**inputs, candidate=candidate), candidate["receipt"])
        inputs["site"]["column_grid"]["max_span"] = 1.2
        refused = explore(**inputs, method="propagate", pitches=[(1400, 2400)])
        self.assertEqual((refused["status"], refused["candidates"]), ("unknown", []))


    def test_replay_fault_stops_search_instead_of_becoming_a_domain_failure(self):
        from unittest.mock import patch
        from agents.layout.layout_engine.study import explore
        with patch("agents.layout.layout_engine.study.inspect", side_effect=ValueError("column_grid")):
            failed = explore(**ring_task(), method="propagate", attempt_limit=12)
        self.assertEqual(failed["candidates"], [])
        self.assertEqual(failed["conflicts"][0]["code"], "verification_failed")
        self.assertEqual(failed["conflicts"][0]["check"], "column_grid")

    def test_outdoor_intent_is_checked_against_actual_frontage_and_source(self):
        from agents.layout.layout_engine.study import explore
        inputs = problem_for("模拟设计委托，保留一处康复景观。", count=4, maximum=9, size=12)
        result = explore(**inputs, method="propagate", faces=[(0, 0, "3")])
        self.assertEqual(result["status"], "feasible")
        landscape, = result["measurements"]["partition"]["outdoor"]
        self.assertEqual(landscape["kind"], "landscape")
        self.assertGreater(landscape["faces_m"]["3"], 0)
        bad = explore(**inputs, method="propagate", faces=[(0, 1, "3")])
        self.assertEqual((bad["status"], bad["candidates"]), ("invalid", []))
        c, = result["candidates"]
        inputs["brief"]["version"] = 2
        with self.assertRaisesRegex(ValueError, "candidate_id"):
            verify(candidate=c, **inputs)

    def test_dense_mesh_stops_before_materializing_a_site_wide_grid(self):
        from agents.layout.layout_engine.study import explore
        result = explore(**ring_task(), method="propagate", pitches=[(1, 1)])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["conflicts"][0]["code"], "room_budget")
        self.assertEqual(result["measurements"]["attempts"], 0)


def two_courts():
    from test_layout_regions import rect
    inputs = problem_for("模拟设计委托，保留两处内庭和一处后院的采光与休憩功能。",
                         count=13, minimum=9, maximum=9, size=18)
    inputs["site"]["buildable"] = rect(1, 1, 17, 11)
    return inputs
