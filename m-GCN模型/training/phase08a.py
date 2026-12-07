"""Fit within each frozen outer pool and archive untouched fold-out predictions."""

import argparse
import os
from pathlib import Path
import platform
import random
from tempfile import TemporaryDirectory

import numpy as np
import torch
from torch.nn.functional import cosine_similarity, dropout

from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import score_candidate_chunks
from training.data import DATASET, PROJECT, ResearchDataset, feature_schema, prepare_plan, read_json
from training.engine import fit, load_checkpoint, make_model, save_checkpoint, training_epoch
from training.fusion_selection import write_json
from training.nested_partitions import nested_partitions
from training.run import SELECTION_SEEDS, sha256, source_revision


PROTOCOL = 'experiments/08-A五折稳健性与差异诊断协议.md'
FOLDS_SHA256 = '672097f182e3176924ccdeaaE5ce3df67f0d0d1756a8d8a595240f7bc03c1578'.lower()
CONFIG = {'hidden': 64, 'epochs': 30, 'learning_rate': 0.001, 'frequency_strength': 4.0, 'budget_per_node': 1.0}
NEURAL = {'MLP': ('MLP', 0.0), 'GCN': ('GCN', 0.0), 'GCN_dropout': ('GCN', 0.2)}


def seeded_model(name, config, seed, schema, device):
    torch.manual_seed(seed)
    model = make_model(name, schema, config, device)
    if config['dropout']:
        # Nonnegative dropout multipliers commute with the first ReLU.
        model.first.register_forward_hook(
            lambda module, inputs, output: dropout(output, p=config['dropout'], training=module.training))
    return model


def fit_refit(label, seed, batches, ranking, schema, device):
    name, rate = NEURAL[label]
    config = CONFIG | {'dropout': rate, 'initialization_seed': seed}
    model = seeded_model(name, config, seed, schema, device)
    epoch, trace = fit(model, batches['inner_fit'], batches['inner_val'], config, seed, validation_ranking=ranking)
    model = seeded_model(name, config, seed, schema, device)
    order, rng = list(batches['outer_fit']), random.Random(seed)
    optimizer = torch.optim.Adam(model.parameters(), lr=config['learning_rate'])
    refit = []
    for _ in range(epoch):
        rng.shuffle(order)
        refit.append(training_epoch(model, order, optimizer))
    model.eval()
    return name, model, config, epoch, trace, refit


@torch.inference_mode()
def similarities(model, batches, *, raw):
    output = {}
    for batch in batches:
        a, x = batch.adjacency, batch.features
        if raw:
            ax = a @ x
            states = {'X': x, 'AX': ax, 'A2X': a @ ax}
        else:
            h = model.first(a @ x).relu()
            ah = a @ h
            states = {'H': h, 'AH': ah, 'Z': model.second(ah)}
        i, j = batch.pairs.T
        for name, features in states.items():
            output.setdefault(name, []).append(cosine_similarity(features[i], features[j], dim=-1).cpu().numpy())
    return {key: np.concatenate(rows) for key, rows in output.items()}


def save_verified(model, name, config, epoch, file, dataset, schema, device, assessment):
    predictions = ValidationRanking(assessment).predictions(model)
    save_checkpoint(file, model, name, schema, config, dataset.seed, dataset.split_sha256, epoch)
    restored = load_checkpoint(file, dataset, schema, device)
    if isinstance(restored, torch.nn.Module):
        restored.eval()
    for batch in assessment:
        _, reverse = score_candidate_chunks(restored, batch, reverse=True)
        if not torch.equal(reverse, predictions[batch.plan.sample_id]):
            raise ValueError(f'{file}: restored prediction differs for {batch.plan.sample_id}')
    return restored, np.concatenate([scores.numpy() for scores in predictions.values()])


