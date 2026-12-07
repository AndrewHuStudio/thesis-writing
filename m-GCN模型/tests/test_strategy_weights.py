from types import SimpleNamespace
import unittest

import torch

from training.strategy_weights import hard_mask, strategy_weights


def batch(identifier, nodes, pairs, labels, prior=()):
    return SimpleNamespace(plan=SimpleNamespace(sample_id=identifier, space_ids=tuple(range(nodes)), prior_edges=prior),
                           pairs=torch.tensor(pairs).reshape(-1, 2), labels=torch.tensor(labels, dtype=torch.float32))


class StrategyWeightsTest(unittest.TestCase):
    def test_pair_balance_scales_by_valid_pairs_and_keeps_graph_mean_weight(self):
        small = batch('small', 3, [(0, 1)], [1])
        large = batch('large', 4, [(0, 1), (0, 2), (0, 3)], [1, 0, 0])
        self.assertEqual(strategy_weights([small, large], 'pair'), {'small': 0.5, 'large': 1.5})
        self.assertEqual(strategy_weights([small, large], 'graph'), {})

    def test_size_emphasis_uses_node_count_and_preserves_all_graphs(self):
        small = batch('small', 3, [(0, 1), (0, 2)], [1, 0])
        large = batch('large', 6, [(0, 1)], [1])
        self.assertEqual(strategy_weights([large, small], 'large'), {'large': 4 / 3, 'small': 2 / 3})
        self.assertEqual(strategy_weights([large, small], 'small'), {'large': 2 / 3, 'small': 4 / 3})

    def test_hard_weights_only_touch_confirmed_pairs_that_disagree_with_prior(self):
        example = batch('case', 4, [(0, 1), (0, 2), (1, 2), (1, 3)], [1, 0, 1, 0],
                        prior=((0, 2, 'prior'), (1, 2, 'prior'), (0, 3, 'unknown')))
        self.assertEqual(hard_mask(example).tolist(), [True, True, False, False])
        self.assertEqual(strategy_weights([example], 'hard')['case'].tolist(), [2, 2, 1, 1])
