import itertools
import unittest

import numpy as np

from evaluation.common_neighborhood import PairContext, score_contexts
from evaluation.multidimensional import classification, node_rank


class MultidimensionalTest(unittest.TestCase):
    def test_unknowns_are_excluded_from_binary_metrics_and_equal_scores_share_thresholds(self):
        result = classification(np.array([1, 0, 1, 0, -1]), np.array([2., 2., -1., -2., 9.]), curve=True)
        self.assertEqual(result['confusion'], {'tp': 1, 'fp': 1, 'tn': 1, 'fn': 1})
        self.assertAlmostEqual(result['roc_auc'], 0.625)
        self.assertAlmostEqual(result['average_precision'], 7 / 12)
        self.assertEqual(result['curve']['threshold'], [None, 2., -1., -2.])

    def test_node_metrics_integrate_all_tie_orders_including_unknowns(self):
        labels = np.array([-1, 1, 0, 1, -1, 0])
        result = node_rank(labels, np.array([5., 3., 3., 3., 2., 1.]))
        orders = [(-1, *tied, -1, 0) for tied in itertools.permutations((1, 0, 1))]
        self.assertAlmostEqual(result['mrr'], sum(1 / (order.index(1) + 1) for order in orders) / len(orders))
        self.assertEqual(result['1']['hits'], 0)
        self.assertEqual(result['1']['unknown_share'], 1)
        self.assertEqual(result['3']['hits'], 1)
        self.assertAlmostEqual(result['3']['recall'], 2 / 3)
        tied_first = node_rank(np.array([1, -1, 0]), np.zeros(3))
        self.assertAlmostEqual(tied_first['1']['hits'], 1 / 3)
        self.assertAlmostEqual(tied_first['mrr'], (1 + 1 / 2 + 1 / 3) / 3)

    def test_training_probe_excludes_every_row_from_the_scored_source(self):
        base = ('endpoints', 'count', 'semantics')
        first = PairContext('held', 'A', 1, False, 1, base)
        other = PairContext('other', 'A', 0, False, 1, base)
        scores, support = score_contexts([first, first, other])
        alternate, _ = score_contexts([first, PairContext('held', 'A', 0, False, 1, base), other])
        np.testing.assert_array_equal(support[0], [1, 1, 1])
        np.testing.assert_array_equal(scores[0], alternate[0])
        self.assertTrue((scores[0] < 0.5).all())
