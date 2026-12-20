"""Validation-only architecture diagnostics using the existing tied budget ranking."""

from collections import Counter, defaultdict

import numpy as np

from evaluation.relation_metrics import candidate_labels, known_cross_zone, rank_counts, rank_weights, summarize


BUDGETS = (0.5, 1.0, 2.0)
HIGH_DEGREE = 15


def threshold_metrics(labels, logits):
    """AP is stepwise average precision over distinct score levels on verified pairs."""
    valid = labels >= 0
    labels, logits = labels[valid], logits[valid]
    positives = int((labels == 1).sum())
    predicted = logits >= 0  # Fixed sigmoid 0.5 diagnostic.
    count = int(predicted.sum())
    hits = int((predicted & (labels == 1)).sum())
    ap = None
    if positives:
        order = np.argsort(-logits, kind='stable')
        ranked = logits[order]
        last = np.flatnonzero(np.r_[ranked[1:] != ranked[:-1], True])
        tp = np.cumsum(labels[order])[last]
        ap = float(np.sum(np.diff(np.r_[0, tp]) / positives * tp / (last + 1)))
    return {
        'average_precision': ap, 'threshold_precision': hits / count if count else None,
        'threshold_recall': hits / positives if positives else None,
        'threshold_f1': 2 * hits / (positives + count) if positives + count else None,
    }


def graph_strata(plan, pairs, labels, schema, rule_family):
    size = len(plan.space_ids)
    neighbors = [[] for _ in range(size)]
    prior = np.zeros((size, size), dtype=bool)
    for i, j, rule in plan.prior_edges:
        family = rule_family[rule]
        neighbors[i].append((j, family))
        neighbors[j].append((i, family))
        prior[i, j] = True
    degree = np.array([len(row) for row in neighbors])
    signatures = {}
    groups = np.array([signatures.setdefault((row.tobytes(), tuple(sorted(neighborhood))), len(signatures))
                       for row, neighborhood in zip(plan.node_features, neighbors, strict=True)], dtype=np.int64)
    repeated = np.bincount(groups)[groups] > 1
    i, j = pairs.T
    left, right = groups[i], groups[j]
    same_context = repeated[i] | repeated[j]
    match = np.minimum(left, right) * len(signatures) + np.maximum(left, right)
    mixed = np.intersect1d(match[labels == 1], match[labels == 0])
    equivocal = np.isin(match, mixed)
    zero = (degree[i] == 0) | (degree[j] == 0)
    masks = {
        'with_prior': prior[i, j], 'without_prior': ~prior[i, j],
        'at_least_one_zero_degree': zero, 'both_nonzero_degree': ~zero,
        'at_least_one_equivalent_node': same_context, 'no_equivalent_node': ~same_context,
        'known_cross_zone': known_cross_zone(plan, pairs, schema),
        'at_least_one_high_degree': (degree[i] >= HIGH_DEGREE) | (degree[j] >= HIGH_DEGREE),
    }
    return masks, {'equivalent_nodes': int(repeated.sum()), 'candidate_pairs_with_equivalent_node': int(same_context.sum()),
                   'mixed_label_pair_signatures': len(mixed), 'candidate_pairs_with_mixed_signature': int(equivocal.sum()),
                   'positive_pairs_with_mixed_signature': int((equivocal & (labels == 1)).sum()),
                   'negative_pairs_with_mixed_signature': int((equivocal & (labels == 0)).sum())}


def mean_defined(rows):
    metrics = ('recall', 'precision', 'f1', 'binary_bce', 'unknown_share', 'node_coverage',
               'cross_zone_recall', 'average_precision', 'threshold_precision', 'threshold_recall', 'threshold_f1')
    means, counts = {}, {}
    for key in metrics:
        values = [row[key] for row in rows if row[key] is not None]
        means[key] = sum(values) / len(values) if values else None
        counts[key] = len(values)
    return means | {'defined_counts': counts}


def selection_metrics(plans, logits_by_id, schema, source_group, rule_family):
    by_sample = {}
    by_source = defaultdict(list)
    by_class = defaultdict(list)
    all_rows = []
    strata = defaultdict(Counter)
    sources, positive_sources = defaultdict(set), defaultdict(set)
    equivalent = Counter()
    for batch in plans:
        plan = batch.plan
        source = source_group(plan.sample_id)
        pairs = batch.candidates().cpu()
        logits = logits_by_id[plan.sample_id]
        labels = candidate_labels(batch, pairs.numpy())
        masks, counts = graph_strata(plan, pairs.numpy(), labels, schema, rule_family)
        equivalent.update(counts)
        ranked = {str(budget): rank_counts(batch, pairs, logits, budget, schema) for budget in BUDGETS}
        primary = ranked['1.0']
        weights, *_ = rank_weights(logits.numpy(), primary['budget'])
        diagnostics = {}
        for name, mask in masks.items():
            pos = mask & (labels == 1)
            record = {'candidates': int(mask.sum()), 'positive': int(pos.sum()),
                      'negative': int((mask & (labels == 0)).sum()), 'hits': float(weights[pos].sum())}
            diagnostics[name] = record
            strata[name].update(record)
            if record['candidates']:
                sources[name].add(source)
            if record['positive']:
                positive_sources[name].add(source)
        row = (ranked, labels, logits.numpy())
        by_sample[plan.sample_id] = {
            'source_group': source, 'class': plan.sample_class, 'ranked_counts': primary,
            'binary_threshold': threshold_metrics(labels, logits.numpy()), 'strata': diagnostics,
        }
        by_source[source].append(row)
        by_class[plan.sample_class].append(row)
        all_rows.append(row)

    def metrics(rows, budget='1.0'):
        labels = np.concatenate([row[1] for row in rows]) if rows else np.empty(0)
        logits = np.concatenate([row[2] for row in rows]) if rows else np.empty(0)
        return summarize([row[0][budget] for row in rows]) | threshold_metrics(labels, logits)

    source_scores = {source: metrics(rows) for source, rows in by_source.items()}
    return {
        'budgets': {str(rate): metrics(all_rows, str(rate)) for rate in BUDGETS},
        'macro_by_plan': mean_defined([metrics([row]) for row in all_rows]),
        'macro_by_source': mean_defined(list(source_scores.values())),
        'by_source': source_scores, 'by_sample': by_sample,
        'by_class': {label: metrics(rows) | {'source_groups': len({v['source_group'] for v in by_sample.values()
                                                                  if v['class'] == label})}
                     for label, rows in by_class.items()},
        'strata': {name: dict(counts) | {'unknown': counts['candidates'] - counts['positive'] - counts['negative'],
                                        'source_groups': len(sources[name]),
                                        'positive_source_groups': len(positive_sources[name]),
                                        'recall': counts['hits'] / counts['positive'] if counts['positive'] else None}
                   for name, counts in strata.items()},
        'equivalence': dict(equivalent),
    }
