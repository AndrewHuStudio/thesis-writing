"""Quantify fold-out feature dissimilarity on verified link labels."""

from collections import defaultdict
from statistics import mean

import numpy as np

from evaluation.multidimensional import classification, divide


def _domain(row, name):
    if name == 'with_prior':
        return row.known_prior
    if name == 'without_prior':
        return ~row.known_prior
    if name == 'overall' or row.candidate.sample_class == name:
        return np.ones(len(row.known_labels), dtype=bool)
    return np.zeros(len(row.known_labels), dtype=bool)


def _similarity(rows, state, scope):
    grouped = defaultdict(list)
    positives, negatives = [], []
    for row in rows:
        domain = _domain(row, scope)
        labels, similarity = row.known_labels[domain], row.similarities[state][domain]
        p, n = similarity[labels == 1], similarity[labels == 0]
        positives.append(p)
        negatives.append(n)
        if len(p) and len(n):
            auc = classification(labels, similarity)['roc_auc']
            grouped[row.candidate.source].append((auc, float(p.mean() - n.mean())))
    p, n = np.concatenate(positives), np.concatenate(negatives)
    per_source = {name: {'auc': mean(item[0] for item in records), 'gap': mean(item[1] for item in records)}
                  for name, records in grouped.items()}
    return {'positive_pairs': len(p), 'negative_pairs': len(n),
            'positive_mean': float(p.mean()) if len(p) else None,
            'negative_mean': float(n.mean()) if len(n) else None,
            'positive_quartiles': np.quantile(p, [0.25, 0.50, 0.75]).tolist() if len(p) else None,
            'negative_quartiles': np.quantile(n, [0.25, 0.50, 0.75]).tolist() if len(n) else None,
            'source_macro_within_plan_auc': mean(r['auc'] for r in per_source.values()) if per_source else None,
            'source_macro_within_plan_gap': mean(r['gap'] for r in per_source.values()) if per_source else None,
            'auc_below_half_sources': sum(r['auc'] < 0.5 for r in per_source.values()),
            'sources_with_both_labels_within_plan': len(per_source),
            'plans_with_both_labels': sum(map(len, grouped.values())), 'source_means': per_source}


def _disagreement(rows, field, scope, label):
    total, known, different = 0, 0, 0
    for row in rows:
        mask = (row.known_labels == label) & _domain(row, scope)
        valid, unequal = row.disagreement[field]
        total += int(mask.sum())
        known += int((mask & valid).sum())
        different += int((mask & unequal).sum())
    return {'total': total, 'applicable': known, 'different': different, 'share': divide(different, known)}


def heterophily_report(rows, seeds):
    scopes = ('overall', 'with_prior', 'without_prior', 'A', 'B', 'C')
    states = ['X', 'AX', 'A2X'] + [f'{seed}_{rep}' for seed in seeds for rep in ('H', 'AH', 'Z')]
    return {
        'similarity': {scope: {state: _similarity(rows, state, scope) for state in states} for scope in scopes},
        'categorical_disagreement': {
            scope: {field: {key: _disagreement(rows, field, scope, label)
                            for key, label in (('positive', 1), ('negative', 0))}
                    for field in ('type', 'scope', 'functional_zone')}
            for scope in scopes},
    }
