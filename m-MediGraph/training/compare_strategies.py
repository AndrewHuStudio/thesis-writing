"""Summarize the preregistered 07-F comparison and apply its paired adoption gates."""

import argparse
from pathlib import Path
from statistics import mean

from training.data import read_json
from training.fusion_selection import write_json
from training.phase07f import BASE, VARIANTS
from training.run import SELECTION_SEEDS, sha256


FIELDS = ('recall', 'precision', 'unknown_share', 'cross_zone_recall', 'without_prior_recall',
          'a_recall', 'b_recall', 'c_recall', 'roc_auc', 'average_precision', 'f1')


def metrics_of(row, rule):
    selected = row['selections'][rule]['metrics']
    all_plans = selected['overall']
    return (
        {key: all_plans[key] for key in ('recall', 'precision', 'unknown_share', 'cross_zone_recall', 'without_prior_recall')}
        | {key: all_plans['binary'][key] for key in ('roc_auc', 'average_precision', 'f1')}
        | {f'{label.lower()}_recall': selected['by_class'][label]['recall'] for label in ('A', 'B', 'C')}
    )


def summarize_variant(runs, baseline):
    series = [{key: metrics_of(row, 'recall')[key] for key in FIELDS} for row in runs]
    ref = [metrics_of(row, 'recall') for row in baseline]
    means = {key: mean(row[key] for row in series) for key in FIELDS}
    paired = {key: [row[key] - control[key] for row, control in zip(series, ref, strict=True)] for key in FIELDS}
    delta = {key: mean(values) for key, values in paired.items()}
    gates = {
        'recall_plus_two_points': delta['recall'] >= 0.02,
        'recall_positive_all_seeds': all(value > 0 for value in paired['recall']),
        'precision_drop_at_most_two_points': delta['precision'] >= -0.02,
        'unknown_increase_at_most_two_points': delta['unknown_share'] <= 0.02,
        'a_recall_non_decreasing': delta['a_recall'] >= 0,
        'cross_zone_recall_non_decreasing': delta['cross_zone_recall'] >= 0,
    }
    source_counts = [row['selections']['recall']['metrics']['by_source'] for row in runs]
    baseline_counts = [row['selections']['recall']['metrics']['by_source'] for row in baseline]

    def recall_without(rows, removed):
        keep = [counts for source, counts in rows.items() if source != removed]
        return sum(r['positive_selected'] for r in keep) / sum(r['positive'] for r in keep)

    trimmed = {
        source: mean(recall_without(current, source) - recall_without(control, source)
                     for current, control in zip(source_counts, baseline_counts, strict=True))
        for source in source_counts[0]
    }
    rules = {
        rule: [{'epoch': row['selections'][rule]['epoch'],
                'checkpoint_sha256': row['selections'][rule]['sha256'],
                'metrics': {key: metrics_of(row, rule)[key] for key in FIELDS},
                'loss': {label: row['history'][row['selections'][rule]['epoch'] - 1][label]
                         for label in ('train_eval_bce', 'val_bce')}}
               for row in runs]
        for rule in ('recall', 'bce', 'ap', 'last')
    }
    return {'means': means, 'paired_deltas': paired, 'mean_deltas': delta, 'gates': gates,
            'omit_one_source_recall_delta': trimmed, 'checkpoint_rules': rules}


def compare(root):
    records = {}
    provenance = None
    for seed in SELECTION_SEEDS:
        initial = None
        for variant, changes in VARIANTS.items():
            path = root / str(seed) / variant
            row = read_json(path / 'run.json')
            if row['config'] != BASE | changes | {'initialization_seed': seed}:
                raise ValueError(f'{path}: expected the preregistered configuration')
            meta = row['metadata']
            run_provenance = {key: meta[key] for key in (
                'split_sha256', 'asset_sha256', 'prediction_cache_sha256', 'validation_ids', 'environment')}
            run_provenance['source_sha256'] = meta['implementation']['source_sha256']
            if provenance is None:
                provenance = run_provenance
            if initial is None:
                initial = row['initial_weights_sha256']
            if (run_provenance != provenance or meta['seed'] != seed or row['initial_weights_sha256'] != initial
                    or row['parameters'] != 17281 or len(row['history']) != 30
                    or any((item['train_pairs'], item['optimizer_steps']) != (16421, 88) for item in row['history'])):
                raise ValueError(f'{path}: incomplete trajectory or unmatched split, initialization or model')
            history = row['history']
            expected = {
                'recall': max(history, key=lambda item: item['n_budget']['recall']),
                'bce': min(history, key=lambda item: item['val_bce']),
                'ap': max(history, key=lambda item: item['n_budget']['average_precision']),
                'last': history[-1],
            }
            for rule, entry in expected.items():
                pick = row['selections'][rule]
                if (pick['epoch'] != entry['epoch'] or sha256(path / pick['checkpoint']) != pick['sha256']
                        or abs(metrics_of(row, rule)['recall'] - entry['n_budget']['recall']) > 1e-10):
                    raise ValueError(f'{path}: selected epoch, metric or checkpoint hash differs for {rule}')
            records.setdefault(variant, []).append(row)
    baseline = records['baseline']
    strategies = {name: summarize_variant(runs, baseline) for name, runs in records.items()}
    passing = [name for name in VARIANTS if all(strategies[name]['gates'].values())]
    recommended = max(passing, key=lambda name: (strategies[name]['means']['recall'],
                                                strategies[name]['means']['precision'])) if passing else 'baseline'
    return {
        'seeds': list(SELECTION_SEEDS), 'split_sha256': provenance['split_sha256'],
        'trajectories': len(records) * len(baseline),
        'recommendation': recommended, 'recommended_config': BASE | VARIANTS[recommended],
        'strategies': strategies, 'baseline_training_hardness': [row['difficult_training_pairs'] for row in baseline],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Choose a new result file: {args.output}')
    result = compare(args.runs)
    write_json(args.output, result)
    for name, row in result['strategies'].items():
        print(f'{name:16} recall={row["means"]["recall"]:.2%} '
              f'delta={100 * row["mean_deltas"]["recall"]:+.2f} pp')
    print(f'Recommendation: {result["recommendation"]}')


if __name__ == '__main__':
    main()
