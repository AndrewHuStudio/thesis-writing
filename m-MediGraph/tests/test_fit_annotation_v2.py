"""Regression checks for V2 input isolation and semantic replay."""
import json
import unittest

import numpy as np

from training.data import DATASET, ResearchDataset, read_json
from training.fit_annotation_v2 import encode_plan


class AnnotationFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.decisions = read_json(DATASET / 'semantic_decisions.json')
        cls.plan = next(p for p in ResearchDataset().plans('train')
                        if p.sample_id not in cls.decisions['region_review'])
        with (DATASET / 'space_semantics.jsonl').open(encoding='utf-8') as stream:
            rows = map(json.loads, stream)
            cls.spaces = [dict(id=r['space_id'], **r['raw']) for r in rows
                          if r['sample_id'] == cls.plan.sample_id]

    def setUp(self):
        self.annotation = {'schema': 'outpatient.annotation.v2',
                           'metadata': {'sample_id': self.plan.sample_id},
                           'spaces': [dict(row) for row in self.spaces]}

    def encode(self):
        return encode_plan(self.plan, self.annotation, {}, self.decisions)

    def test_rebuild_does_not_read_retrospective_labels(self):
        self.annotation.update(enrichment={'known': 'invalid'}, relations=[{'type': 'access'}])
        plan = self.encode()
        self.assertIsNot(plan.node_features, self.plan.node_features)
        np.testing.assert_array_equal(plan.node_features, self.plan.node_features)
        self.assertEqual(plan.positive_pairs, self.plan.positive_pairs)
        self.assertEqual(plan.negative_pairs, self.plan.negative_pairs)

    def test_refuse_different_feature_matrix(self):
        row = self.annotation['spaces'][0]
        row['level'] = 'room' if row['level'] == 'open_space' else 'open_space'
        with self.assertRaisesRegex(ValueError, 'features'):
            self.encode()

    def test_refuse_duplicate_ids(self):
        self.annotation['spaces'].append(self.spaces[0])
        with self.assertRaisesRegex(ValueError, 'spaces'):
            self.encode()

    def test_refuse_mismatched_sample(self):
        self.annotation['metadata']['sample_id'] = 'other'
        with self.assertRaisesRegex(ValueError, 'identity'):
            self.encode()


if __name__ == '__main__':
    unittest.main()
