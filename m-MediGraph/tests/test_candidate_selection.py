"""Regression checks for 07-D fixed-budget, tie-aware postprocessing."""

import unittest

import numpy as np

from evaluation.candidate_selection import (CandidatePlan, fused_priority, midrank_priority,
                                            node_priorities, overlap_counts, selection_priorities,
                                            summarize_counts)
from evaluation.fusion_protocol import acceptance, protocol_report, seed_results


def example(identifier, group):
    pairs = np.column_stack(np.triu_indices(4, k=1))
    labels = np.array([1, 0, -1, 1, -1, 0], dtype=np.int8)
    return CandidatePlan(identifier, 'A', group, 4, pairs, labels,
                         labels == 1, np.array([1, 0, 0, 0, 0, 0], dtype=bool),
                         np.array([1, 0, 0, 0], dtype=bool))


class CandidateSelectionTest(unittest.TestCase):
    def test_midrank_fusion_preserves_ties_and_is_invariant_to_monotone_scale(self):
        scores = np.array([19, 9, 9, 3])
        other = np.array([3, 9, 9, 19])
        order = np.array([3, 1, 0, 2])
        np.testing.assert_array_equal(midrank_priority(scores), [6, 3, 3, 0])
        np.testing.assert_array_equal(fused_priority(scores, other, 2), np.full(4, 12))
        np.testing.assert_array_equal(fused_priority(scores, other, 1)[order],
                                      fused_priority(scores[order] * 8 + 1, other[order], 1))

    def test_node_ranking_uses_both_endpoints_without_connection_quotas(self):
        plan = example('01', 'G01')
        scores = np.arange(9, 3, -1)
        np.testing.assert_array_equal(node_priorities(plan.pairs, scores, 4), [4, 2, 0, 2, 0, 0])
        for mode, priority in selection_priorities(plan.pairs, scores, 4).items():
            np.testing.assert_array_equal(priority, selection_priorities(plan.pairs[:, ::-1], scores, 4)[mode])
            counts, chosen = plan.evaluate(priority, 0.25)
            self.assertEqual(chosen.sum(), 1)
            self.assertEqual(counts['covered_nodes'], 2)
            self.assertEqual(counts['positive_selected'], 1)

    def test_expected_node_estimators_and_overlap_keep_unknowns_separate(self):
        plan = example('01', 'G01')
        counts, weights = plan.evaluate(np.zeros(6), 0.25)
        overall = summarize_counts([counts])
        self.assertAlmostEqual(weights.sum(), 1)
        self.assertAlmostEqual(overall['unknown_share'], 1/3)
        self.assertAlmostEqual(overall['precision'], 1/2)
        self.assertAlmostEqual(overall['node_coverage'], 1/2)
        self.assertAlmostEqual(overall['hub_share'], 1/4)
        result = overlap_counts(np.array([1, 0, -1]), np.array([1, 0.5, 0]), np.array([0.5, 1, 0.5]))
        self.assertEqual(result['intersection'], {'positive': 0.5, 'negative': 0.5, 'unknown': 0})
        self.assertEqual(result['right_only']['unknown'], 0.5)

    def test_protocol_keeps_fifteen_fixed_cases_with_equal_budgets(self):
        plans = [example('01', 'G01'), example('02', 'G02')]
        scores = np.zeros(6)
        # A full tie leaves all rankings equivalent.
        predictions = {plan.sample_id: {name: scores for name in ('Frequency', 'MLP', 'GCN')} for plan in plans}
        result = seed_results(plans, predictions)
        self.assertEqual(len(result['cases']), 15)
        self.assertEqual({row['overall']['budget'] for row in result['cases'].values()}, {8})
        self.assertEqual(set(result['cases']['GCN']['without_source']), {'G01', 'G02'})
        recommendation = protocol_report({seed: result for seed in range(3)})
        self.assertEqual(recommendation['recommendation'], 'GCN')

    def test_coverage_path_requires_budget_and_concentration_guardrails(self):
        change = {'recall': -0.007, 'node_coverage': 0.04, 'precision': 0,
                  'without_prior_recall': 0, 'unknown_share': 0, 'hub_share': -0.1, 'top_node_share': -0.01}
        delta = {'average': change, 'per_seed': {1: change, 2: change, 3: change},
                 'recall_without_each_source': {'G1': -0.008, 'G2': -0.005}}
        self.assertTrue(acceptance(delta, selector=True)['accepted'])
        self.assertFalse(acceptance(delta, selector=False)['accepted'])
        self.assertFalse(acceptance(delta | {'average': change | {'hub_share': 0.001}}, selector=True)['accepted'])
