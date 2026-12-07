from copy import deepcopy
from types import SimpleNamespace
import unittest

import numpy as np

from evaluation.feature_heterophily import _similarity
from evaluation.foldout_metrics import complementarity
from evaluation.grouped_folds import propose_folds
from training.nested_partitions import nested_partitions


class FoldoutDiagnosticsTest(unittest.TestCase):
    def test_nested_partitions_use_only_development_and_reject_split_sources(self):
        plans = [SimpleNamespace(sample_id=str(i), sample_class='ABC'[i % 3],
                                 positive_pairs=((0, 1),), negative_pairs=((0, 2),)) for i in range(98)]
        source = {str(i): f'S{i // 2}' if i < 10 else f'S{i}' for i in range(98)}.__getitem__
        dataset = SimpleNamespace(seed=17, source_group=source, plans={'train': plans[:88], 'val': plans[88:]}.__getitem__)
        manifest = propose_folds(plans, source, dataset.seed)
        _, folds = nested_partitions(dataset, manifest)
        for row in folds:
            parts = row['partitions']
            fitted = set(parts['inner_fit']['source_groups'])
            validated = set(parts['inner_val']['source_groups'])
            assessed = set(parts['outer_assessment']['source_groups'])
            self.assertFalse(fitted & validated or fitted & assessed or validated & assessed)
            self.assertEqual(fitted | validated, set(parts['outer_fit']['source_groups']))
        changed = deepcopy(manifest)
        changed['folds'][0]['assessment']['source_groups'].pop()
        with self.assertRaisesRegex(ValueError, 'source groups'):
            nested_partitions(dataset, changed)

    def test_complementarity_counts_fractional_ties_and_enforces_oracle_budget(self):
        row = SimpleNamespace(fold=1, candidate=SimpleNamespace(nodes=3, labels=np.array([1, 1, 0, -1, -1, -1])))
        weights = {'Frequency': [np.array([1, 0, 0.5, 0.5, 0.5, 0.5])],
                   'MLP': [np.array([0.25, 0.5, 0.5, 0.5, 0.5, 0.75])],
                   'GCN': [np.array([0, 1, 1, 1, 0, 0])]}
        result = complementarity([row], weights, ('Frequency', 'MLP', 'GCN'))['overall']
        self.assertAlmostEqual(result['only_Frequency'], 0.75)
        self.assertAlmostEqual(result['expected_union_hits'], 2)
        self.assertGreater(result['expected_union_slots'], result['budget'])
        self.assertAlmostEqual(result['oracle_hits'], 1)

    def test_heterophily_uses_the_fixed_positive_similarity_direction_within_each_plan(self):
        rows = [
            SimpleNamespace(candidate=SimpleNamespace(source='s1', sample_class='A'), known_labels=np.array([1, 0]),
                            similarities={'X': np.array([0.1, 0.2])}),
            SimpleNamespace(candidate=SimpleNamespace(source='s2', sample_class='B'), known_labels=np.array([1, 0]),
                            similarities={'X': np.array([0.7, 0.8])}),
        ]
        result = _similarity(rows, 'X', 'overall')
        self.assertEqual(result['source_macro_within_plan_auc'], 0)
        self.assertEqual(result['auc_below_half_sources'], 2)
        self.assertAlmostEqual(result['source_macro_within_plan_gap'], -0.1)