def fit_fold(directory, fold, pool, dataset, schema, device, provenance):
    if directory.exists():
        record = read_json(directory / 'fold.json')
        if record['provenance'] != provenance or record['fold'] != fold:
            raise ValueError(f'{directory}: existing fold belongs to a different protocol')
        for name, fingerprint in record['files_sha256'].items():
            if sha256(directory / name) != fingerprint:
                raise ValueError(f'{directory / name}: archived file changed')
        print(f'Verified completed fold {fold["fold"]}', flush=True)
        return
    plans = {i: prepare_plan(pool[i], device) for i in pool}
    batches = {name: [plans[i] for i in row['ids']] for name, row in fold['partitions'].items()}
    ranking = ValidationRanking(batches['inner_val'])
    assessment = batches['outer_assessment']
    offset_scores = similarities(None, assessment, raw=True)
    predictions, fitted = {}, {}
    with TemporaryDirectory(prefix='.phase08a-', dir=directory.parent) as tmp:
        staged = Path(tmp) / 'result'
        staged.mkdir()
        frequency = make_model('Frequency', schema, CONFIG, device)
        frequency.fit(batches['outer_fit'])
        if frequency.state_dict()['labeled'] != fold['partitions']['outer_fit']['effective_pairs']:
            raise ValueError('Frequency did not use the complete outer fit pool')
        _, predictions['Frequency'] = save_verified(frequency, 'Frequency', CONFIG, None, staged / 'Frequency.pt',
                                                   dataset, schema, device, assessment)
        for seed in SELECTION_SEEDS:
            for label in NEURAL:
                print(f'Fold {fold["fold"]}, {seed}/{label}', flush=True)
                name, model, config, epoch, trace, refit = fit_refit(label, seed, batches, ranking, schema, device)
                key = f'{seed}_{label}'
                file = staged / f'{key}.pt'
                restored, predictions[key] = save_verified(model, name, config, epoch, file, dataset,
                                                           schema, device, assessment)
                if any(row['train_pairs'] != fold['partitions']['inner_fit']['effective_pairs'] for row in trace):
                    raise ValueError('Inner fitting did not use the expected labels')
                if any(row['train_pairs'] != fold['partitions']['outer_fit']['effective_pairs'] for row in refit):
                    raise ValueError('Outer refit did not use the expected labels')
                fitted[key] = {'checkpoint': file.name, 'epoch': epoch, 'config': config,
                               'inner_history': trace, 'refit_history': refit}
                if label == 'GCN':
                    offset_scores.update({f'{seed}_{name}': vector
                                          for name, vector in similarities(restored, assessment, raw=False).items()})
                print(f'  selected {epoch} epochs on inner validation; refit and assessment archived', flush=True)
        np.savez_compressed(staged / 'logits.npz', **predictions)
        np.savez_compressed(staged / 'similarities.npz', **offset_scores)
        layout = [{'id': batch.plan.sample_id, 'space_ids': list(batch.plan.space_ids),
                   'candidates': len(batch.plan.space_ids) * (len(batch.plan.space_ids) - 1) // 2,
                   'known_pairs': int(batch.labels.numel())} for batch in assessment]
        write_json(staged / 'fold.json', {'fold': fold, 'layout': layout, 'fitted': fitted, 'provenance': provenance,
                                        'files_sha256': {file.name: sha256(file) for file in sorted(staged.iterdir())}})
        staged.rename(directory)


def run(manifest_path, output):
    if sha256(manifest_path) != FOLDS_SHA256:
        raise ValueError('Expected the frozen 07-E outer fold manifest')
    os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    device = torch.device('cuda:0')
    dataset, schema = ResearchDataset(), feature_schema()
    pool, folds = nested_partitions(dataset, read_json(manifest_path))
    implementation = source_revision()['source_sha256']
    implementation.update({name: sha256(PROJECT / name) for name in (
        PROTOCOL, 'training/phase08a.py', 'training/nested_partitions.py', 'evaluation/grouped_folds.py',
        'evaluation/candidate_selection.py')})
    provenance = {'split_sha256': dataset.split_sha256, 'folds_sha256': FOLDS_SHA256,
                  'assets_sha256': read_json(DATASET / 'splits.json')['assets_sha256'], 'source_sha256': implementation,
                  'python': platform.python_version(), 'torch': str(torch.__version__),
                  'numpy': np.__version__, 'hardware': torch.cuda.get_device_name(device),
                  'seeds': list(SELECTION_SEEDS), 'config': CONFIG}
    output.mkdir(parents=True, exist_ok=True)
    manifest = {'provenance': provenance, 'folds': folds}
    index = output / 'partitions.json'
    if index.exists() and read_json(index) != manifest:
        raise ValueError('Choose an output directory for this protocol')
    if not index.exists():
        write_json(index, manifest)
    print('Frozen 07-E folds and all nested source partitions verified', flush=True)
    for fold in folds:
        fit_fold(output / f'fold-{fold["fold"]}', fold, pool, dataset, schema, device, provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folds', type=Path,
                        default=PROJECT.parent / '.venv/gcn-runs/phase07e-multidimensional/grouped-five-fold.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.folds.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
