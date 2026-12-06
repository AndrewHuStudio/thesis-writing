"""Checks for target isolation, slot equivariance, matching and boundary constraints."""
from pathlib import Path
import os
import sys
import unittest

os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from legacy.boundary_layout.data import prepare_inputs, prepare_layout, ProgramMeanBaseline, move_sample
from legacy.boundary_layout.evaluation import score_layout
from legacy.boundary_layout.loss import constraint_terms, generate, supervised_loss, objective
from legacy.boundary_layout.model import BoundaryLayoutModel, spatial_slots


def fixture():
    features = np.zeros((2, 50))
    features[:, [0, 43, 49]] = 1
    polygons = [[[.15, .15], [.35, .15], [.35, .35], [.15, .35]],
                [[.65, .65], [.85, .65], [.85, .85], [.65, .85]]]
    return {'plan_id': 'fixture', 'node_ids': ['A', 'B'],
            'inputs': {'node_features': features.tolist(),
                       'boundary': [{'outer': [[0, 0], [1, 0], [1, 1], [0, 1]]}]},
            'targets': {'boxes': [[.25, .25, .2, .2], [.75, .75, .2, .2]], 'polygons': polygons},
            'masks': {'layout': [True, True], 'function': [True, True], 'known_single_room': [True, True]},
            'metadata': [{'name': 'A'}, {'name': 'B'}], 'coordinate_frame': {}}


class LayoutChecks(unittest.TestCase):
    def test_targets_names_and_ids_do_not_enter_inputs(self):
        source = fixture()
        first = prepare_inputs(source)
        source['targets'] = {'boxes': [[999] * 4] * 2}
        source['node_ids'] = ['changed', 'also_changed']
        source['metadata'] = [{'name': 'changed'}] * 2
        second = prepare_inputs(source)
        for key in first:
            torch.testing.assert_close(first[key], second[key])

    def test_identical_input_slots_are_matched_for_supervision_and_evaluation(self):
        sample = prepare_layout(fixture())
        swapped = sample['target'].flip(0)
        self.assertAlmostEqual(float(supervised_loss(sample, swapped)), 0., places=6)
        scored = score_layout(sample, swapped)
        self.assertAlmostEqual(scored['metrics']['fine_rooms_box_iou'], 1., places=6)
        self.assertEqual(scored['prediction_index_for_reference'], [1, 0])

    def test_model_is_equivariant_given_permuted_slots(self):
        inputs = prepare_inputs(fixture())
        model = BoundaryLayoutModel(hidden=16)
        with torch.no_grad():
            model.output.weight.normal_(std=.02)
        anchors, noise = spatial_slots(inputs, torch.Generator().manual_seed(7))
        expected = model(inputs, anchors, noise)
        changed = dict(inputs, x=inputs['x'].flip(0))
        result = model(changed, anchors.flip(0), noise.flip(0))
        torch.testing.assert_close(expected.flip(0), result)
        bounds_min, bounds_max = expected[:, :2] - expected[:, 2:] / 2, expected[:, :2] + expected[:, 2:] / 2
        self.assertTrue((bounds_min >= 0).all() and (bounds_max <= inputs['extent']).all())

    def test_holes_and_overlapping_rooms_receive_positive_penalties(self):
        source = fixture()
        source['inputs']['boundary'][0]['holes'] = [[[.4, .4], [.6, .4], [.6, .6], [.4, .6]]]
        inputs = prepare_inputs(source)
        prediction = torch.tensor([[.5, .5, .1, .1], [.5, .5, .1, .1]], requires_grad=True)
        outside, overlap = constraint_terms(inputs, prediction)
        self.assertGreater(float(outside.detach()), 0)
        self.assertGreater(float(overlap.detach()), 0)
        (outside + overlap).backward()
        self.assertTrue(torch.isfinite(prediction.grad).all())

    def test_generation_works_with_inputs_only_and_fixed_seed(self):
        source = fixture()
        source.pop('targets')
        inputs = prepare_inputs(source)
        model = BoundaryLayoutModel(hidden=16)
        first, selection = generate(model, inputs, candidates=2)
        second, repeated = generate(model, inputs, candidates=2)
        torch.testing.assert_close(first, second)
        self.assertEqual(selection, repeated)
        self.assertFalse(selection['selection_uses_reference_layout'])

    def test_each_candidate_fits_an_achievable_area_without_changing_unknown_slots(self):
        source = fixture()
        source['inputs']['boundary'] = [{'outer': [[0, 0], [1, 0], [1, .2], [0, .2]]}]
        model = BoundaryLayoutModel(hidden=16)
        with torch.no_grad():
            model.output.bias[2:] = torch.tensor([-7., 1.])
        original = prepare_inputs(source)
        anchors, noise = spatial_slots(original, torch.Generator().manual_seed(7))
        prior = model(original, anchors, noise)
        source['inputs'].update(brief_area_ranges_m2={'B': [12, 18]}, boundary_span_m=10)
        current = model(prepare_inputs(source), anchors, noise)
        torch.testing.assert_close(current[0], prior[0], atol=0, rtol=0)
        self.assertAlmostEqual(float(current[1, 2:].prod().detach()) * 100, 12., places=4)
        self.assertTrue(torch.all(current[1, 2:] <= original['extent'] + 1e-6))

    def test_invalid_geometry_mask_is_respected(self):
        source = fixture()
        source['masks']['layout'][1] = False
        sample = prepare_layout(source)
        prediction = sample['target'].clone()
        prediction[1] = torch.tensor([.01, .01, .001, .001])
        self.assertAlmostEqual(float(supervised_loss(sample, prediction)), 0., places=6)
        baseline = ProgramMeanBaseline().fit([sample])
        self.assertTrue(torch.isfinite(baseline.predict(sample['inputs'])).all())

    @unittest.skipUnless(torch.cuda.is_available(), 'CUDA unavailable')
    def test_gpu_training_supports_deterministic_backward_and_reload(self):
        device = 'cuda:1' if torch.cuda.device_count() > 1 else 'cuda:0'
        sample = prepare_layout(fixture(), resolution=24)
        move_sample(sample, device)
        model = BoundaryLayoutModel(hidden=16).to(device)
        anchors, noise = spatial_slots(sample['inputs'], torch.Generator(device=device).manual_seed(7))
        previous = torch.are_deterministic_algorithms_enabled()
        torch.use_deterministic_algorithms(True)
        try:
            loss = objective(sample, model(sample['inputs'], anchors, noise))
            loss.backward()
            self.assertTrue(all(p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters()))
            restored = BoundaryLayoutModel(hidden=16).to(device)
            restored.load_state_dict(model.state_dict())
            first, _ = generate(model, sample['inputs'], candidates=2)
            second, _ = generate(restored, sample['inputs'], candidates=2)
            torch.testing.assert_close(first, second, atol=0, rtol=0)
        finally:
            torch.use_deterministic_algorithms(previous)


if __name__ == '__main__':
    torch.set_num_threads(2)
    unittest.main()
