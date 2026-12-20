"""Generate doubly held-out expert predictions for 08-B without editing 08-A."""

import argparse
from itertools import combinations
from pathlib import Path
import os
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.grouped_folds import propose_folds
from evaluation.ranking_diagnostics import ValidationRanking
from training.data import PROJECT, ResearchDataset, feature_schema, prepare_plan, read_json
from training.engine import make_model
from training.fusion_selection import write_json
from training.nested_partitions import nested_partitions
from training.phase08a import CONFIG, FOLDS_SHA256, fit_refit, save_verified
from training.run import SELECTION_SEEDS, sha256, source_revision


PROTOCOL = 'experiments/08-B分区条件专家融合预登记.md'
EXPERTS = ('Frequency', 'MLP', 'GCN')


def double_held_partitions(pool, folds, dataset):
    held_by_fold = {row['fold']: set(row['partitions']['outer_assessment']['ids']) for row in folds}
    if sorted(held_by_fold) != [1, 2, 3, 4, 5] or len(folds) != 5:
        raise ValueError('Expected exactly five original outer folds')
    pairings = []
    for a, b in combinations(sorted(held_by_fold), 2):
        held = held_by_fold[a] | held_by_fold[b]
        fitted = sorted(pool.keys() - held)
        split_seed = dataset.seed + 10 * a + b
        inner = propose_folds([pool[i] for i in fitted], dataset.source_group, split_seed)['folds'][0]
        parts = {'outer_fit': fitted, 'outer_assessment': sorted(held),
                 'inner_fit': inner['development']['sample_ids'], 'inner_val': inner['assessment']['sample_ids']}
        record = {name: {'ids': ids, 'source_groups': sorted({dataset.source_group(i) for i in ids}),
                         'effective_pairs': sum(len(pool[i].positive_pairs) + len(pool[i].negative_pairs) for i in ids)}
                  for name, ids in parts.items()}
        fit, score, inner_fit, inner_val = (set(record[key]['source_groups']) for key in
                                           ('outer_fit', 'outer_assessment', 'inner_fit', 'inner_val'))
        if fit & score or inner_fit & inner_val or inner_fit | inner_val != fit:
            raise ValueError(f'{a}-{b}: double-holdout source isolation failed')
        if set(parts['inner_fit']) | set(parts['inner_val']) != set(fitted):
            raise ValueError(f'{a}-{b}: malformed checkpoint selection pool')
        pairings.append({'folds': [a, b], 'split_seed': split_seed, 'partitions': record})
    return pairings


