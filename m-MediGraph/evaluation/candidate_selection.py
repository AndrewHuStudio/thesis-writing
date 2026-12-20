"""Tie-aware rank fusion and fixed-budget undirected candidate selection."""

from collections import Counter
from dataclasses import dataclass
import math

import numpy as np

from evaluation.relation_metrics import candidate_labels, expected_node_coverage, known_cross_zone, rank_weights


HUB_DEGREE = 15
LABEL_CLASSES = {'positive': 1, 'negative': 0, 'unknown': -1}


def midrank_priority(scores):
    """Doubled zero-based ascending midrank. Larger values have higher priority."""
    _, group, count = np.unique(scores, return_inverse=True, return_counts=True)
    return (2 * count.cumsum() - count - 1)[group]


def fused_priority(frequency, neural, frequency_quarters):
    """Use integer priorities so analytically equal weighted ranks stay tied."""
    return frequency_quarters * midrank_priority(frequency) + (4 - frequency_quarters) * midrank_priority(neural)


def node_priorities(pairs, scores, nodes):
    """Use the weaker incident rank and do not reserve a slot for any node."""
    left, right = pairs.T
    edge_ids = np.full((nodes, nodes), -1, dtype=np.int64)
    edge_ids[left, right] = edge_ids[right, left] = np.arange(len(scores))
    ranks = np.zeros_like(edge_ids)
    for vertex, incident in enumerate(edge_ids):
        neighbors = np.flatnonzero(incident >= 0)
        ranks[vertex, neighbors] = midrank_priority(scores[incident[neighbors]])
    return np.minimum(ranks[left, right], ranks[right, left])


def selection_priorities(pairs, scores, nodes):
    local = node_priorities(pairs, scores, nodes)
    # Common integer denominator for the mean of the two normalized ranks.
    mixed = midrank_priority(scores) * max(1, nodes - 2) + local * max(1, len(scores) - 1)
    return {'node': local, 'mixed': mixed}


@dataclass(frozen=True)
class CandidatePlan:
    sample_id: str
    sample_class: str
    source: str
    nodes: int
    pairs: np.ndarray
    labels: np.ndarray
    without_prior_positive: np.ndarray
    cross_positive: np.ndarray
    hubs: np.ndarray

    @classmethod
    def from_batch(cls, batch, schema, source, rule_family):
        plan = batch.plan
        pairs = batch.candidates().cpu().numpy()
        labels = candidate_labels(batch, pairs)
        size = len(plan.space_ids)
        prior = np.zeros((size, size), dtype=bool)
        transport_degree = np.zeros(size, dtype=np.int64)
        for i, j, rule in plan.prior_edges:
            prior[i, j] = True
            if rule_family[rule] == 'circulation':
                transport_degree[i] += 1
                transport_degree[j] += 1
        positive = labels == 1
        return cls(plan.sample_id, plan.sample_class, source, size, pairs, labels,
                   positive & ~prior[tuple(pairs.T)], positive & known_cross_zone(plan, pairs, schema),
                   transport_degree >= HUB_DEGREE)

    def evaluate(self, scores, rate):
        if scores.shape != self.labels.shape or not np.isfinite(scores).all():
            raise ValueError(f'{self.sample_id}: invalid candidate scores')
        k = min(math.ceil(rate * self.nodes), len(scores))
        weights, above, tied, slots = rank_weights(scores, k)
        loads = np.bincount(self.pairs.ravel(), np.repeat(weights, 2), minlength=self.nodes)
        top_nodes = math.ceil(0.05 * self.nodes)
        counts = {
            'nodes': self.nodes, 'hub_nodes': int(self.hubs.sum()), 'candidates': len(scores), 'budget': k,
            'endpoints': 2 * k, 'hub_endpoints': float(loads[self.hubs].sum()),
            'top_endpoints': float(np.partition(loads, self.nodes - top_nodes)[-top_nodes:].sum()),
            'covered_nodes': expected_node_coverage(self.pairs, self.nodes, above, tied, slots),
            'positive': int((self.labels == 1).sum()),
            'without_prior_positive': int(self.without_prior_positive.sum()),
            'without_prior_hits': float(weights[self.without_prior_positive].sum()),
            'cross_positive': int(self.cross_positive.sum()),
            'cross_hits': float(weights[self.cross_positive].sum()),
        }
        counts.update({key+'_selected': float(weights[self.labels == value].sum())
                       for key, value in LABEL_CLASSES.items()})
        return counts, weights


def overlap_counts(labels, left, right):
    both = left * right
    parts = {'intersection': both, 'left_only': left - both, 'right_only': right - both}
    return {part: {key: float(mass[labels == value].sum()) for key, value in LABEL_CLASSES.items()}
            for part, mass in parts.items()}


def summarize_counts(rows):
    counts = Counter()
    for row in rows:
        counts.update(row)

    def div(numerator, denominator):
        return numerator / denominator if denominator else None

    hits = counts['positive_selected']
    return dict(counts) | {
        'recall': div(hits, counts['positive']),
        'precision': div(hits, hits + counts['negative_selected']),
        'unknown_share': div(counts['unknown_selected'], counts['budget']),
        'node_coverage': div(counts['covered_nodes'], counts['nodes']),
        'without_prior_recall': div(counts['without_prior_hits'], counts['without_prior_positive']),
        'cross_zone_recall': div(counts['cross_hits'], counts['cross_positive']),
        'hub_share': div(counts['hub_endpoints'], counts['endpoints']),
        'top_node_share': div(counts['top_endpoints'], counts['endpoints']),
    }
