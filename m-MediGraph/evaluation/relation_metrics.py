"""Evaluate a full candidate ranking under the frozen binary-label domain."""

from collections import Counter
from functools import lru_cache
import math

import numpy as np
import torch


def rank_weights(logits, budget):
    above = np.zeros(len(logits), dtype=bool)
    boundary = above.copy()
    slots = 0
    if budget:
        cutoff_index = len(logits) - budget
        cutoff = np.partition(logits, cutoff_index)[cutoff_index]
        above, boundary = logits > cutoff, logits == cutoff
        slots = budget - int(above.sum())
    tied = int(boundary.sum())
    weights = above.astype(np.float64) + boundary * (slots / tied if tied else 0)
    return weights, above, boundary, slots


def candidate_labels(batch, pairs):
    nodes = len(batch.plan.space_ids)
    truth = np.full((nodes, nodes), -1, dtype=np.int8)
    labeled_pairs = batch.pairs.cpu().numpy()
    truth[tuple(labeled_pairs.T)] = batch.labels.cpu().numpy()
    return truth[tuple(pairs.T)]


def known_cross_zone(plan, pairs, schema):
    start, stop = schema['zone_range']
    zone_features = plan.node_features[:, start:stop]
    zones = zone_features.argmax(axis=1)
    known = zone_features.any(axis=1) & (zones != schema['zone_not_applicable'])
    left, right = pairs.T
    return known[left] & known[right] & (zones[left] != zones[right])


def expected_node_coverage(pairs, nodes, above, boundary, slots):
    """Expected number of touched nodes under uniform cutoff-tie selection."""
    covered = np.bincount(pairs[above].ravel(), minlength=nodes) > 0
    expected = float(covered.sum())
    tied = int(boundary.sum())
    if tied:
        degree = np.bincount(pairs[boundary].ravel(), minlength=nodes)
        choices = math.comb(tied, slots)

        @lru_cache(maxsize=None)
        def touch_probability(incident):
            return 1 - math.comb(tied - incident, slots) / choices

        expected += sum(touch_probability(int(n)) for n in degree[~covered] if n)
    return expected


def rank_counts(batch, pairs, logits, budget_per_node, schema):
    pairs = pairs.cpu().numpy()
    logits = logits.cpu().numpy().astype(np.float64)
    if not np.isfinite(logits).all():
        raise ValueError(f'{batch.plan.sample_id}: candidate scores must be finite')
    nodes = len(batch.plan.space_ids)
    candidates = len(pairs)
    budget = min(candidates, math.ceil(nodes * budget_per_node))
    labels = candidate_labels(batch, pairs)
    positive, labeled = labels == 1, labels >= 0
    weights, above, boundary, slots = rank_weights(logits, budget)
    cross_positive = positive & known_cross_zone(batch.plan, pairs, schema)
    return {
        'nodes': nodes, 'candidates': candidates, 'budget': budget, 'positive': int(positive.sum()),
        'labeled': int(labeled.sum()), 'hits': float(weights[positive].sum()),
        'selected_labeled': float(weights[labeled].sum()),
        'selected_unknown': float(weights[~labeled].sum()),
        'cross_zone_positive': int(cross_positive.sum()),
        'cross_zone_hits': float(weights[cross_positive].sum()),
        'expected_covered_nodes': expected_node_coverage(pairs, nodes, above, boundary, slots),
        'binary_loss_sum': float(np.logaddexp(0, (1 - 2 * labels[labeled]) * logits[labeled]).sum()),
    }


def summarize(records):
    totals = Counter()
    for row in records:
        totals.update(row)

    def fraction(num, den):
        return totals[num] / totals[den] if totals[den] else None

    return dict(totals) | {
        'plans': len(records),
        'binary_bce': fraction('binary_loss_sum', 'labeled'),
        'recall': fraction('hits', 'positive'),
        'precision': fraction('hits', 'selected_labeled'),
        'f1': 2 * totals['hits'] / (totals['positive'] + totals['selected_labeled'])
        if totals['positive'] + totals['selected_labeled'] else None,
        'unknown_share': fraction('selected_unknown', 'budget'),
        'node_coverage': fraction('expected_covered_nodes', 'nodes'),
        'cross_zone_recall': fraction('cross_zone_hits', 'cross_zone_positive'),
    }


@torch.inference_mode()
def score_candidate_chunks(model, batch, *, reverse=False, chunk_size=4096):
    if chunk_size <= 0:
        raise ValueError('Candidate chunk size must be positive')
    encoding = model.encode(batch.features, batch.graph_for(model))
    pairs, logits = [], []
    for chunk in batch.candidate_chunks(chunk_size):
        scored = model.score_pairs(encoding, chunk.flip(1) if reverse else chunk)
        pairs.append(chunk.cpu())
        logits.append(scored.cpu())
    if not pairs:
        return torch.empty((0, 2), dtype=torch.long), torch.empty(0)
    return torch.cat(pairs), torch.cat(logits)


@torch.inference_mode()
def evaluate(model, plans, budget_per_node, schema, reference=None):
    if isinstance(model, torch.nn.Module):
        model.eval()
    counts, predictions = {}, {}
    for batch in plans:
        # Compare the restored model with reversed endpoints to verify both contracts on real candidates.
        pairs, logits = score_candidate_chunks(model, batch, reverse=reference is not None)
        sample_id = batch.plan.sample_id
        if reference is not None and not torch.equal(reference[sample_id], logits.cpu()):
            raise ValueError(f'{sample_id}: restored scores differ after reversing pair endpoints')
        predictions[sample_id] = logits.cpu()
        counts[sample_id] = rank_counts(batch, pairs, logits, budget_per_node, schema)
    return {
        'overall': summarize(list(counts.values())),
        'by_class': {c: summarize([counts[b.plan.sample_id] for b in plans if b.plan.sample_class == c])
                     for c in ('A', 'B', 'C')},
        'by_sample': {sample_id: summarize([row]) for sample_id, row in counts.items()},
    }, predictions
