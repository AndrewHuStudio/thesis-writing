"""Regression tests for semantic-only message edges and structural comparison."""

from collections import Counter
import unittest

import numpy as np

from prior_metrics_p1 import compare_plan, propagation
from prior_rules_p1 import BACKBONE_CAP, RULE_FAMILY, Space, build_edges, degree_cap, matching_rule


def space(use, zone='Z02', scope='outpatient', known='confirmed', level='room'):
    return Space(use, level, known, scope, zone)


class PriorRulesTest(unittest.TestCase):
    def test_same_zone_uses_complementary_types(self):
        spaces = [space('hall'), space('consultation'), space('consultation'), space('nurse_station'), space('office')]
        edges, _ = build_edges(spaces)
        self.assertEqual(edges, [(0, 1, 'waiting_care'), (0, 2, 'waiting_care'),
                                 (1, 3, 'clinical_support'), (2, 3, 'clinical_support')])

    def test_cross_zone_requires_business_compatibility_and_a_workflow(self):
        clinic = space('consultation')
        self.assertEqual(matching_rule(clinic, space('imaging', 'Z03', 'shared_medical_technical')), 'diagnostic_referral')
        self.assertEqual(matching_rule(clinic, space('treatment', 'Z04')), 'treatment_referral')
        self.assertIsNone(matching_rule(clinic, space('imaging', 'Z03', 'inpatient')))
        self.assertIsNone(matching_rule(clinic, space('imaging', 'Z03', 'unknown')))
        self.assertIsNone(matching_rule(clinic, space('toilet', 'Z03')))

    def test_unknown_values_and_background_do_not_supply_affinity(self):
        hall = space('hall', 'unknown', 'unknown')
        self.assertIsNone(matching_rule(hall, space('consultation', 'unknown', 'unknown')))
        self.assertIsNone(matching_rule(space('corridor'), space('courtyard')))
        self.assertIsNone(matching_rule(space('corridor'), space('consultation', scope='not_applicable')))
        self.assertIsNone(matching_rule(space('corridor'), space('consultation', level='landscape')))
        self.assertIsNone(matching_rule(space('hall'), space('consultation', known='unknown')))
        self.assertEqual(matching_rule(space('corridor'), space('unknown', known='unknown')), 'zone_corridor')
        self.assertIsNone(matching_rule(space('corridor'), space('unknown', scope='unknown', known='unknown')))

    def test_traffic_connects_interfaces_without_crossing_infection_boundary(self):
        backbone = space('corridor', 'Z14', 'shared_public_service', level='open_space')
        core = space('vertical_core', 'Z14', 'shared_public_service', level='core_block')
        self.assertEqual(matching_rule(backbone, core), 'backbone')
        self.assertEqual(matching_rule(backbone, space('hall', 'Z01', 'unknown')), 'zone_interface')
        self.assertIsNone(matching_rule(backbone, space('consultation')))
        self.assertIsNone(matching_rule(backbone, space('corridor', 'Z07', 'infectious_outpatient')))
        a = space('corridor', 'Z07', 'infectious_outpatient')
        self.assertEqual(matching_rule(a, space('consultation', 'Z07', 'infectious_outpatient')), 'zone_corridor')
        self.assertIsNone(matching_rule(a, space('consultation', 'Z07', 'unknown')))
        self.assertEqual(matching_rule(space('corridor', 'unknown'), space('consultation')), 'scoped_corridor')
        self.assertIsNone(matching_rule(space('vertical_core', 'unknown'), space('consultation')))

    def test_large_equivalent_group_is_not_split_to_meet_cap(self):
        count = degree_cap(space('hall'), 'local') + 1
        edges, trimmed = build_edges([space('hall')] + [space('consultation')] * count)
        self.assertEqual(edges, [])
        self.assertEqual(trimmed['local'], count)

    def test_backbone_cap_is_bounded_and_applies_to_both_roles(self):
        core = space('vertical_core', 'Z14', 'shared_public_service', level='core_block')
        corridor = space('corridor', 'Z14', 'shared_public_service', level='open_space')
        spaces = [core] + [corridor] * BACKBONE_CAP
        edges, _ = build_edges(spaces)
        self.assertEqual(len(edges), BACKBONE_CAP)
        self.assertEqual({rule for _, _, rule in edges}, {'backbone'})
        edges, trimmed = build_edges(spaces + [corridor])
        self.assertFalse(edges)
        self.assertEqual(trimmed['circulation'], BACKBONE_CAP + 1)

    def test_permutation_changes_indices_only_and_caps_hold(self):
        spaces = [space('corridor'), space('hall'), space('consultation'), space('consultation'),
                  space('registration', 'Z01'), space('imaging', 'Z03', 'shared_medical_technical')]
        order = [5, 3, 1, 4, 0, 2]
        edges, _ = build_edges(spaces)
        remapped, _ = build_edges([spaces[i] for i in order])
        self.assertEqual(edges, sorted((*sorted((order[a], order[b])), rule) for a, b, rule in remapped))
        degrees = Counter((endpoint, RULE_FAMILY[rule]) for a, b, rule in edges for endpoint in (a, b))
        self.assertTrue(all(count <= degree_cap(spaces[node], family) for (node, family), count in degrees.items()))

    def test_structural_comparison_includes_isolates_and_duplicate_context(self):
        spaces = [space('hall'), space('consultation'), space('consultation'), space('courtyard', 'not_applicable')]
        features = np.asarray([[1, 0], [0, 1], [0, 1], [0, 0]], dtype=np.uint8)
        edges, trimmed = build_edges(spaces)
        stats = compare_plan(spaces, edges, features, trimmed)
        self.assertEqual((stats['prior']['edges'], stats['prior']['components'], stats['prior']['isolated_nodes']), (2, 2, 1))
        self.assertEqual(stats['complete']['edges'], 6)
        self.assertEqual(stats['prior']['context']['repeated_pairs'], 1)
        self.assertEqual(stats['prior']['context']['separated_repeated_pairs']['normalized_2hop'], 0)
        self.assertEqual(stats['complete']['context']['separated_repeated_pairs']['neighbor_ids'], 1)
        self.assertEqual(stats['complete']['context']['separated_repeated_pairs']['normalized_1hop'], 0)

    def test_propagation_self_loop_keeps_isolated_features(self):
        matrix = np.asarray([[1, 0], [0, 1], [1, 1]], dtype=np.uint8)
        result = propagation(matrix, [[1], [0], []], np.asarray([1, 1, 0]))
        np.testing.assert_allclose(result, [[.5, .5], [.5, .5], [1, 1]])


if __name__ == '__main__':
    unittest.main()
