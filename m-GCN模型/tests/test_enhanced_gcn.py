"""Regression checks for the 07-B architecture and validation contract."""

import math
import unittest
from dataclasses import replace

import numpy as np
import torch

from evaluation.relation_metrics import score_candidate_chunks
from evaluation.selection_metrics import graph_strata, threshold_metrics
from models.enhanced_relation import EnhancedRelationNetwork
from training.data import RULE_FAMILY, ResearchPlan, pair_tensor, prepare_plan


CPU = torch.device('cpu')
EDGES = ((0, 2, 'waiting_care'), (1, 2, 'waiting_care'), (2, 3, 'diagnostic_referral'),
         (0, 3, 'zone_corridor'), (1, 3, 'zone_corridor'))
SCHEMA = {'zone_range': (59, 74), 'zone_not_applicable': 14}


def example():
    features = np.zeros((5, 74), dtype=np.uint8)
    features[np.arange(5), [0, 0, 1, 2, 3]] = 1
    features[np.arange(5), [59, 59, 60, 60, 61]] = 1
    return ResearchPlan('example', 'A', tuple('abcde'), features, EDGES, ((0, 2), (3, 4)), ((1, 2),))


class EnhancedGcnTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)

    def test_three_distinct_relations_share_the_same_total_degree_and_have_no_self_loops(self):
        graph = prepare_plan(example(), CPU, enhanced=True)
        typed = graph.typed_adjacency
        self.assertEqual(typed.shape, (3, 5, 5))
        torch.testing.assert_close(typed, typed.transpose(1, 2))
        self.assertEqual(torch.count_nonzero(typed.diagonal(dim1=1, dim2=2)), 0)
        self.assertEqual(torch.count_nonzero(typed[:, 4, :]), 0)
        self.assertAlmostEqual(typed[0, 0, 2].item(), 1 / math.sqrt(12))
        self.assertAlmostEqual(typed[1, 2, 3].item(), 1 / 4)
        self.assertAlmostEqual(typed[2, 0, 3].item(), 1 / math.sqrt(12))
        torch.testing.assert_close(graph.pooled_adjacency, typed.sum(dim=0, keepdim=True))

    def test_paired_models_match_when_using_the_same_relation_gains(self):
        graph = prepare_plan(example(), CPU, enhanced=True)
        torch.manual_seed(20261207)
        pooled = EnhancedRelationNetwork(74, 64, 'U')
        torch.manual_seed(20261207)
        typed = EnhancedRelationNetwork(74, 64, 'D')
        self.assertEqual(sum(p.numel() for p in pooled.parameters()), 29761)
        self.assertEqual(sum(p.numel() for p in typed.parameters()), 30017)
        for name, p in pooled.named_parameters():
            q = typed.get_parameter(name)
            if p.shape == q.shape:
                self.assertTrue(torch.equal(p, q), name)
        with torch.no_grad():
            for model in (pooled, typed):
                for block in (model.first, model.second):
                    block.theta.copy_(torch.linspace(-1, 1, 64).expand_as(block.theta))
        pairs = graph.candidates()
        torch.testing.assert_close(pooled(graph.features, graph.graph_for(pooled), pairs),
                                   typed(graph.features, graph.graph_for(typed), pairs))

    def test_permutation_pair_symmetry_chunks_isolates_and_equivalent_nodes(self):
        torch.manual_seed(29)
        model = EnhancedRelationNetwork(74, 64, 'D')
        graph = prepare_plan(example(), CPU, enhanced=True)
        typed = graph.graph_for(model)
        code = model.encode(graph.features, typed)
        order = torch.tensor([3, 1, 4, 2, 0])
        mapped = order.argsort()
        new_code = model.encode(graph.features[order], typed[:, order][:, :, order])
        pairs, scored = score_candidate_chunks(model, graph, chunk_size=3)
        self.assertEqual(pairs.tolist(), list(map(list, graph.plan.candidate_pairs())))
        with torch.no_grad():
            torch.testing.assert_close(scored, model.score_pairs(new_code, mapped[pairs]))
            torch.testing.assert_close(scored, model.score_pairs(code, pairs))
        self.assertTrue(torch.equal(scored, score_candidate_chunks(model, graph, reverse=True, chunk_size=3)[1]))
        self.assertTrue(torch.equal(code[0], code[1]))
        zero = prepare_plan(replace(example(), prior_edges=()), CPU, enhanced=True)
        zero_code = model.encode(zero.features, zero.graph_for(model))
        torch.testing.assert_close(code[4], zero_code[4])
        model.score_pairs(zero_code, pair_tensor(((0, 4), (1, 4)), CPU)).sum().backward()
        self.assertTrue(torch.isfinite(zero_code).all())
        self.assertGreater(model.first.own.weight.grad.abs().sum().item(), 0)

    def test_threshold_and_ap_only_use_known_pairs_and_group_equal_scores(self):
        scores = np.array([1.0, 1.0, 50.0, -1.0])
        labels = np.array([1, 0, -1, 1])
        metrics = threshold_metrics(labels, scores)
        self.assertAlmostEqual(metrics['average_precision'], 7 / 12)
        self.assertEqual(metrics['threshold_precision'], 0.5)
        self.assertEqual(metrics['threshold_recall'], 0.5)
        self.assertEqual(metrics['threshold_f1'], 0.5)

    def test_equivalent_endpoint_pairs_can_contain_conflicting_labels(self):
        plan = example()
        pairs = np.asarray(list(plan.candidate_pairs()))
        labels = np.array([1 if tuple(p) in plan.positive_pairs else 0 if tuple(p) in plan.negative_pairs else -1
                           for p in pairs])
        masks, diagnostic = graph_strata(plan, pairs, labels, SCHEMA, RULE_FAMILY)
        self.assertEqual(diagnostic['equivalent_nodes'], 2)
        self.assertEqual(diagnostic['mixed_label_pair_signatures'], 1)
        self.assertEqual(diagnostic['positive_pairs_with_mixed_signature'], 1)
        self.assertEqual(diagnostic['negative_pairs_with_mixed_signature'], 1)
        self.assertEqual((int(masks['with_prior'].sum()), int(masks['without_prior'].sum())), (5, 5))
