"""Summarize preregistered 07-B paired validation runs and source sensitivity."""

import argparse
from pathlib import Path
import json
from collections import defaultdict
from statistics import mean

from training.run import SELECTION_SEEDS


PRIMARY = ('recall', 'precision', 'unknown_share', 'f1', 'binary_bce',
           'average_precision', 'node_coverage', 'cross_zone_recall')
GUARDRAILS = {'recall': 0.02, 'precision': -0.02, 'without_prior': 0.0, 'unknown_share': 0.02}


def read_runs(paths):
    by_seed = defaultdict(dict)
    reference = None
    for path in paths:
        run = json.loads(path.read_bytes())
        seed = run['initialization_seed']
        if (run['mode'] != 'selection' or seed not in SELECTION_SEEDS
                or set(run['partitions']) != {'train', 'val'}
                or run['config']['budget_per_node'] != 1.0):
            raise ValueError(f'{path}: expected a preregistered validation-only selection run')
        design = (run['split_sha256'], run['seed'], run['config'], run['partitions'], run['environment'],
                  run['implementation'])
        if reference is not None and reference != design:
            raise ValueError(f'{path}: run configuration differs from the paired comparison')
        reference = design
        if by_seed[seed].keys() & run['models'].keys():
            raise ValueError(f'{path}: duplicate model for seed {seed}')
        by_seed[seed].update(run['models'])
    if set(by_seed) != set(SELECTION_SEEDS) or any(not {'U', 'D'} <= models.keys() for models in by_seed.values()):
        raise ValueError('The three preregistered seeds require paired U and D runs')
    variants = by_seed[SELECTION_SEEDS[0]].keys()
    if any(variants != models.keys() for models in by_seed.values()):
        raise ValueError('Each included architecture requires the same three initialization seeds')
    return by_seed


def average(values):
    values = [value for value in values if value is not None]
    return mean(values) if values else None


def primary(model):
    selection = model['selection']
    metrics = selection['budgets']['1.0']
    return {key: metrics[key] for key in PRIMARY} | {
        'without_prior': selection['strata']['without_prior']['recall'],
        'with_prior': selection['strata']['with_prior']['recall'],
        'macro_source_recall': selection['macro_by_source']['recall'],
        'best_epoch': model['best_epoch'],
    }


def compare(by_seed):
    seed_rows = {seed: {variant: primary(model) for variant, model in models.items()}
                 for seed, models in sorted(by_seed.items())}
    variants = seed_rows[SELECTION_SEEDS[0]]
    means = {variant: {key: average([row[variant][key] for row in seed_rows.values()])
                      for key in metrics} for variant, metrics in variants.items()}
    pairs = {seed: {key: row['D'][key] - row['U'][key] for key in GUARDRAILS}
             for seed, row in seed_rows.items()}
    deltas = {key: mean(row[key] for row in pairs.values()) for key in GUARDRAILS}
    met = {key: deltas[key] >= limit - 1e-12 if key != 'unknown_share' else deltas[key] <= limit + 1e-12
           for key, limit in GUARDRAILS.items()}

    source_rows = defaultdict(list)
    leave_one_out = defaultdict(list)
    for models in by_seed.values():
        pooled, typed = (models[key]['selection'] for key in ('U', 'D'))
        for source, u in pooled['by_source'].items():
            d = typed['by_source'][source]
            if u['positive'] != d['positive']:
                raise ValueError(f'{source}: source denominators differ')
            if u['positive']:
                source_rows[source].append((d['hits'] - u['hits']) / u['positive'])
            full_u, full_d = (row['budgets']['1.0'] for row in (pooled, typed))
            remaining = full_u['positive'] - u['positive']
            if remaining:
                leave_one_out[source].append(((full_d['hits'] - d['hits']) - (full_u['hits'] - u['hits'])) / remaining)
    return {'by_seed': seed_rows, 'mean': means, 'paired_deltas': pairs, 'paired_mean_delta': deltas,
            'thresholds': GUARDRAILS, 'guardrails_met': met, 'advance_D': all(met.values()),
            'recall_delta_by_source': {key: mean(value) for key, value in sorted(source_rows.items())},
            'recall_delta_leave_one_source_out': {key: mean(value) for key, value in sorted(leave_one_out.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', nargs='+', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = compare(read_runs(args.runs))
    with args.output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
