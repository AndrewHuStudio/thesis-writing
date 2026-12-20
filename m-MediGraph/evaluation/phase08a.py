"""Evaluate archived 08-A predictions and apply the preregistered diagnostics."""

import argparse
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from evaluation.feature_heterophily import heterophily_report
from evaluation.foldout_data import MODELS, load_archives
from evaluation.foldout_metrics import complementarity, evaluate_model
from training.data import PROJECT
from training.fusion_selection import write_json
from training.run import SELECTION_SEEDS, sha256


EXPERTS = ('Frequency', 'MLP', 'GCN')


def _average(values):
    known = [x for x in values if x is not None]
    return mean(known) if known else None


def results_summary(results, complement):
    records = list(results.values())
    first = records[0]
    fields = ('recall', 'precision', 'unknown_share')
    folds = range(1, 6)
    means = {}
    for name in MODELS:
        rows = [seed[name] for seed in records]
        means[name] = {
            **{key: mean(row['budgets']['1'][key] for row in rows) for key in fields},
            **{key: mean(row['binary_pooled'][key] for row in rows)
               for key in ('roc_auc', 'average_precision', 'f1')},
            'fold_macro_binary': {
                key: mean(row['by_fold'][fold]['binary'][key] for row in rows for fold in folds)
                for key in ('roc_auc', 'average_precision', 'f1')},
            'source_macro_recall': mean(row['strata']['overall']['source_macro_recall'] for row in rows),
            'node_mrr': mean(row['nodes']['all_candidates']['overall']['mrr'] for row in rows),
            'by_fold': {fold: {key: mean(row['by_fold'][fold]['counts'][key] for row in rows) for key in fields}
                        for fold in folds},
        }
    strata = {}
    for key, base in first['Frequency']['strata'].items():
        strata[key] = {'positive': base['positive'], 'negative': base['negative'],
                       'positive_sources': base['positive_sources'], 'experts': {}}
        for name in MODELS:
            rows = [seed[name] for seed in records]
            strata[key]['experts'][name] = {
                'pooled_recall': _average([row['strata'][key]['recall'] for row in rows]),
                'source_macro_recall': _average([row['strata'][key]['source_macro_recall'] for row in rows]),
                'by_fold': {fold: _average([row['by_fold'][fold]['strata'].get(key, {}).get('recall') for row in rows])
                            for fold in folds},
            }
    stable = {}
    for key, row in strata.items():
        if (key not in ('with_prior', 'without_prior', 'same_zone', 'cross_zone')
                and not key.startswith('use:')):
            continue
        if row['positive'] < 30 or row['positive_sources'] < 10:
            continue
        experts = row['experts']
        ranked = sorted(EXPERTS, key=lambda name: experts[name]['pooled_recall'], reverse=True)
        best, second = ranked[:2]
        margin = experts[best]['pooled_recall'] - experts[second]['pooled_recall']
        wins = []
        for fold in folds:
            scores = {name: experts[name]['by_fold'][fold] for name in EXPERTS}
            if all(value is not None for value in scores.values()) and all(
                    scores[best] > scores[other] + 1e-12 for other in EXPERTS if other != best):
                wins.append(fold)
        if margin >= 0.02 and len(wins) >= 4:
            stable[key] = {'model': best, 'margin': margin, 'winning_folds': wins,
                           'positive': row['positive'], 'positive_sources': row['positive_sources']}
    different_winners = {}
    for family, keys in {'prior': ('with_prior', 'without_prior'), 'zone': ('same_zone', 'cross_zone'),
                         'uses': [key for key in stable if key.startswith('use:')]}.items():
        found = {key: stable[key]['model'] for key in keys if key in stable}
        if len(set(found.values())) >= 2:
            different_winners[family] = found

    def oracle_gain(rows):
        return ((mean(row['oracle_hits'] for row in rows) - max(mean(row[name] for row in rows) for name in EXPERTS))
                / rows[0]['positive'])

    complements = {key: {field: mean(value[key][field] for value in complement.values())
                         for field in row if field != 'oracle_gain'} |
                   {'oracle_gain': oracle_gain([value[key] for value in complement.values()])}
                   for key, row in next(iter(complement.values())).items()}
    oracle_supported = (complements['overall']['oracle_gain'] >= 0.02 and
                        sum(complements[str(fold)]['oracle_gain'] > 1e-12 for fold in folds) >= 4)
    a, b = means['GCN_dropout'], means['GCN']
    dropout_gates = {
        'recall_gain_at_least_two_points': a['recall'] - b['recall'] >= 0.02,
        'positive_in_four_folds': sum(a['by_fold'][fold]['recall'] > b['by_fold'][fold]['recall'] + 1e-12
                                      for fold in folds) >= 4,
        'precision_loss_at_most_two_points': a['precision'] - b['precision'] >= -0.02,
    }
    for key in ('A', 'cross_zone', 'without_prior'):
        methods = strata[key]['experts']
        dropout_gates[key] = methods['GCN_dropout']['pooled_recall'] >= methods['GCN']['pooled_recall'] - 1e-12
    return {'means': means, 'strata': strata, 'complementarity': complements,
            'stable_subgroups': stable, 'different_winners': different_winners, 'oracle_supported': oracle_supported,
            'investigate_adaptive_predictor': oracle_supported and bool(different_winners),
            'dropout_gates': dropout_gates,
            'gcn_variant': 'GCN_dropout' if all(dropout_gates.values()) else 'GCN'}


def run(directory, output):
    if output.exists():
        raise FileExistsError(f'Choose a new output directory: {output}')
    rows, use_codes, manifest, epochs = load_archives(directory)
    results, complement = {}, {}
    cached_frequency = None
    for seed in SELECTION_SEEDS:
        results[seed], weights = {}, {}
        for name in MODELS:
            key = name if name == 'Frequency' else f'{seed}_{name}'
            if name == 'Frequency' and cached_frequency is not None:
                weights[name], results[seed][name] = cached_frequency
            else:
                weights[name], results[seed][name] = evaluate_model(rows, [row.scores[key] for row in rows], use_codes)
            if name == 'Frequency':
                cached_frequency = weights[name], results[seed][name]
        complement[seed] = complementarity(rows, weights, EXPERTS)
        print(f'Fold-out predictions assessed for paired seed {seed}', flush=True)
    summary = results_summary(results, complement)
    heterophily = heterophily_report(rows, SELECTION_SEEDS)
    files = ('evaluation/phase08a.py', 'evaluation/foldout_data.py', 'evaluation/foldout_metrics.py',
             'evaluation/feature_heterophily.py', 'evaluation/multidimensional.py')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase08a-report-', dir=output.parent) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        write_json(staged / 'results.json', {'provenance': manifest['provenance'], 'epoch_choices': epochs,
                                           'partitions_sha256': sha256(directory / 'partitions.json'),
                                           'analysis_source_sha256': {name: sha256(PROJECT / name) for name in files},
                                           'models': results, 'complementarity_by_seed': complement})
        write_json(staged / 'summary.json', summary)
        write_json(staged / 'heterophily.json', heterophily)
        staged.rename(output)
    print(f'GCN variant: {summary["gcn_variant"]}; adaptive follow-up: {summary["investigate_adaptive_predictor"]}',
          flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.run.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
