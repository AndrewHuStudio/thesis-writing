"""Fixed-budget assessment and preregistered adoption gates for 08-B."""

from collections import defaultdict
from statistics import mean

import numpy as np

from evaluation.multidimensional import divide
from evaluation.relation_metrics import rank_weights


METHODS = ('Frequency', 'MLP', 'GCN', 'constant', 'rule', 'gate')
FIELDS = ('recall', 'precision', 'unknown_share', 'source_macro_recall', 'A', 'B', 'C',
          'same_zone', 'cross_zone', 'missing')


def plan_counts(row, states, scores):
    p = row.candidate
    weights, *_ = rank_weights(scores, min(p.nodes, len(p.labels)))
    all_pairs = np.ones(len(p.labels), dtype=bool)
    masks = {'overall': all_pairs, p.sample_class: all_pairs,
             'same_zone': states == 1, 'cross_zone': states == 2, 'missing': states == 0}
    return {name: {
        'positive': int((p.labels[mask] == 1).sum()),
        'hits': float(weights[mask & (p.labels == 1)].sum()),
        'false_hits': float(weights[mask & (p.labels == 0)].sum()),
        'unknown_selected': float(weights[mask & (p.labels < 0)].sum()),
    } for name, mask in masks.items()}


def _roll(rows):
    positive = sum(row['positive'] for row in rows)
    hits = sum(row['hits'] for row in rows)
    false_hits = sum(row['false_hits'] for row in rows)
    unknown = sum(row['unknown_selected'] for row in rows)
    return {'positive': positive, 'hits': hits, 'false_hits': false_hits, 'unknown_selected': unknown,
            'recall': divide(hits, positive), 'precision': divide(hits, hits + false_hits),
            'unknown_share': divide(unknown, hits + false_hits + unknown)}


def summarize_plans(records):
    strata, sources, folds = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in records:
        for name, values in row['counts'].items():
            strata[name].append(values)
        sources[row['source']].append(row['counts']['overall'])
        folds[str(row['fold'])].append(row)
    groups = {key: _roll(items) for key, items in strata.items()}
    by_source = {source: _roll(items) for source, items in sources.items()}
    overall = groups['overall'] | {'source_macro_recall': mean(
        row['recall'] for row in by_source.values() if row['recall'] is not None)}
    by_fold = {fold: _roll([row['counts']['overall'] for row in plans]) for fold, plans in folds.items()}
    return overall | {key: groups[key]['recall'] for key in FIELDS[4:]} | {
        'strata': groups, 'by_source': by_source, 'by_fold': by_fold}


def difference(results, candidate, control):
    pairs = [(row[candidate], row[control]) for row in results.values()]
    by_seed = {key: [a[key] - b[key] for a, b in pairs] for key in FIELDS}
    folds = pairs[0][0]['by_fold']
    by_fold = {fold: mean(a['by_fold'][fold]['recall'] - b['by_fold'][fold]['recall'] for a, b in pairs) for fold in folds}
    sources = pairs[0][0]['by_source']
    by_source = {source: mean(a['by_source'][source]['recall'] - b['by_source'][source]['recall'] for a, b in pairs)
                 for source in sources if pairs[0][0]['by_source'][source]['positive']}

    def recall_without(data, source):
        rest = data['by_source'][source]
        return (data['hits'] - rest['hits']) / (data['positive'] - rest['positive'])

    without = {source: mean(recall_without(a, source) - recall_without(b, source) for a, b in pairs) for source in sources}
    return {'mean': {key: mean(values) for key, values in by_seed.items()},
            'by_seed': by_seed, 'fold_recall_deltas': by_fold, 'source_recall_deltas': by_source,
            'omit_source_recall_deltas': without}


def _gates(comp, *, incumbent):
    delta = comp['mean']
    gates = {
        'recall_minimum': delta['recall'] >= (0.02 if incumbent else 0.01),
        'positive_at_least_four_folds': sum(value > 1e-12 for value in comp['fold_recall_deltas'].values()) >= 4,
        'source_recall_not_lower': delta['source_macro_recall'] >= -1e-12,
        'precision_guardrail': delta['precision'] >= (-0.02 if incumbent else -1e-12),
    }
    if incumbent:
        gates.update({'unknown_share_guardrail': delta['unknown_share'] <= 0.02} |
                     {f'{key}_recall_not_lower': delta[key] >= -1e-12 for key in ('A', 'same_zone', 'cross_zone')})
    return gates


def adoption(results):
    comparisons = {}
    for candidate in METHODS[3:]:
        for control in METHODS[:3]:
            comparisons[candidate, control] = difference(results, candidate, control)
    for candidate, control in (('rule', 'constant'), ('gate', 'constant'), ('gate', 'rule')):
        comparisons[candidate, control] = difference(results, candidate, control)
    gates = {
        f'{candidate}_vs_{control}': _gates(comp, incumbent=control == 'Frequency')
        for (candidate, control), comp in comparisons.items() if control in ('Frequency', 'constant', 'rule')
    }

    def passes(candidate, control):
        return all(gates[f'{candidate}_vs_{control}'].values())

    rule = passes('rule', 'Frequency') and passes('rule', 'constant')
    gate = passes('gate', 'Frequency') and passes('gate', 'constant')
    if gate and (not rule or passes('gate', 'rule')):
        adopted = 'gate'
    elif rule:
        adopted = 'rule'
    else:
        adopted = 'independent_experts'
    return {'means': {name: {key: mean(seed[name][key] for seed in results.values()) for key in FIELDS}
                      for name in METHODS},
            'comparisons': {f'{a}_vs_{b}': comp for (a, b), comp in comparisons.items()},
            'gates': gates, 'adoption': adopted}
