"""Regression checks for the Phase 04 feature contract."""

from io import StringIO
import json
import unittest

import numpy as np

from encode_nodes_p1 import DATASET, active_columns, encode_rows, feature_layout, read_json


class EncodeNodesTest(unittest.TestCase):
    def setUp(self):
        self.blocks, self.columns = feature_layout(read_json(DATASET / 'taxonomy.json'))

    def test_unknown_block_and_explicit_not_applicable(self):
        row = dict.fromkeys(self.columns, 'unknown')
        self.assertEqual(active_columns(row, self.columns, '01/S001'), [])
        row.update(level='room', scope='not_applicable', functional_zone='not_applicable')
        self.assertEqual(
            active_columns(row, self.columns, '01/S001'),
            [self.columns['level']['room'], self.columns['scope']['not_applicable'],
             self.columns['functional_zone']['not_applicable']],
        )

    def test_known_use_and_function_confirmation_are_independent(self):
        row = dict.fromkeys(self.columns, 'unknown')
        row['type'] = 'auxiliary_room'
        self.assertEqual(active_columns(row, self.columns, '01/S001'), [self.columns['type']['auxiliary_room']])
        row['known'] = 'confirmed'
        self.assertEqual(active_columns(row, self.columns, '01/S001'),
                         [self.columns['type']['auxiliary_room'], self.columns['known']['confirmed']])

    def test_reads_only_five_fields_and_preserves_stable_space_ids(self):
        row = {**dict.fromkeys(self.columns, 'unknown'), 'scope': 'outpatient', 'level': 'room',
               'sample_id': '01', 'space_id': 'S009'}
        inputs = [{'sample_id': '01', 'annotation_counts': {'nodes': 1}, 'floor': '二层'}]
        matrix = np.zeros((1, 74), dtype=np.uint8)
        baseline = encode_rows(StringIO(json.dumps(row)), inputs, self.columns, matrix)
        amended_matrix = np.zeros_like(matrix)
        row.update(department='retired', group_id='retired', access_attribute='retired',
                   floor='未知', relations=[{'type': 'access'}], polygon_px=[[0, 0]])
        amended = encode_rows(StringIO(json.dumps(row)), inputs, self.columns, amended_matrix)
        self.assertEqual(baseline, [{'sample_id': '01', 'row_start': 0, 'row_stop': 1, 'space_ids': ['S009']}])
        self.assertEqual(amended, baseline)
        np.testing.assert_array_equal(matrix, amended_matrix)

    def test_invalid_or_missing_category_raises(self):
        row = dict.fromkeys(self.columns, 'unknown')
        for code in ('invented_scope', None):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, 'scope'):
                active_columns({**row, 'scope': code}, self.columns, '01/S001')

    def test_duplicate_space_id_is_rejected(self):
        row = {**dict.fromkeys(self.columns, 'unknown'), 'sample_id': '01', 'space_id': 'S001'}
        stream = StringIO((json.dumps(row) + '\n') * 2)
        samples = [{'sample_id': '01', 'annotation_counts': {'nodes': 2}}]
        with self.assertRaisesRegex(ValueError, 'duplicate node'):
            encode_rows(stream, samples, self.columns, np.zeros((2, 74), dtype=np.uint8))


if __name__ == '__main__':
    unittest.main()
