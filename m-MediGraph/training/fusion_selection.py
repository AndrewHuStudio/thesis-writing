"""Replay frozen validation predictions and evaluate the 07-D protocol without fitting."""

import argparse
import json
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.candidate_selection import CandidatePlan
from evaluation.fusion_protocol import MODELS, protocol_report, seed_results
from evaluation.relation_metrics import score_candidate_chunks
from training.data import PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_plan
from training.diagnose_ranking import read_previous
from training.engine import load_checkpoint
from training.run import SELECTION_SEEDS, sha256, source_revision


PROTOCOL = 'experiments/07-D融合与候选筛选预登记.md'
CACHE_VERSION = '07-D-validation-scores'


def reference_checkpoints(root, dataset):
    rows = {}
    for seed in SELECTION_SEEDS:
        freq_parent, old = read_previous(root, dataset, seed)
        frequency = old['models']['Frequency']
        rows[seed] = {'Frequency': {
            'path': (freq_parent / frequency['checkpoint']).relative_to(root).as_posix(),
            'sha256': frequency['checkpoint_sha256'], 'epoch': None,
            'reference_metrics': {key: frequency['validation']['overall'][key]
                                  for key in ('recall', 'precision', 'unknown_share')},
        }}
        parent = root / f'phase07c-replay-{seed}'
        replay = json.loads((parent / 'run.json').read_bytes())
        partitions = {name: [p.sample_id for p in dataset.plans(name)] for name in ('train', 'val')}
        if (replay['mode'] != 'replay' or replay['seed'] != seed or replay['split_seed'] != dataset.seed
                or replay['split_sha256'] != dataset.split_sha256 or replay['partitions'] != partitions):
            raise ValueError(f'{parent}: incompatible replay record')
        for name, label in (('GCN', 'A'), ('MLP', 'MLP')):
            record = replay['models'][label]
            if (not record['matched_07b_bce_checkpoint'] or record['config']['hidden'] != 64
                    or 'decoder_variant' in record['config'] or 'architecture' in record['config']):
                raise ValueError(f'{parent}/{label}: expected the original 07 architecture')
            pick = record['selections']['Recall']
            rows[seed][name] = {
                'path': (parent / label / pick['checkpoint']).relative_to(root).as_posix(),
                'sha256': pick['sha256'], 'epoch': pick['epoch'],
                'reference_metrics': {key: pick['ranking']['main'][key]
                                      for key in ('recall', 'precision', 'unknown_share')},
            }
    for models in rows.values():
        for record in models.values():
            if sha256(root / record['path']) != record['sha256']:
                raise ValueError(f'{record["path"]}: checkpoint fingerprint mismatch')
    return rows


def score_references(root, checkpoints, dataset, batches, plans, schema, device):
    scores = {}
    for seed in SELECTION_SEEDS:
        for name in MODELS:
            path = root / checkpoints[seed][name]['path']
            model = load_checkpoint(path, dataset, schema, device)
            if isinstance(model, torch.nn.Module):
                model.eval()
            per_plan = []
            for batch, plan in zip(batches, plans, strict=True):
                pairs, logits = score_candidate_chunks(model, batch)
                if not np.array_equal(pairs.numpy(), plan.pairs):
                    raise ValueError(f'{plan.sample_id}: candidate row order changed')
                per_plan.append(logits.numpy())
            scores[f'{seed}_{name}'] = np.concatenate(per_plan)
    return scores


def unpack_scores(scores, plans, seed):
    packed = {}
    start = 0
    for plan in plans:
        stop = start + len(plan.pairs)
        packed[plan.sample_id] = {name: scores[f'{seed}_{name}'][start:stop] for name in MODELS}
        start = stop
    return packed


