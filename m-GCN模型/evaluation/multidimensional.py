"""Tie-aware validation metrics for 07-E."""

from collections import defaultdict
from math import ceil, comb

import numpy as np

from evaluation.candidate_selection import summarize_counts
from evaluation.relation_metrics import rank_weights


RATES = (0.5, 1, 2, 3, 5, 10)
NODE_KS = (1, 3, 5, 10)


def divide(numerator, denominator):
    return numerator / denominator if denominator else None


def classification(labels, scores, *, curve=False, threshold=0.0):
    """ROC and stepwise AP at distinct score levels, with unknowns removed."""
    known = labels >= 0
    labels, scores = labels[known], scores[known]
    order = np.argsort(-scores, kind='stable')
    ordered = scores[order]
    ends = np.flatnonzero(np.r_[ordered[1:] != ordered[:-1], True]) if len(order) else np.empty(0, dtype=int)
    tp = np.r_[0, np.cumsum(labels[order], dtype=int)[ends]]
    fp = np.r_[0, ends + 1] - tp
    positive, negative = int(tp[-1]), int(fp[-1])
    precision = np.divide(tp, tp + fp, out=np.zeros(len(tp)), where=(tp + fp) > 0)
    recall = tp / positive if positive else None
    fpr = fp / negative if negative else None
    i = int(np.count_nonzero(ordered[ends] >= threshold))
    hits, false = int(tp[i]), int(fp[i])
    result = {
        'positive': positive, 'negative': negative, 'unknown': int((~known).sum()),
        'roc_auc': float(np.trapezoid(recall, fpr)) if positive and negative else None,
        'average_precision': float(np.dot(np.diff(recall), precision[1:])) if positive else None,
        'threshold': threshold, 'precision': divide(hits, hits + false), 'recall': divide(hits, positive),
        'f1': divide(2 * hits, positive + hits + false),
        'confusion': {'tp': hits, 'fp': false, 'tn': negative - false, 'fn': positive - hits},
    }
    if curve:
        result['curve'] = {
            'threshold': [None] + ordered[ends].tolist(),
            'tp': tp.tolist(), 'fp': fp.tolist(), 'tn': (negative - fp).tolist(), 'fn': (positive - tp).tolist(),
            'precision': [None] + precision[1:].tolist(),
            'recall': recall.tolist() if positive else None, 'fpr': fpr.tolist() if negative else None,
            'f1': [divide(2 * int(t), positive + int(t) + int(f)) for t, f in zip(tp, fp, strict=True)],
        }
    return result


def node_rank(labels, scores):
    order = np.argsort(-scores, kind='stable')
    ranked = scores[order]
    ordered = labels[order]
    starts = np.r_[0, np.flatnonzero(ranked[1:] != ranked[:-1]) + 1]
    sizes = np.diff(np.r_[starts, len(order)])
    positives = np.add.reduceat(ordered == 1, starts)
    unknowns = np.add.reduceat(ordered < 0, starts)
    if not positives.sum():
        raise ValueError('Node ranking requires at least one known positive neighbor')
    first = int(np.flatnonzero(positives)[0])
    n, p, start = int(sizes[first]), int(positives[first]), int(starts[first])
    # Probability of first positive at offset j, sampling within the first positive tie group.
    prob = p / n
    mrr = 0.0
    for offset in range(1, n - p + 2):
        mrr += prob / (start + offset)
        if offset <= n - p:
            prob *= (n - p - offset + 1) / (n - offset)
    output = {'mrr': mrr}
    for k in NODE_KS:
        slots = np.clip(k - starts, 0, sizes)
        drawn = int(slots[first])
        missed = comb(n - p, drawn) / comb(n, drawn)
        output[str(k)] = {
            'recall': float(np.dot(slots / sizes, positives) / positives.sum()),
            'hits': 1 - missed,
            'unknown_share': float(np.dot(slots / sizes, unknowns) / slots.sum()),
        }
    return output


def node_summary(plans, values, *, known_only):
    groups = defaultdict(list)
    totals = defaultdict(int)
    for plan, scores in zip(plans, values, strict=True):
        left, right = plan.pairs.T
        incident = np.full((plan.nodes, plan.nodes), -1, dtype=np.int64)
        incident[left, right] = incident[right, left] = np.arange(len(scores))
        keys = ('overall', plan.sample_class)
        for group in keys:
            totals[group] += plan.nodes
        for indexes in incident:
            indexes = indexes[indexes >= 0]
            labels = plan.labels[indexes]
            if not (labels == 1).any():
                continue
            keep = labels >= 0 if known_only else np.ones(len(labels), dtype=bool)
            measures = node_rank(labels[keep], scores[indexes[keep]])
            for group in keys:
                groups[group].append(measures)

    def mean(rows, field, k=None):
        return divide(sum(row[field] if k is None else row[str(k)][field] for row in rows), len(rows))

    return {group: {
        'nodes': total, 'eligible_nodes': len(groups[group]), 'mrr': mean(groups[group], 'mrr'),
        'at_k': {str(k): {name: mean(groups[group], name, k) for name in ('recall', 'hits', 'unknown_share')}
                 for k in NODE_KS},
    } for group, total in totals.items()}


def evaluate_model(plans, masks_by_plan, values):
    """Apply subgroup masks after ranking the full graph at the same budget."""
    domains = defaultdict(list)
    budgets = {}
    for plan, masks, scores in zip(plans, masks_by_plan, values, strict=True):
        for name, mask in masks.items():
            domains[name].append((plan.labels[mask], scores[mask]))
    binary = {
        name: classification(np.concatenate([row[0] for row in group]),
                             np.concatenate([row[1] for row in group]), curve=name == 'overall')
        for name, group in domains.items()
    }
    for rate in RATES:
        by_group = defaultdict(lambda: np.zeros(7, dtype=float))
        base_rows = []
        for plan, masks, scores in zip(plans, masks_by_plan, values, strict=True):
            counts, weights = plan.evaluate(scores, rate)
            base_rows.append(counts)
            for name, mask in masks.items():
                labels, selected = plan.labels[mask], weights[mask]
                positive, negative, unknown = labels == 1, labels == 0, labels < 0
                by_group[name] += (len(labels), positive.sum(), negative.sum(), unknown.sum(),
                                   selected[positive].sum(), selected[negative].sum(), selected[unknown].sum())
        groups = {}
        for name, (count, positives, negatives, unknowns, tp, fp, un) in by_group.items():
            groups[name] = {
                'candidates': int(count), 'positive': int(positives), 'negative': int(negatives), 'unknown': int(unknowns),
                'selected': float(tp + fp + un), 'selected_positive': float(tp), 'selected_negative': float(fp),
                'selected_unknown': float(un), 'recall': divide(float(tp), positives),
                'precision': divide(float(tp), tp + fp), 'unknown_share': divide(float(un), tp + fp + un),
            }
        budgets[str(rate)] = {'overall': summarize_counts(base_rows), 'strata': groups}
    return {'budgets': budgets, 'binary': binary,
            'nodes': {domain: node_summary(plans, values, known_only=known_only)
                      for domain, known_only in (('all_candidates', False), ('known_only', True))}}
