from dataclasses import replace
import unittest

import torch
from torch.nn.functional import binary_cross_entropy_with_logits

from models.relation import RelationNetwork
from test_research_training import CPU, SCHEMA, batch
from training.residual_prior import ResidualNetwork, cross_fit_frequency, with_offsets


def example(identifier, positive):
    example_batch = batch(((0,), (1,)), positive=((0, 1),) if positive else (),
                          negative=() if positive else ((0, 1),))
    return replace(example_batch, plan=replace(example_batch.plan, sample_id=identifier))


class ResidualPriorTest(unittest.TestCase):
    def test_all_plans_from_scored_source_are_excluded(self):
        source = {'a1': 'A', 'a2': 'A', 'b': 'B', 'c': 'C'}.__getitem__
        plans = (example('a1', True), example('a2', True), example('b', False), example('c', False))
        changed = (example('a1', False), example('a2', False), *plans[2:])
        scores, audit = cross_fit_frequency(plans, source, SCHEMA, 4)
        alternate, _ = cross_fit_frequency(changed, source, SCHEMA, 4)
        self.assertEqual(audit['A'], {'scored_ids': ['a1', 'a2'], 'fit_sources': ['B', 'C'],
                                      'fit_pairs': 2, 'scored_pairs': 2})
        for sample in ('a1', 'a2'):
            torch.testing.assert_close(scores[sample], alternate[sample], rtol=0, atol=0)
        self.assertFalse(torch.equal(scores['b'], alternate['b']))

    def test_fixed_symmetric_offset_changes_the_loss_without_receiving_gradients(self):
        sample = batch(((0,), (1,), (2,)), edges=((0, 2, 'prior'),), positive=((0, 1),), negative=((1, 2),))
        prior = torch.tensor([0.7, -1.2], requires_grad=True)
        designed = with_offsets(sample, sample.pairs, prior, CPU)
        model = ResidualNetwork(74, 64, use_graph=True)
        plain = RelationNetwork(74, 64, use_graph=True)
        plain.load_state_dict(model.state_dict())
        graph = designed.graph_for(model)
        scores = model(designed.features, graph, designed.pairs)
        neural = plain(sample.features, sample.adjacency, sample.pairs)
        torch.testing.assert_close(scores, neural + prior)
        torch.testing.assert_close(scores, model(designed.features, graph, designed.pairs.flip(1)), rtol=0, atol=0)
        self.assertTrue(torch.isnan(designed.offsets[0, 2]))
        binary_cross_entropy_with_logits(scores, designed.labels).backward()
        self.assertIsNone(prior.grad)
        self.assertGreater(model.decode[-1].weight.grad.abs().sum().item(), 0)
        self.assertEqual(sum(p.numel() for p in model.parameters()), 17281)
