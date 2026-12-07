import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import torch

from evaluation.relation_metrics import evaluate
from evaluation.ranking_diagnostics import ValidationRanking
from models.relation import Frequency, RelationNetwork, normalized_adjacency
from training.data import ResearchDataset, ResearchPlan, pair_tensor, prepare_plan, prepare_splits
from training.engine import fit, load_checkpoint, save_checkpoint


CPU = torch.device('cpu')
SCHEMA = {'features': 74, 'use_range': (0, 42), 'zone_range': (59, 74), 'zone_not_applicable': 14}
CONFIG = {'hidden': 64, 'learning_rate': 0.001, 'epochs': 2, 'frequency_strength': 4.0}


def batch(columns, *, edges=(), positive=(), negative=()):
    features = np.zeros((len(columns), 74), dtype=np.uint8)
    for row, active in enumerate(columns):
        features[row, list(active)] = 1
    plan = ResearchPlan('example', 'A', tuple(map(str, range(len(columns)))), features,
                        edges, positive, negative)
    return prepare_plan(plan, CPU)


class RelationTrainingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)

    def test_identical_encoders_when_prior_has_no_edges_and_symmetric_decoder(self):
        torch.manual_seed(23)
        mlp = RelationNetwork(74, 64, use_graph=False)
        gcn = RelationNetwork(74, 64, use_graph=True)
        gcn.load_state_dict(mlp.state_dict())
        example = batch(((0,), (1,), (0,)))
        torch.testing.assert_close(example.adjacency, torch.eye(3))
        graph_embeddings = gcn.encode(example.features, example.adjacency)
        torch.testing.assert_close(graph_embeddings, mlp.encode(example.features, None))
        torch.testing.assert_close(graph_embeddings[0], graph_embeddings[2])
        pairs = example.candidates()
        self.assertTrue(torch.equal(gcn.score_pairs(graph_embeddings, pairs),
                                    gcn.score_pairs(graph_embeddings, pairs.flip(1))))
        self.assertEqual(sum(p.numel() for p in gcn.parameters()), 17281)

    def test_adjacency_preserves_isolate_and_propagates_on_a_nonempty_graph(self):
        adjacency = normalized_adjacency(3, ((0, 1, 'example'),), CPU)
        expected = torch.tensor([[0.5, 0.5, 0], [0.5, 0.5, 0], [0, 0, 1]])
        torch.testing.assert_close(adjacency, expected)
        model = RelationNetwork(74, 64, use_graph=True)
        example = batch(((0,), (1,), (2,)), edges=((0, 1, 'example'),))
        with_graph = model.encode(example.features, adjacency)
        without_graph = model.encode(example.features, torch.eye(3))
        torch.testing.assert_close(with_graph[2], without_graph[2])
        self.assertFalse(torch.equal(with_graph[:2], without_graph[:2]))

    def test_frequency_smoothing_and_both_levels_of_backoff(self):
        train = batch(((0,), (1,)), positive=((0, 1),))
        unseen = batch(((0,), (1,), (1, 42), (2,)))
        model = Frequency(slice(0, 42), 4)
        model.fit((train,))
        encoding = model.encode(unseen.features, None)
        pairs = pair_tensor(((0, 1), (0, 2), (0, 3), (1, 0)), CPU)
        torch.testing.assert_close(model.score_pairs(encoding, pairs).sigmoid(),
                                   torch.tensor([59 / 75, 11 / 15, 2 / 3, 59 / 75]))
        self.assertEqual(model.state_dict()['labeled'], 1)

    def test_ties_are_fractional_and_unknowns_do_not_count_as_false_positives(self):
        class Tied:
            def encode(self, features, adjacency):
                return features

            def score_pairs(self, encoding, pairs):
                return torch.zeros(len(pairs))

        example = batch(((0, 59), (1, 60), (2, 59)), positive=((0, 1),), negative=((0, 2),))
        metrics, _ = evaluate(Tied(), (example,), 1 / 3, SCHEMA)
        overall = metrics['overall']
        self.assertEqual((overall['candidates'], overall['labeled'], overall['budget']), (3, 2, 1))
        self.assertAlmostEqual(overall['binary_bce'], math.log(2))
        self.assertAlmostEqual(overall['recall'], 1 / 3)
        self.assertAlmostEqual(overall['precision'], 1 / 2)
        self.assertAlmostEqual(overall['node_coverage'], 2 / 3)
        self.assertAlmostEqual(overall['unknown_share'], 1 / 3)
        self.assertAlmostEqual(overall['cross_zone_recall'], 1 / 3)
        self.assertIsNone(metrics['by_class']['B']['recall'])

    def test_fit_updates_neural_weights_and_uses_each_training_label_once_per_epoch(self):
        train = batch(((0,), (1,), (2,)), positive=((0, 1),), negative=((0, 2),))
        val = batch(((3,), (4,), (5,)), positive=((0, 1),), negative=((1, 2),))
        torch.manual_seed(29)
        model = RelationNetwork(74, 64, use_graph=False)
        before = [p.detach().clone() for p in model.parameters()]
        epoch, history = fit(model, (train,), (val,), CONFIG, 29)
        self.assertTrue(any(not torch.equal(a, b) for a, b in zip(before, model.parameters(), strict=True)))
        self.assertEqual([row['train_pairs'] for row in history], [2, 2])
        self.assertEqual([row['optimizer_steps'] for row in history], [1, 1])
        self.assertEqual(history[epoch - 1]['val_bce'], min(row['val_bce'] for row in history))

    def test_checkpoint_rejects_a_different_frozen_split(self):
        model = Frequency(slice(0, 42), 4)
        model.fit((batch(((0,), (1,)), positive=((0, 1),)),))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Frequency.pt'
            save_checkpoint(path, model, 'Frequency', SCHEMA, CONFIG, 29, 'original', None)
            dataset = SimpleNamespace(seed=29, split_sha256='different')
            with self.assertRaisesRegex(ValueError, 'frozen data'):
                load_checkpoint(path, dataset, SCHEMA, CPU)

    def test_formal_fit_uses_full_candidate_recall_and_keeps_the_earliest_tied_epoch(self):
        example = batch(((0,), (1,), (2,), (3,)), positive=((0, 1),), negative=((0, 2),))
        model = RelationNetwork(74, 64, use_graph=True)
        parameter = next(model.parameters())
        ranking = ValidationRanking((example,))
        # The known positive beats the known negative in both rankings. Unknowns displace it in epoch 1.
        missed = torch.tensor([1., 0., 3., 3., 3., 3.])
        selected = torch.tensor([3., 0., 2., 2., 2., 2.])

        def mark_epoch(*args):
            with torch.no_grad():
                parameter.add_(1)
            return {'train_pairs': 2}

        original = parameter.detach().clone()
        with (patch('training.engine.training_epoch', side_effect=mark_epoch),
              patch('training.engine.validation_loss', side_effect=(0.1, 0.2, 0.3)),
              patch.object(ranking, 'predictions', side_effect=({'example': scores}
                           for scores in (missed, selected, selected)))):
            epoch, history = fit(model, (example,), (example,), CONFIG | {'epochs': 3}, 29,
                                 validation_ranking=ranking)
        self.assertEqual(epoch, 2)
        self.assertEqual([row['validation_budget']['recall'] for row in history], [0, 1, 1])
        torch.testing.assert_close(parameter, original + 2)

    def test_frozen_split_loader_does_not_allow_validation_ids_into_training(self):
        dataset = ResearchDataset()
        val_id = dataset.plans('val')[0].sample_id
        with self.assertRaisesRegex(ValueError, 'frozen train partition'):
            prepare_splits(dataset, CPU, (val_id,), (val_id,))
