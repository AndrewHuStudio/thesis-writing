"""Analyze one sealed 09 prediction archive without invoking model inference."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
import torch

from evaluation.candidate_selection import CandidatePlan, summarize_counts
from evaluation.foldout_data import attributes
from evaluation.foldout_metrics import _plan_groups, _record
from evaluation.multidimensional import RATES, classification, node_summary
from evaluation.phase09 import implementation, verified_partitions
from evaluation.selection_metrics import graph_strata
from models.relation import MODEL_NAMES
from training.data import DATASET, RULE_FAMILY, ResearchDataset, feature_schema, prepare_plan, read_json
from training.fusion_selection import write_json
from training.run import SELECTION_SEEDS, sha256


BOOTSTRAP_DRAWS = 20_000
BOOTSTRAP_SEED = 20261207
BUDGET_FIELDS = ('recall', 'precision', 'positive_selected', 'negative_selected', 'unknown_selected',
                 'unknown_share', 'node_coverage')
BINARY_FIELDS = ('average_precision', 'roc_auc', 'f1')


def archive_rows(directory, frozen):
    freeze_path = frozen / 'evaluation-freeze.json'
    freeze = read_json(freeze_path)
    manifest = read_json(directory / 'prediction-manifest.json')
    path = directory / 'predictions.npz'
    if (freeze['source_sha256'] != implementation() or manifest['evaluation_freeze_sha256'] != sha256(freeze_path)
            or manifest['predictions_sha256'] != sha256(path)):
        raise ValueError('Prediction, evaluation freeze or implementation fingerprint mismatch')
    dataset, schema = ResearchDataset(), feature_schema()
    if freeze['partitions'] != verified_partitions(dataset):
        raise ValueError('Prediction archive uses a different partition')
    blocks = read_json(DATASET / 'features/node_features_index.json')['blocks']
    rows, start = [], 0
    with np.load(path, allow_pickle=False) as archive:
        keys = [f'{seed}_{name}' for seed in SELECTION_SEEDS for name in MODEL_NAMES]
        if set(archive.files) != {'pairs', 'labels', *keys}:
            raise ValueError('Expected all three models and all three seeds')
        arrays = dict(archive)
    if any(not np.array_equal(arrays[f'{seed}_Frequency'], arrays[f'{SELECTION_SEEDS[0]}_Frequency'])
           for seed in SELECTION_SEEDS):
        raise ValueError('The deterministic Frequency scores differ across seeds')
    for plan, layout in zip(dataset.plans('test'), manifest['layout'], strict=True):
        batch = prepare_plan(plan, torch.device('cpu'))
        candidate = CandidatePlan.from_batch(batch, schema, dataset.source_group(plan.sample_id), RULE_FAMILY)
        stop = start + len(candidate.labels)
        if (layout != {'id': plan.sample_id, 'source': candidate.source, 'class': candidate.sample_class,
                       'space_ids': list(plan.space_ids), 'candidates': len(candidate.labels)}
                or not np.array_equal(arrays['pairs'][start:stop], candidate.pairs)
                or not np.array_equal(arrays['labels'][start:stop], candidate.labels)):
            raise ValueError(f'{plan.sample_id}: archive layout or supervision changed')
        masks, use_pairs, _, _ = attributes(batch, candidate, blocks)
        context, _ = graph_strata(plan, candidate.pairs, candidate.labels, schema, RULE_FAMILY)
        masks.update(context)
        masks['unique_semantics'] = ~masks['repeated_semantics']
        masks['missing_zone'] = ~(masks['same_zone'] | masks['cross_zone'])
        rows.append(SimpleNamespace(candidate=candidate, masks=masks, use_pairs=use_pairs, span=slice(start, stop)))
        start = stop
    if arrays['pairs'].shape != (start, 2) or any(arrays[key].shape != (start,) for key in ['labels', *keys]):
        raise ValueError('Extra or malformed prediction archive rows')
    return rows, arrays, ['unknown', *blocks['type']['codes']], manifest


def evaluate(rows, scores, use_codes):
    budgets, main_sources = {}, defaultdict(list)
    by_sample = {}
    for rate in RATES:
        totals = defaultdict(lambda: np.zeros(6))
        per_source = defaultdict(lambda: defaultdict(lambda: np.zeros(2)))
        counts = []
        for row in rows:
            candidate = row.candidate
            result, weights = candidate.evaluate(scores[row.span], rate)
            counts.append(result)
            if rate == 1:
                main_sources[candidate.source].append(result)
                by_sample[candidate.sample_id] = summarize_counts([result])
            for key, group in _plan_groups(row, weights, use_codes).items():
                totals[key] += group
                if rate == 1 and group[0]:
                    per_source[key][candidate.source] += group[[0, 3]]
        strata = {key: _record(counts) for key, counts in totals.items()}
        if rate == 1:
            for key, record in strata.items():
                support = per_source[key].values()
                record.update(positive_sources=len(support),
                              source_macro_recall=mean(h / p for p, h in support) if support else None)
        budgets[str(rate)] = {'overall': summarize_counts(counts), 'strata': strata}
    labels = np.concatenate([row.candidate.labels for row in rows])
    plans = [row.candidate for row in rows]
    return {'budgets': budgets, 'by_sample': by_sample,
            'by_source': {source: summarize_counts(group) for source, group in main_sources.items()},
            'binary': classification(labels, scores, curve=True),
            'nodes': {name: node_summary(plans, [scores[row.span] for row in rows], known_only=known)
                      for name, known in (('all_candidates', False), ('known_only', True))}}


def average(rows, fields):
    result = {}
    for key in fields:
        values = [row[key] for row in rows if row[key] is not None]
        result[key] = mean(values) if values else None
    return result


def mean_results(results):
    means = {}
    for name in MODEL_NAMES:
        models = [results[seed][name] for seed in SELECTION_SEEDS]
        main = [row['budgets']['1'] for row in models]
        means[name] = {'budgets': {str(rate): average([row['budgets'][str(rate)]['overall'] for row in models],
                                                     BUDGET_FIELDS) for rate in RATES},
                       'strata': {key: average([record['strata'][key] for record in main],
                                               ('positive', 'negative', 'positive_sources', 'recall',
                                                'source_macro_recall', 'precision', 'unknown_share'))
                                  for key in main[0]['strata']},
                       'source_macro_recall': mean(row['strata']['overall']['source_macro_recall'] for row in main),
                       'main_recall_range': [f(row['overall']['recall'] for row in main) for f in (min, max)],
                       'binary': average([row['binary'] for row in models], BINARY_FIELDS)}
    return means


def paired_bootstrap(positive, hit_difference, draws):
    """Each draw shares the same sources across model contrasts and all three seeds."""
    source_positive = positive[draws]
    if (positive <= 0).any():
        raise ValueError('The 09 held-out sources must each have known positives')
    paired = hit_difference[:, draws]
    micro = paired.sum(axis=2) / source_positive.sum(axis=1)
    macro = (paired / source_positive).mean(axis=2)
    return {'micro': micro, 'macro': macro}


def paired_results(results):
    sources = sorted(results[SELECTION_SEEDS[0]]['GCN']['by_source'])
    positive = np.array([results[SELECTION_SEEDS[0]]['GCN']['by_source'][source]['positive'] for source in sources])
    draws = np.random.Generator(np.random.PCG64(BOOTSTRAP_SEED)).integers(
        len(sources), size=(BOOTSTRAP_DRAWS, len(sources)), dtype=np.int16)
    arrays, output = {'source_indices': draws}, {}
    for baseline in ('MLP', 'Frequency'):
        contrast = f'GCN-{baseline}'
        hits = np.array([[[results[seed][name]['by_source'][source]['positive_selected'] for source in sources]
                          for name in ('GCN', baseline)] for seed in SELECTION_SEEDS])
        difference = hits[:, 0, :] - hits[:, 1, :]
        stats = paired_bootstrap(positive, difference, draws)
        point = paired_bootstrap(positive, difference, np.arange(len(sources))[None, :])
        intervals = {}
        for metric, matrix in stats.items():
            values = np.vstack((matrix, matrix.mean(axis=0))) * 100
            locations = np.r_[point[metric].ravel(), point[metric].mean()] * 100
            arrays[f'{contrast}_{metric}_pp'] = values
            intervals[metric] = {str(key): {'delta_pp': float(locations[i]), 'interval_95_pp': ci.tolist()}
                                 for i, (key, ci) in enumerate(zip((*SELECTION_SEEDS, 'seed_mean'),
                                                                  np.quantile(values, (0.025, 0.975), axis=1).T,
                                                                  strict=True))}
        output[contrast] = {'intervals': intervals, 'by_source': {
            source: {'positive': int(positive[i]), 'by_seed': {
                str(seed): {'gcn_hits': float(hits[j, 0, i]), 'baseline_hits': float(hits[j, 1, i]),
                            'gcn_recall': float(hits[j, 0, i] / positive[i]),
                            'baseline_recall': float(hits[j, 1, i] / positive[i]),
                            'delta_pp': float(100 * difference[j, i] / positive[i])}
                for j, seed in enumerate(SELECTION_SEEDS)},
                'seed_mean_delta_pp': float(100 * difference[:, i].mean() / positive[i])}
            for i, source in enumerate(sources)}}
    return {'source_order': sources, 'replicates': BOOTSTRAP_DRAWS, 'seed': BOOTSTRAP_SEED,
            'contrasts': output}, arrays


def run(predictions, frozen, output):
    if output.exists():
        raise FileExistsError(output)
    rows, arrays, use_codes, manifest = archive_rows(predictions, frozen)
    results = {}
    frequency = evaluate(rows, arrays[f'{SELECTION_SEEDS[0]}_Frequency'], use_codes)
    for seed in SELECTION_SEEDS:
        results[seed] = {name: frequency if name == 'Frequency' else evaluate(rows, arrays[f'{seed}_{name}'], use_codes)
                         for name in MODEL_NAMES}
        print(f'Analyzed archived scores for {seed}', flush=True)
    paired, samples = paired_results(results)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase09-metrics-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'result'
        staged.mkdir()
        np.savez_compressed(staged / 'source-bootstrap.npz', **samples)
        write_json(staged / 'paired-by-source.json', paired)
        write_json(staged / 'results-by-seed.json', results)
        write_json(staged / 'summary.json', {'manifest': manifest, 'means': mean_results(results),
                   'source_bootstrap': {name: row['intervals'] for name, row in paired['contrasts'].items()}})
        write_json(staged / 'files.json', {file.name: sha256(file) for file in sorted(staged.iterdir())})
        staged.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('predictions', type=Path)
    parser.add_argument('frozen', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    run(args.predictions, args.frozen, args.output)


if __name__ == '__main__':
    main()
