"""Training-only, leave-one-source-out diagnostic for shared prior neighborhoods."""

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from evaluation.multidimensional import classification


SMOOTHING = 8


@dataclass(frozen=True)
class PairContext:
    source: str
    sample_class: str
    label: int
    prior: bool
    count: int
    keys: tuple


def semantic_codes(features, bounds):
    return [int(row.argmax()) if row.any() else -1 for row in features[:, slice(*bounds)]]


def pair_contexts(plans, source_group, schema):
    for plan in plans:
        neighbors = [set() for _ in plan.space_ids]
        for i, j, _ in plan.prior_edges:
            neighbors[i].add(j)
            neighbors[j].add(i)
        types = semantic_codes(plan.node_features, schema['use_range'])
        zones = semantic_codes(plan.node_features, schema['zone_range'])
        degrees = np.searchsorted([1, 2, 5, 10], list(map(len, neighbors)), side='right')
        source = source_group(plan.sample_id)
        for label, pairs in ((1, plan.positive_pairs), (0, plan.negative_pairs)):
            for i, j in pairs:
                prior = j in neighbors[i]
                shared = neighbors[i] & neighbors[j]
                endpoints = tuple(sorted(((types[i], int(degrees[i])), (types[j], int(degrees[j])))))
                base = (endpoints, prior)
                count = base + (len(shared),)
                profile = tuple(sorted((types[k], zones[k]) for k in shared))
                yield PairContext(source, plan.sample_class, label, prior, len(shared), (base, count, count + (profile,)))


def score_contexts(rows):
    """Subtract the full queried source from every frequency table before smoothing."""
    totals = Counter((level, key, row.label) for row in rows
                     for level, key in enumerate((None, *row.keys)))
    source_totals = Counter((row.source, level, key, row.label) for row in rows
                            for level, key in enumerate((None, *row.keys)))
    scores, support = [], []
    for row in rows:
        probability = 0.5
        values, counts = [], []
        for level, key in enumerate((None, *row.keys)):
            pos, neg = (totals[level, key, label] - source_totals[row.source, level, key, label] for label in (1, 0))
            if level != 3 or row.count:
                probability = (pos + SMOOTHING * probability) / (pos + neg + SMOOTHING)
            if level:
                values.append(probability)
                counts.append(pos + neg)
        scores.append(values)
        support.append(counts)
    return np.asarray(scores), np.asarray(support)


def neighborhood_report(plans, source_group, schema):
    rows = list(pair_contexts(plans, source_group, schema))
    predictions, support = score_contexts(rows)
    labels = np.array([row.label for row in rows])
    sources = np.array([row.source for row in rows])
    classes = np.array([row.sample_class for row in rows])
    prior = np.array([row.prior for row in rows])
    shared = np.array([row.count > 0 for row in rows])
    domains = {'overall': np.ones(len(rows), dtype=bool), 'without_prior': ~prior, 'shared': shared,
               'shared_without_prior': shared & ~prior}
    domains.update({name: classes == name for name in ('A', 'B', 'C')})
    result = {}
    losses = -np.log(np.where(labels[:, None], predictions, 1 - predictions))
    for name, mask in domains.items():
        model_scores = {}
        for i, model in enumerate(('endpoints', 'count', 'semantic')):
            metrics = classification(labels[mask], predictions[mask, i], threshold=0.5)
            model_scores[model] = {
                'auc': metrics['roc_auc'], 'ap': metrics['average_precision'],
                'log_loss': float(losses[mask, i].mean()) if mask.any() else None,
                'supported_pairs': int((mask & (support[:, i] > 0) & (shared if i == 2 else True)).sum()),
            }
        source_deltas = {
            source: float((losses[members, 2] - losses[members, 1]).mean())
            for source in sorted(set(sources[mask]))
            if (members := (sources == source) & mask).any()
        }
        result[name] = {
            'pairs': int(mask.sum()), 'source_groups': len(source_deltas),
            'positive': int((mask & (labels == 1)).sum()), 'negative': int((mask & (labels == 0)).sum()),
            'positive_with_shared_neighbor': int((mask & shared & (labels == 1)).sum()),
            'negative_with_shared_neighbor': int((mask & shared & (labels == 0)).sum()),
            'semantic_log_loss_delta_by_source': source_deltas, 'probes': model_scores,
        }
    return {'partition': 'train', 'plans': len(plans), 'smoothing': SMOOTHING, 'domains': result}
