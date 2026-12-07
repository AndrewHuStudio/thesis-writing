"""Regression tests for Phase 05-A binary supervision ranges."""

import unittest

from build_access_p1 import supervision_pairs


class TestSupervisionScope(unittest.TestCase):
    def test_absent_pairs_outside_reviewed_areas_are_unsupervised(self):
        positive, negative = supervision_pairs(
            [['S001', 'S002'], ['S003', 'S004']],
            [{'space_ids': ['S001', 'S002', 'S003']}],
        )
        self.assertEqual(positive, {('S001', 'S002'), ('S003', 'S004')})
        self.assertEqual(negative, {('S001', 'S003'), ('S002', 'S003')})

    def test_overlapping_areas_do_not_extend_the_supervision_domain(self):
        positive, negative = supervision_pairs(
            [['S002', 'S001']],
            [{'space_ids': ['S002', 'S001']}, {'space_ids': ['S003', 'S002']}],
        )
        self.assertEqual(positive, {('S001', 'S002')})
        self.assertEqual(negative, {('S002', 'S003')})

    def test_a_plan_without_a_reviewed_area_has_no_negative_pairs(self):
        positive, negative = supervision_pairs([['S001', 'S002']], [])
        self.assertEqual(positive, {('S001', 'S002')})
        self.assertEqual(negative, set())


if __name__ == '__main__':
    unittest.main()
