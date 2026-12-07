"""Check 07-C symmetry, encoder controls and label-free pair features."""

from dataclasses import replace
import math
import unittest

import numpy as np
import torch

from evaluation.ranking_diagnostics import budget_counts, summarize_budget
from models.decoder_variants import DecoderVariant
from models.relation import RelationNetwork
from training.data import ResearchPlan, pair_tensor, prepare_plan


CPU = torch.device('cpu')
BLOCKS = {'zone': (59, 74, 14), 'scope': (49, 59, 9)}


def example():
    features = np.zeros((4, 74), dtype=np.uint8)
    features[np.arange(4), [1, 2, 3, 4]] = 1
    features[np.arange(4), [59, 59, 60, 73]] = 1
    features[np.arange(3), [49, 49, 58]] = 1
    return ResearchPlan('example', 'A', tuple('abcd'), features,
                        ((0, 1, 'waiting_care'), (0, 2, 'zone_corridor'), (1, 2, 'diagnostic_referral')),
                        ((0, 1),), ((1, 2),))


class DecoderVariantsTest(unittest.TestCase):
    def test_all_decoders_are_symmetric_with_equal_encoder_initialization(self):
        plan = prepare_plan(example(), CPU, pair_blocks=BLOCKS)
        torch.manual_seed(42)
        baseline = RelationNetwork(74, 64, use_graph=True)
        for variant, count in (('sum', 17303), ('exchange', 17281), ('relations', 17301)):
            with self.subTest(variant=variant):
                torch.manual_seed(42)
                model = DecoderVariant(74, 64, use_graph=True, variant=variant)
                self.assertEqual(sum(p.numel() for p in model.parameters()), count)
                self.assertTrue(torch.equal(baseline.first.weight, model.first.weight))
                self.assertTrue(torch.equal(baseline.second.weight, model.second.weight))
                encoding = model.encode(plan.features, plan.graph_for(model))
                pairs = plan.candidates()
                scores = model.score_pairs(encoding, pairs)
                self.assertTrue(torch.equal(scores, model.score_pairs(encoding, pairs.flip(1))))
                scores.sum().backward()
                self.assertGreater(model.decode[0].weight.grad.abs().sum().item(), 0)

    def test_relation_features_exclude_labels_and_handle_unknown_or_inapplicable_fields(self):
        original = example()
        batch = prepare_plan(original, CPU, pair_blocks=BLOCKS)
        changed = prepare_plan(replace(original, positive_pairs=original.negative_pairs,
                                       negative_pairs=original.positive_pairs), CPU, pair_blocks=BLOCKS)
        pairs = pair_tensor(((0, 1), (0, 2), (2, 3)), CPU)
        context = batch.pair_features.select(pairs)
        torch.testing.assert_close(context, changed.pair_features.select(pairs))
        torch.testing.assert_close(context[0], torch.tensor([1, 1, 1, 1, 1, 0, 0, math.log(2)/math.log(4), 1/3]))
        self.assertTrue(torch.equal(context[1, :7], torch.tensor([0., 1., 0., 0., 0., 0., 1.])))
        self.assertTrue(torch.equal(context[2], torch.zeros(9)))

    def test_mlp_explicit_does_not_propagate_graph_messages(self):
        plan = prepare_plan(example(), CPU, pair_blocks=BLOCKS)
        model = DecoderVariant(74, 64, use_graph=False, variant='relations')
        a, _ = model.encode(plan.features, plan.graph_for(model))
        b, _ = model.encode(plan.features, (torch.zeros_like(plan.adjacency), plan.pair_features))
        self.assertTrue(torch.equal(a, b))

    def test_known_only_diagnosis_keeps_budget_but_removes_unknowns(self):
        batch = prepare_plan(example(), CPU)
        result = summarize_budget([budget_counts(batch, np.array([1, 0, -1, -1, -1, -1]),
                                                  np.array([False] * 6), np.array([1, 0, 5, 4, 3, 2]), 1.0)])
        self.assertEqual(result['recall'], 0)
        self.assertEqual(result['unknown_share'], 1)
        self.assertEqual(result['known_only_recall'], 1)
