"""Matched evaluation of trained offsets and their independent controls."""

from statistics import mean

import numpy as np

from evaluation.candidate_selection import summarize_counts
from evaluation.multidimensional import classification


FIELDS = ('recall', 'precision', 'unknown_share', 'average_precision', 'roc_auc',
          'a_recall', 'b_recall', 'c_recall', 'cross_zone_recall', 'without_prior_recall')
RESIDUALS = ('Frequency+MLP', 'Frequency+GCN')


def measure(plans, predictions):
    rows = {plan.sample_id: plan.evaluate(predictions[plan.sample_id], 1.0)[0] for plan in plans}

    def summarize(group):
        binary = classification(np.concatenate([plan.labels for plan in group]),
                                np.concatenate([predictions[plan.sample_id] for plan in group]))
        return summarize_counts([rows[plan.sample_id] for plan in group]) | {'binary': binary}

    return {'overall': summarize(plans),
            'by_class': {label: summarize([plan for plan in plans if plan.sample_class == label])
                         for label in ('A', 'B', 'C')},
            'by_plan': {plan.sample_id: rows[plan.sample_id] | {'source': plan.source} for plan in plans}}


def values(row):
    overall = row['overall']
    return ({key: overall[key] for key in ('recall', 'precision', 'unknown_share',
                                         'cross_zone_recall', 'without_prior_recall')}
            | {key: overall['binary'][key] for key in ('average_precision', 'roc_auc')}
            | {label.lower() + '_recall': row['by_class'][label]['recall'] for label in ('A', 'B', 'C')})


def paired(rows, candidate, control):
    pairs = [(values(seed[candidate]), values(seed[control])) for seed in rows]
    deltas = {key: [a[key] - b[key] for a, b in pairs] for key in FIELDS}

    def recall_without(row, source):
        counts = [record for record in row['by_plan'].values() if record['source'] != source]
        return sum(record['positive_selected'] for record in counts) / sum(record['positive'] for record in counts)

    sources = sorted({plan['source'] for plan in rows[0][candidate]['by_plan'].values()})
    sensitivity = {source: mean(recall_without(seed[candidate], source) - recall_without(seed[control], source)
                                for seed in rows)
                   for source in sources}
    return {'by_seed': deltas, 'means': {key: mean(seq) for key, seq in deltas.items()},
            'leave_one_source_out_recall_delta': sensitivity}


def summarize(results):
    rows = list(results.values())
    methods = list(rows[0])
    means = {name: {key: mean(values(row[name])[key] for row in rows) for key in FIELDS} for name in methods}
    comparisons = {(candidate, control): paired(rows, candidate, control) for candidate, control in (
        ('Frequency+MLP', 'MLP'), ('Frequency+GCN', 'GCN'), ('Frequency+GCN', 'Frequency+MLP'),
        ('Frequency+GCN', 'Frequency'), ('Frequency+MLP', 'Frequency'), ('Frequency+MLP', 'GCN'),
        ('GCN', 'MLP'))}
    gates = {}
    for name in RESIDUALS:
        comparison = comparisons[name, 'GCN']
        delta = comparison['means']
        gates[name] = {
            'recall_plus_two_points': delta['recall'] >= 0.02,
            'all_seeds_positive': all(value > 0 for value in comparison['by_seed']['recall']),
            'precision_drop_at_most_two_points': delta['precision'] >= -0.02,
            'unknown_increase_at_most_two_points': delta['unknown_share'] <= 0.02,
            'a_recall_non_decreasing': delta['a_recall'] >= -1e-12,
            'cross_zone_recall_non_decreasing': delta['cross_zone_recall'] >= -1e-12,
            'without_prior_recall_non_decreasing': delta['without_prior_recall'] >= -1e-12,
        }
    eligible = [name for name in RESIDUALS if all(gates[name].values())]
    # The two candidates have identical parameter counts.
    recommended = max(eligible, key=lambda name: (means[name]['recall'], means[name]['precision'],
                                                  name == 'Frequency+GCN')) if eligible else 'GCN'
    return {'means': means, 'paired_comparisons': {a + ' :: ' + b: row for (a, b), row in comparisons.items()},
            'gates_against_plain_gcn': gates, 'recommendation': recommended}
