import unittest
from collections import Counter

from research_dataset import (ACCESS, DATASET, SEED, SPLITS, ResearchDataset,
                              read_plans_by_id, validate_partitions)
from semantics_p1 import read_json


class FrozenResearchDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = ResearchDataset()
        cls.freeze = read_json(DATASET / 'splits.json')

    def test_frozen_load_covers_the_shared_candidate_and_supervision_domains(self):
        totals = Counter()
        self.assertEqual(self.dataset.seed, SEED)
        for split, size in zip(SPLITS, (88, 10, 12)):
            rows = self.dataset.plans(split)
            self.assertEqual(len(rows), size)
            for plan in rows:
                with self.subTest(sample_id=plan.sample_id):
                    candidates = set(plan.candidate_pairs())
                    positive, negative = set(plan.positive_pairs), set(plan.negative_pairs)
                    self.assertFalse(positive & negative)
                    self.assertLessEqual(positive | negative, candidates)
                    self.assertEqual(plan.node_features.shape, (len(plan.space_ids), 74))
                    if not negative:
                        self.assertEqual(split, 'train')
                    totals.update(nodes=len(plan.space_ids), positive=len(positive),
                                  negative=len(negative), unknown=len(candidates - positive - negative))
        self.assertEqual(totals, dict(nodes=10523, positive=10494, negative=10845, unknown=924525))

    def test_keeps_zero_edge_plans_and_translates_access_to_feature_rows(self):
        plans = {plan.sample_id: plan for split in SPLITS for plan in self.dataset.plans(split)}
        for sample_id in ('66', '88'):
            plan = plans[sample_id]
            self.assertFalse(plan.prior_edges)
            self.assertGreater(plan.node_features.shape[0], 0)
        plan = plans['01']
        raw = read_plans_by_id(DATASET / ACCESS)['01']['access']
        decoded = {tuple(sorted((plan.space_ids[i], plan.space_ids[j]))) for i, j in plan.positive_pairs}
        self.assertEqual(decoded, {tuple(sorted(pair)) for pair in raw})

    def test_rejects_group_leakage_even_when_sample_counts_still_match(self):
        plans = {plan.sample_id: plan for split in SPLITS for plan in self.dataset.plans(split)}
        groups = self.freeze['source_groups']
        self.assertEqual(groups['G042'], ['42', '44', '47'])
        partitions = {name: list(ids) for name, ids in self.freeze['partitions'].items()}
        group_member = '42'
        split = next(name for name, ids in partitions.items() if group_member in ids)
        other = next(name for name in SPLITS if name != split)
        replacement = partitions[other][0]
        partitions[split].remove(group_member)
        partitions[other].remove(replacement)
        partitions[split].append(replacement)
        partitions[other].append(group_member)
        with self.assertRaisesRegex(ValueError, 'source group crosses'):
            validate_partitions(plans, groups, partitions)