def fit_pair(output, pairing, plans, dataset, schema, device, provenance):
    a, b = pairing['folds']
    if output.exists():
        saved = read_json(output / 'cache.json')
        if saved['pairing'] != pairing or saved['provenance'] != provenance:
            raise ValueError(f'{output}: incompatible cache')
        if any(sha256(output / name) != fingerprint for name, fingerprint in saved['files_sha256'].items()):
            raise ValueError(f'{output}: cache fingerprint mismatch')
        print(f'Verified completed cache {a}-{b}', flush=True)
        return
    parts = pairing['partitions']
    batches = {name: [plans[i] for i in row['ids']] for name, row in parts.items()}
    ranking = ValidationRanking(batches['inner_val'])
    assessment = batches['outer_assessment']
    predictions, history = {}, {}
    with TemporaryDirectory(prefix='.crossfit08b-', dir=output.parent) as temporary:
        stage = Path(temporary) / 'result'
        stage.mkdir()
        frequency = make_model('Frequency', schema, CONFIG, device)
        frequency.fit(batches['outer_fit'])
        if frequency.state_dict()['labeled'] != parts['outer_fit']['effective_pairs']:
            raise ValueError('Frequency did not fit the intended pool')
        _, predictions['Frequency'] = save_verified(frequency, 'Frequency', CONFIG, None, stage / 'Frequency.pt',
                                                    dataset, schema, device, assessment)
        for seed in SELECTION_SEEDS:
            for label in EXPERTS[1:]:
                key = f'{seed}_{label}'
                print(f'Double holdout {a}-{b}: {key}', flush=True)
                name, model, config, epoch, trace, refit = fit_refit(label, seed, batches, ranking, schema, device)
                if (any(row['train_pairs'] != parts['inner_fit']['effective_pairs'] for row in trace)
                        or any(row['train_pairs'] != parts['outer_fit']['effective_pairs'] for row in refit)):
                    raise ValueError(f'{key}: fitting consumed an unexpected label pool')
                _, predictions[key] = save_verified(model, name, config, epoch, stage / f'{key}.pt',
                                                    dataset, schema, device, assessment)
                history[key] = {'epoch': epoch, 'config': config, 'inner_history': trace, 'refit_history': refit}
        np.savez_compressed(stage / 'logits.npz', **predictions)
        layout = [{'id': batch.plan.sample_id, 'space_ids': list(batch.plan.space_ids),
                   'candidates': len(batch.plan.space_ids) * (len(batch.plan.space_ids) - 1) // 2}
                  for batch in assessment]
        write_json(stage / 'cache.json', {'pairing': pairing, 'provenance': provenance, 'layout': layout,
                                         'fitted': history, 'files_sha256': {
                                             file.name: sha256(file) for file in sorted(stage.iterdir())}})
        stage.rename(output)
    print(f'Archived two disjoint assessment folds for {a}-{b}', flush=True)


def run(outer_archive, outer_manifest, output):
    if sha256(outer_manifest) != FOLDS_SHA256:
        raise ValueError('Expected the exact 07-E outer folds')
    os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    device = torch.device('cuda:0')
    dataset, schema = ResearchDataset(), feature_schema()
    pool, folds = nested_partitions(dataset, read_json(outer_manifest))
    original = read_json(outer_archive / 'partitions.json')
    if (original['folds'] != folds or original['provenance']['folds_sha256'] != FOLDS_SHA256
            or original['provenance']['split_sha256'] != dataset.split_sha256):
        raise ValueError('08-A prediction archive differs from the frozen partition')
    pairings = double_held_partitions(pool, folds, dataset)
    files = ('partitions.json', *(f'fold-{fold}/fold.json' for fold in range(1, 6)))
    base_hashes = {file: sha256(outer_archive / file) for file in files}
    implementation = source_revision()['source_sha256']
    implementation.update({path: sha256(PROJECT / path) for path in (
        PROTOCOL, 'training/phase08b_cache.py', 'training/phase08a.py', 'training/nested_partitions.py',
        'evaluation/grouped_folds.py')})
    provenance = {'split_sha256': dataset.split_sha256, 'folds_sha256': FOLDS_SHA256, 'config': CONFIG,
                  'seeds': list(SELECTION_SEEDS), 'source_sha256': implementation, 'outer_archive_sha256': base_hashes,
                  'torch': str(torch.__version__), 'hardware': torch.cuda.get_device_name(device)}
    output.mkdir(parents=True, exist_ok=True)
    parameters = {'provenance': provenance, 'pairings': pairings}
    index = output / 'partitions.json'
    if index.exists() and read_json(index) != parameters:
        raise ValueError('Choose an output directory for this cross-fit protocol')
    if not index.exists():
        write_json(index, parameters)
    plans = {i: prepare_plan(plan, device) for i, plan in pool.items()}
    print('Ten dual-holdout source partitions verified', flush=True)
    for entry in pairings:
        a, b = entry['folds']
        fit_pair(output / f'pair-{a}-{b}', entry, plans, dataset, schema, device, provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = PROJECT.parent / '.venv/gcn-runs'
    parser.add_argument('--outer-archive', type=Path, default=root / 'phase08a-nested')
    parser.add_argument('--outer-manifest', type=Path, default=root / 'phase07e-multidimensional/grouped-five-fold.json')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    run(args.outer_archive.resolve(), args.outer_manifest.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
