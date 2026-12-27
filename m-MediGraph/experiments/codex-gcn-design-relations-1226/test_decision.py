"""Fixed stage boundary, coverage and falsification checks."""
import unittest

import numpy as np

from measurement import decision, detail


def example(delta=(0., 0.)):
    return {"all": {"mean": {"4": {"recall": .32+np.mean(delta)}},
                    "fold4N": {str(i): .32+v for i, v in enumerate(delta)},
                    "seeds": {str(i): {"4": {"recall": .32+v}} for i, v in enumerate(delta)}}}


class DecisionTest(unittest.TestCase):
    def test_positive_pooled_delta_cannot_hide_a_reversal(self):
        models = {arm: example() for arm in ("Off", "MatchedMLP", "Permuted")}
        models["TypedGCN"] = example((.015, -.005))
        result = decision(models)
        self.assertGreater(result["margins"]["Off"]["pooled"], 0)
        self.assertFalse(result["expand"])
        models["TypedGCN"] = example((.015, .005))
        self.assertTrue(decision(models)["expand"])
        models["Permuted"] = models["TypedGCN"]
        self.assertFalse(decision(models)["expand"])

    def test_unknowns_and_expected_coverage_with_all_scores_equal(self):
        # Four of six pairs selected. Two positives share one endpoint, one negative.
        pairs = np.stack(np.triu_indices(4, 1), axis=1)
        r = detail(np.array([1, 1, 0, -1, -1, -1]), np.zeros(6), pairs, 4, 1)
        self.assertEqual(r["budget"], 4)
        self.assertAlmostEqual(r["tp"], 4/3)
        self.assertAlmostEqual(r["fp"], 2/3)
        self.assertEqual(r["unknown"], 2.)
        self.assertAlmostEqual(r["covered"], 4.)
        self.assertAlmostEqual(r["correct_nodes"], 1-1/15+4/3)
