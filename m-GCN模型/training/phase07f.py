"""Run the preregistered paired training-strategy comparisons."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
from statistics import median
from tempfile import TemporaryDirectory

import numpy as np
import torch
from torch.nn.functional import dropout

from evaluation.candidate_selection import CandidatePlan, summarize_counts
from evaluation.multidimensional import classification
from evaluation.phase07e import verified_scores
from evaluation.ranking_diagnostics import ValidationRanking
from training.data import DATASET, PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_splits, read_json
from training.engine import load_checkpoint, make_model, save_checkpoint, training_epoch, validation_loss
from training.fusion_selection import unpack_scores, write_json
from training.run import SELECTION_SEEDS, sha256, source_revision
from training.strategy_weights import difficult_pair_statistics, strategy_weights, weighted_epoch


PROTOCOL = 'experiments/07-F训练策略预登记.md'
BASE = {'hidden': 64, 'epochs': 30, 'learning_rate': 0.001, 'beta2': 0.999,
        'dropout': 0.0, 'weight_decay': 0.0, 'balance': 'graph'}
VARIANTS = {
    'baseline': {}, 'lower-lr': {'learning_rate': 0.0005}, 'higher-lr': {'learning_rate': 0.002},
    'adam-beta2': {'beta2': 0.99}, 'dropout': {'dropout': 0.2}, 'weight-decay': {'weight_decay': 0.0001},
    'pair-balanced': {'balance': 'pair'}, 'large-weighted': {'balance': 'large'},
    'small-weighted': {'balance': 'small'}, 'hard-weighted': {'balance': 'hard'},
}


def _snapshot(model):
    return {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}


def _state_hash(state):
    fingerprint = hashlib.sha256()
    for name, tensor in state.items():
        fingerprint.update(name.encode('ascii'))
        fingerprint.update(tensor.numpy().tobytes())
    return fingerprint.hexdigest()


def _train(model, train, val, ranking, config, seed):
    # A nonnegative dropout multiplier commutes with ReLU. This hook leaves the
    # original encoder, its state dict, and inference graph intact.
    if config['dropout']:
        model.first.register_forward_hook(
            lambda module, inputs, output: dropout(output, p=config['dropout'], training=module.training))
    optimizer = torch.optim.Adam(model.parameters(), lr=config['learning_rate'],
                                 betas=(0.9, config['beta2']), weight_decay=config['weight_decay'])
    weights = strategy_weights(train, config['balance'])
    order = list(train)
    shuffle = random.Random(seed)
    best, history = {}, []
    for epoch in range(1, config['epochs'] + 1):
        shuffle.shuffle(order)
        stats = weighted_epoch(model, order, optimizer, weights) if weights else training_epoch(model, order, optimizer)
        if (stats['train_pairs'], stats['optimizer_steps']) != (16421, 88):
            raise ValueError('A training epoch did not use all frozen valid labels and graph updates')
        train_bce = validation_loss(model, train)
        val_bce = validation_loss(model, val)
        metrics = ranking.quick(ranking.predictions(model))
        history.append(stats | {'epoch': epoch, 'train_eval_bce': train_bce, 'val_bce': val_bce,
                                'n_budget': metrics})
        scores = {'recall': metrics['recall'], 'bce': -val_bce,
                  'ap': metrics['average_precision'], 'last': epoch}
        improved = [key for key, score in scores.items() if key not in best or score > best[key]['score']]
        state = _snapshot(model)
        for key in improved:
            best[key] = {'epoch': epoch, 'score': scores[key], 'state': state}
        if epoch in (10, 20, 30):
            print(f'  epoch {epoch}: train BCE={train_bce:.4f}, val BCE={val_bce:.4f}, N recall={metrics["recall"]:.2%}',
                  flush=True)
    return history, best


def _metrics(plans, predictions):
    counts, labels, logits = {}, {}, {}
    for plan in plans:
        sample = plan.sample_id
        logits[sample] = predictions[sample].numpy()
        labels[sample] = plan.labels
        counts[sample], _ = plan.evaluate(logits[sample], 1.0)

    def evaluate(ids):
        return summarize_counts([counts[i] for i in ids]) | {
            'binary': classification(np.concatenate([labels[i] for i in ids]), np.concatenate([logits[i] for i in ids]))
        }

    return {'overall': evaluate(list(counts)), 'by_class': {
        c: evaluate([plan.sample_id for plan in plans if plan.sample_class == c]) for c in ('A', 'B', 'C')},
        'by_source': {plan.source: counts[plan.sample_id] for plan in plans}}


def run_variant(output, metadata, variant, train, val, plans, ranking, dataset, schema, device, reference):
    seed = metadata['seed']
    config = BASE | VARIANTS[variant] | {'initialization_seed': seed}
    if output.exists():
        record = read_json(output / 'run.json')
        if record['metadata'] != metadata or record['config'] != config:
            raise ValueError(f'{output}: saved strategy belongs to a different experiment')
        for row in record['selections'].values():
            if sha256(output / row['checkpoint']) != row['sha256']:
                raise ValueError(f'{output}: saved checkpoint changed')
        print(f'Verified saved {seed}/{variant}', flush=True)
        return record
    torch.manual_seed(seed)
    model = make_model('GCN', schema, config, device)
    initial_hash = _state_hash(_snapshot(model))
    print(f'Training {seed}/{variant}', flush=True)
    history, best = _train(model, train, val, ranking, config, seed)
    with TemporaryDirectory(prefix='.strategy-', dir=output.parent) as tmp:
        stage = Path(tmp) / 'result'
        stage.mkdir()
        selections, difficulty = {}, None
        for rule, row in best.items():
            model.load_state_dict(row['state'])
            predictions = ranking.predictions(model)
            if variant == 'baseline' and rule == 'recall':
                if row['epoch'] != metadata['reference_epoch'] or any(
                        not np.array_equal(score.numpy(), reference[sample]['GCN'])
                        for sample, score in predictions.items()):
                    raise ValueError(f'{seed}: baseline differs from the frozen 07-D scores or epoch')
                difficulty = difficult_pair_statistics(model, train)
            path = stage / f'{rule}.pt'
            save_checkpoint(path, model, 'GCN', schema, config, dataset.seed, dataset.split_sha256, row['epoch'])
            reloaded = ranking.predictions(load_checkpoint(path, dataset, schema, device))
            if any(not torch.equal(score, reloaded[sample]) for sample, score in predictions.items()):
                raise ValueError(f'{path}: restored checkpoint scores differ')
            selections[rule] = {'epoch': row['epoch'], 'checkpoint': path.name, 'sha256': sha256(path),
                                'metrics': _metrics(plans, predictions)}
        record = {'metadata': metadata, 'config': config, 'parameters': sum(p.numel() for p in model.parameters()),
                  'initial_weights_sha256': initial_hash, 'history': history, 'selections': selections,
                  'difficult_training_pairs': difficulty}
        write_json(stage / 'run.json', record)
        stage.rename(output)
    print(f'Saved {seed}/{variant}, recall epoch {selections["recall"]["epoch"]}', flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--seed', required=True, type=int, choices=SELECTION_SEEDS)
    parser.add_argument('--reference-root', type=Path, default=PROJECT.parent / '.venv/gcn-runs')
    args = parser.parse_args()
    os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    device = torch.device('cuda:0')
    if not torch.cuda.is_available():
        raise RuntimeError('The 07-D exact baseline check requires the original CUDA device')
    dataset = ResearchDataset()
    schema = feature_schema()
    train, val = prepare_splits(dataset, device)
    if (len(train), len(val), sum(b.labels.numel() for b in train)) != (88, 10, 16421):
        raise ValueError('Unexpected frozen partition or label counts')
    plans = [CandidatePlan.from_batch(batch, schema, dataset.source_group(batch.plan.sample_id), RULE_FAMILY)
             for batch in val]
    root = args.reference_root.resolve()
    references, cache_hash, scores = verified_scores(root / 'phase07d-fusion', root, dataset, val, plans)
    reference = unpack_scores(scores, plans, args.seed)
    ranking = ValidationRanking(val)
    implementation = source_revision()
    implementation['source_sha256'].update({path: sha256(PROJECT / path) for path in (
        PROTOCOL, 'training/phase07f.py', 'training/strategy_weights.py', 'training/fusion_selection.py',
        'evaluation/phase07e.py', 'evaluation/candidate_selection.py', 'evaluation/multidimensional.py')})
    flavor = {label: [batch for batch in train if batch.plan.sample_class == label] for label in ('A', 'B', 'C')}
    sizes = {batch.plan.sample_id: len(batch.plan.space_ids) for batch in train}
    split = read_json(DATASET / 'splits.json')
    metadata = {
        'seed': args.seed, 'split_sha256': dataset.split_sha256, 'asset_sha256': split['assets_sha256'],
        'environment': {'python': platform.python_version(), 'torch': str(torch.__version__), 'numpy': np.__version__,
                        'device': str(device), 'hardware': torch.cuda.get_device_name(device)},
        'validation_ids': [plan.sample_id for plan in plans], 'implementation': implementation,
        'training_partition': {label: {'sample_ids': [batch.plan.sample_id for batch in rows],
                                       'pairs': sum(batch.labels.numel() for batch in rows)}
                               for label, rows in flavor.items()},
        'training_nodes': sizes, 'training_node_median': median(sizes.values()),
        'reference_epoch': references[args.seed]['GCN']['epoch'], 'prediction_cache_sha256': cache_hash,
    }
    seed_path = args.output.resolve() / str(args.seed)
    seed_path.mkdir(parents=True, exist_ok=True)
    baseline_hash = None
    for variant in VARIANTS:
        record = run_variant(seed_path / variant, metadata, variant, train, val, plans,
                             ranking, dataset, schema, device, reference)
        if baseline_hash is None:
            baseline_hash = record['initial_weights_sha256']
        if record['initial_weights_sha256'] != baseline_hash or record['parameters'] != 17281:
            raise ValueError(f'{variant}: paired initialization or architecture differs from baseline')


if __name__ == '__main__':
    main()