def write_json(path, record):
    path.write_bytes((json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8'))


def run(root, output, device, reuse=None):
    if output.exists():
        raise FileExistsError(f'Choose a new output directory: {output}')
    if device.type == 'cuda':
        os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    dataset = ResearchDataset()
    schema = feature_schema()
    batches = [prepare_plan(plan, device) for plan in dataset.plans('val')]
    plans = [CandidatePlan.from_batch(batch, schema, dataset.source_group(batch.plan.sample_id), RULE_FAMILY)
             for batch in batches]
    layout = [{'id': batch.plan.sample_id, 'space_ids': list(batch.plan.space_ids), 'candidates': len(plan.pairs)}
              for batch, plan in zip(batches, plans, strict=True)]
    checkpoints = reference_checkpoints(root, dataset)
    manifest = {'format': CACHE_VERSION, 'split_sha256': dataset.split_sha256,
                'layout': layout, 'checkpoints': checkpoints}
    keys = {f'{seed}_{name}' for seed in SELECTION_SEEDS for name in MODELS}

    if reuse is None:
        scores = score_references(root, checkpoints, dataset, batches, plans, schema, device)
    else:
        saved = json.loads((reuse / 'prediction-manifest.json').read_bytes())
        expected = json.loads(json.dumps(manifest))
        archive = reuse / 'predictions.npz'
        if any(saved[key] != value for key, value in expected.items()) or sha256(archive) != saved['score_sha256']:
            raise ValueError('Cached predictions do not match the frozen checkpoints or candidate layout')
        with np.load(archive, allow_pickle=False) as cached:
            scores = dict(cached)
    if scores.keys() != keys or any(s.shape != (sum(len(plan.pairs) for plan in plans),) or not np.isfinite(s).all()
                                   for s in scores.values()):
        raise ValueError('Candidate archive has missing, malformed or nonfinite scores')
    if any(not np.array_equal(scores[f'{seed}_Frequency'], scores[f'{SELECTION_SEEDS[0]}_Frequency'])
           for seed in SELECTION_SEEDS):
        raise ValueError('Frequency scores differ across the fixed seeds')

    results = {seed: seed_results(plans, unpack_scores(scores, plans, seed)) for seed in SELECTION_SEEDS}
    for seed, result in results.items():
        for name, reference in checkpoints[seed].items():
            actual = result['cases'][name]['overall']
            if any(abs(actual[key] - value) > 1e-10 for key, value in reference['reference_metrics'].items()):
                raise ValueError(f'{seed}/{name}: 07-B or 07-C independent metrics did not reproduce')
    report = protocol_report(results)
    implementation = source_revision()
    implementation['source_sha256'].update({name: sha256(PROJECT / name) for name in
                                            ('training/fusion_selection.py', 'evaluation/candidate_selection.py',
                                             'evaluation/fusion_protocol.py', 'training/diagnose_ranking.py', PROTOCOL)})
    report.update(seed_results=results, split_sha256=dataset.split_sha256, seeds=list(SELECTION_SEEDS),
                  validation_ids=[plan.sample_id for plan in plans], implementation=implementation,
                  metadata={'python': platform.python_version(), 'torch': str(torch.__version__),
                            'numpy': np.__version__, 'device': str(device), 'used_cache': reuse is not None})
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.fusion-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'result'
        staged.mkdir()
        np.savez_compressed(staged / 'predictions.npz', **scores)
        write_json(staged / 'prediction-manifest.json',
                   manifest | {'score_sha256': sha256(staged / 'predictions.npz')})
        write_json(staged / 'run.json', report)
        staged.rename(output)
    for name, measures in report['means'].items():
        stats = measures['overall']
        print(f'{name:18} recall={stats["recall"]:.2%} precision={stats["precision"]:.2%} '
              f'coverage={stats["node_coverage"]:.2%} unknown={stats["unknown_share"]:.2%}')
    print(f'Preregistered recommendation: {report["recommendation"]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-root', type=Path, default=PROJECT.parent / '.venv/gcn-runs')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--device', default='cuda:0')
    parser.add_argument('--reuse-predictions', type=Path)
    args = parser.parse_args()
    run(args.reference_root.resolve(), args.output.resolve(), torch.device(args.device), args.reuse_predictions)


if __name__ == '__main__':
    main()
