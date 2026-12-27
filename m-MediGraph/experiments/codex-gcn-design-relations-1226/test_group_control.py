import json
import unittest

import numpy as np

import group_control as groups


def example(sid="x", source="X", types="aab", labels=(-1, 1, 0), twins=(0, 0, 2)):
    n = len(types)
    return dict(sid=sid, source=source, n=n, types=list(types), twin=np.array(twins),
                ij=np.stack(np.triu_indices(n, 1), axis=1), y=np.array(labels))


def inventory(row):
    return {k: v for k, v in row.items() if k != "y"}


class ExchangeabilityTests(unittest.TestCase):
    def test_one_orbit_cannot_prefer_its_actual_positives(self):
        row = example(types="a"*12, labels=[1]*3 + [0] + [-1]*62, twins=[0]*12)
        a = groups.oracle(row)
        self.assertEqual(a["mixed_negative_positive"], 3)
        self.assertEqual(a["mixed_unknown_positive"], 3)
        self.assertEqual(a["twins"], 12)
        self.assertAlmostEqual(a["hits1"], 3*12/66)
        self.assertAlmostEqual(a["hits4"], 3*48/66)
        self.assertEqual((a["budget8"], a["hits8"]), (66, 3))
        json.dumps(a, allow_nan=False)

    def test_exact_hits_when_classes_are_unique(self):
        a = groups.oracle(example(types="abcdef", labels=[1]*9 + [-1]*6, twins=range(6)))
        self.assertEqual((a["classes"], a["singleton_positive"], a["hits1"]), (15, 9, 6))
        self.assertEqual(a["hits4"], 9)

    def test_orbit_counts_and_fractional_boundary(self):
        # C(4,2) candidate aa pairs have 1 recorded hit. All four ab pairs have hits.
        row = example(types="aaaab", twins=[7, 7, 7, 7, 5],
                      labels=[1, 0, 0, 1, 0, 0, 1, 0, 1, 1])
        a = groups.oracle(row)
        self.assertEqual((a["positive_classes"], a["all_positive_class_hits"]), (2, 4))
        self.assertAlmostEqual(a["hits1"], 4 + 1/6)
        self.assertEqual(a["repeated_positive"], 5)

    def test_duplicate_and_incomplete_pairs_are_refused(self):
        row = example()
        row["ij"][0] = row["ij"][1, ::-1]
        with self.assertRaises(ValueError):
            groups.oracle(row)
        with self.assertRaises(ValueError):
            groups.oracle(dict(row, ij=row["ij"][1:]))


class DemandTests(unittest.TestCase):
    def test_source_balancing_inventory_scaling_and_equal_allocation(self):
        donors = [example("1", "A", labels=(-1, 1, 1)), example("2", "A"),
                  example("3", "B", labels=(-1, 0, 0)),
                  example("4", "C", types="aaa", labels=(1, 1, 1))]
        model = groups.fit(donors)
        row = example(types="aabb", labels=[-1]*6)
        scores, proposal = groups.predict(model, inventory(row))
        ab = proposal["groups"][1]
        self.assertEqual((ab["types"], ab["sources"], ab["positive_sources"]), (["a", "b"], 2, 1))
        self.assertAlmostEqual(ab["count"], .75 / np.sqrt(2) * 2)
        np.testing.assert_allclose(scores[1:5], ab["count"] / 4)
        self.assertEqual(proposal["groups"][-1]["sources"], 0)
        self.assertAlmostEqual(sum(g["count"] for g in proposal["groups"]), scores.sum())
        json.dumps(proposal, allow_nan=False)

    def test_target_supervision_and_overlapping_sources_are_rejected(self):
        model = groups.fit([example("1", "A")])
        with self.assertRaises(ValueError):
            groups.predict(model, example())
        with self.assertRaises(ValueError):
            groups.predict(model, inventory(example(source="A")))
        with self.assertRaises(ValueError):
            groups.predict(model, inventory(example(sid="1")))

    def test_unresolved_groups_are_not_reviewed_zeros_and_group_ties_share_budget(self):
        model = groups.fit([example("1", "A", types="ddd")])
        row = example(types="abc")
        scores, proposal = groups.predict(model, inventory(row))
        np.testing.assert_array_equal(scores, [0., 0., 0.])
        metrics = groups.evaluate(row, proposal)
        self.assertEqual((metrics["observed_groups"], metrics["reviewed_zero_groups"],
                          metrics["unresolved_groups"]), (1, 1, 1))
        row = example(types="aabb", labels=[1, 1, -1, -1, -1, -1])
        _, proposal = groups.predict(model, inventory(row))
        a = groups.evaluate(row, proposal)
        self.assertEqual((a["group_budget"], a["groups"], a["complete_groups"]), (2, 3, 1))
        self.assertAlmostEqual(a["group_hits"], 4/3)
        self.assertAlmostEqual(a["mass_hits"], 4/3)
        self.assertEqual((a["abs_error_resolved"], a["abs_error_complete"]), (2., 1.))
        json.dumps(a, allow_nan=False)

    def test_permuting_pairs_and_endpoints_preserves_demand(self):
        model = groups.fit([example("1", "A")])
        row = inventory(example())
        before, demand = groups.predict(model, row)
        after, changed = groups.predict(model, dict(row, ij=row["ij"][::-1, ::-1]))
        self.assertEqual(demand, changed)
        np.testing.assert_array_equal(after, before[::-1])


if __name__ == "__main__":
    unittest.main()
