from types import SimpleNamespace
import unittest

import numpy as np

from evaluation.fusion_evaluation import _gates
from evaluation.fusion_weights import fit_constant, fit_gate, fit_rule, fuse, make_ranked, quantize
from evaluation.grouped_folds import propose_folds
from training.nested_partitions import nested_partitions
from training.phase08b_cache import double_held_partitions


class FusionWeightsTest(unittest.TestCase):
    def test_integer_midranks_respect_ties_and_unobserved_zone_falls_back(self):
        scored = make_ranked([[4, 4, 0], [10, 9, 8], [0, 0, 0]], np.array([0, 1, 2]),
                             np.array([1, 0, -1]), 1)
        self.assertEqual(scored.ranks[:, 0].tolist(), [3, 3, 0])
        np.testing.assert_array_equal(quantize([1 / 3] * 3), [334, 333, 333])
        constant = fit_constant([scored])
        rule, _ = fit_rule([scored], constant)
        gate, details = fit_gate([scored], constant)
        self.assertTrue(details['cross_zone']['fallback'])
        np.testing.assert_array_equal(gate[2], constant)
        self.assertEqual(fuse(scored, constant)[0], fuse(scored, rule)[0])
        self.assertEqual(fuse(scored, constant)[0], fuse(scored, gate)[0])

    def test_single_candidate_is_half_rank_and_known_state_gate_fits(self):
        one = make_ranked([[4], [10], [0]], np.array([1]), np.array([1]), 1)
        np.testing.assert_array_equal(one.ranks, [[1, 1, 1]])
        pairs = make_ranked([[3, 2, 1], [1, 3, 2], [2, 1, 3]], np.ones(3, dtype=int),
                            np.array([1, 0, -1]), 1)
        base = np.array([334, 333, 333])
        gate, details = fit_gate([pairs], base)
        self.assertEqual(details['same_zone']['positive'], 1)
        self.assertEqual(details['same_zone']['negative'], 1)
        self.assertGreater(gate[1, 0], gate[1, 1])
        np.testing.assert_array_equal(gate.sum(axis=1), [1000, 1000, 1000])

    def test_dual_holdout_pairs_cover_each_other_once_and_exclude_both_sources(self):
        plans = [SimpleNamespace(sample_id=str(i), sample_class='ABC'[i % 3],
                                 positive_pairs=((0, 1),), negative_pairs=((0, 2),)) for i in range(98)]
        source = {str(i): f'S{i // 2}' if i < 10 else f'S{i}' for i in range(98)}.__getitem__
        dataset = SimpleNamespace(seed=17, source_group=source, plans={'train': plans[:88], 'val': plans[88:]}.__getitem__)
        pool, folds = nested_partitions(dataset, propose_folds(plans, source, dataset.seed))
        pairs = double_held_partitions(pool, folds, dataset)
        self.assertEqual(len(pairs), 10)
        for target in range(1, 6):
            participants = [row for row in pairs if target in row['folds']]
            self.assertEqual(len(participants), 4)
            for row in participants:
                parts = row['partitions']
                scored = set(parts['outer_assessment']['source_groups'])
                self.assertFalse(scored & set(parts['outer_fit']['source_groups']))
                self.assertFalse(scored & set(parts['inner_val']['source_groups']))

    def test_recall_gain_does_not_override_precision_and_source_guards(self):
        comparison = {'mean': {'recall': 0.025, 'precision': -0.021, 'source_macro_recall': -0.001,
                               'unknown_share': 0.01, 'A': 0.01, 'same_zone': 0.0, 'cross_zone': 0.0},
                      'fold_recall_deltas': {i: 0.025 for i in range(5)}}
        self.assertTrue(_gates(comparison, incumbent=True)['recall_minimum'])
        self.assertFalse(_gates(comparison, incumbent=True)['precision_guardrail'])
        self.assertFalse(_gates(comparison, incumbent=True)['source_recall_not_lower'])
