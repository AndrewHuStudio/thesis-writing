"""All-candidate budget and known-label metrics for verified fold-out scores."""

from collections import defaultdict
from statistics import mean

import numpy as np

from evaluation.candidate_selection import summarize_counts
from evaluation.multidimensional import RATES, classification, divide, node_summary


def summarize_binary(rows, scores, subset):
    return classification(np.concatenate([rows[i].candidate.labels for i in subset]),
                          np.concatenate([scores[i] for i in subset]))


def _record(counts):
    positives, negatives, unknowns, hits, fp, un = counts
    return {'positive': int(positives), 'negative': int(negatives), 'unknown': int(unknowns),
            'hits': float(hits), 'false_hits': float(fp), 'unknown_selected': float(un),
            'recall': divide(float(hits), int(positives)),
            'precision': divide(float(hits), float(hits + fp)),
            'unknown_share': divide(float(un), float(hits + fp + un))}


def _plan_groups(row, weights, use_codes):
    labels = row.candidate.labels
    kinds = [labels == 1, labels == 0, labels < 0]
    fields = kinds + [weights * selected for selected in kinds]
    groups = {'overall': np.array([x.sum() for x in fields])}
    groups.update({name: np.array([x[mask].sum() for x in fields]) for name, mask in row.masks.items()})
    binned = np.array([np.bincount(row.use_pairs, weights=x, minlength=len(use_codes) ** 2)
                       for x in fields])
    for index in np.flatnonzero(binned[:3].sum(axis=0)):
        i, j = divmod(int(index), len(use_codes))
        groups[f'use:{use_codes[i]}|{use_codes[j]}'] = binned[:, index]
    return groups


def evaluate_model(rows, scores, use_codes):
    plans = [row.candidate for row in rows]
    by_fold = {fold: [i for i, row in enumerate(rows) if row.fold == fold] for fold in range(1, 6)}
    n_budget = [plan.evaluate(logits, 1) for plan, logits in zip(plans, scores, strict=True)]
    counts, weights = map(list, zip(*n_budget, strict=True))
    all_groups = defaultdict(lambda: np.zeros(6))
    fold_groups = defaultdict(lambda: defaultdict(lambda: np.zeros(6)))
    group_sources = defaultdict(lambda: defaultdict(lambda: np.zeros(2)))
    all_sources = defaultdict(list)
    for i, (row, selection) in enumerate(zip(rows, weights, strict=True)):
        source = row.candidate.source
        all_sources[source].append(counts[i])
        for key, group in _plan_groups(row, selection, use_codes).items():
            all_groups[key] += group
            fold_groups[row.fold][key] += group
            if group[0]:
                group_sources[key][source] += group[[0, 3]]
    strata = {key: _record(value) | {'positive_sources': len(group_sources[key]),
                                   'source_macro_recall': (mean(h / p for p, h in group_sources[key].values())
                                                           if group_sources[key] else None)}
              for key, value in all_groups.items()}
    source_metrics = {source: summarize_counts(items) for source, items in all_sources.items()}
    budgets = {}
    for rate in RATES:
        row_counts = counts if rate == 1 else [plan.evaluate(vector, rate)[0]
                                               for plan, vector in zip(plans, scores, strict=True)]
        budgets[str(rate)] = summarize_counts(row_counts)
    return weights, {
        'budgets': budgets, 'binary_pooled': summarize_binary(rows, scores, list(range(len(rows)))),
        'nodes': {key: node_summary(plans, scores, known_only=known)
                  for key, known in (('all_candidates', False), ('known_only', True))},
        'strata': strata, 'source_counts': source_metrics,
        'by_fold': {fold: {'counts': summarize_counts([counts[i] for i in ids]),
                          'binary': summarize_binary(rows, scores, ids),
                          'strata': {key: _record(value) for key, value in fold_groups[fold].items()}}
                    for fold, ids in by_fold.items()},
    }


def complementarity(rows, weights, experts):
    group = defaultdict(lambda: defaultdict(float))
    for i, row in enumerate(rows):
        p = row.candidate.labels == 1
        vectors = [weights[name][i] for name in experts]
        union = 1 - np.prod(1 - np.stack(vectors), axis=0)
        hits = [float(vector[p].sum()) for vector in vectors]
        stats = {'budget': min(row.candidate.nodes, len(p)), 'positive': int(p.sum()),
                 'expected_union_slots': float(union.sum()), 'expected_union_hits': float(union[p].sum()),
                 'oracle_hits': max(hits)}
        for j, name in enumerate(experts):
            exclusive = vectors[j][p] * np.prod([1 - vector[p] for k, vector in enumerate(vectors) if k != j], axis=0)
            stats[name] = hits[j]
            stats[f'only_{name}'] = float(exclusive.sum())
            for k in range(j):
                stats[f'overlap_{experts[k]}_{name}'] = float((vectors[k][p] * vectors[j][p]).sum())
        for key, value in stats.items():
            group['overall'][key] += value
            group[str(row.fold)][key] += value
    return {key: dict(row) | {'oracle_recall': row['oracle_hits'] / row['positive'],
                              'oracle_gain': (row['oracle_hits'] - max(row[name] for name in experts)) / row['positive']}
            for key, row in group.items()}
