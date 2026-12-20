"""Compare verified-label and full-candidate ranking on the validation partition."""

from collections import Counter
import math

import numpy as np
import torch

from evaluation.relation_metrics import candidate_labels, rank_weights, score_candidate_chunks
from evaluation.selection_metrics import threshold_metrics
from models.relation import Frequency, pair_key


RATES = (0.5, 1.0, 2.0)
LABELS = {'positive': 1, 'negative': 0, 'unknown': -1}


class ValidationRanking:
    def __init__(self, batches):
        self.plans = []
        for batch in batches:
            pairs = batch.candidates().cpu().numpy()
            labels = candidate_labels(batch, pairs)
            prior = np.zeros((len(batch.plan.space_ids),) * 2, dtype=bool)
            for left, right, _ in batch.plan.prior_edges:
                prior[left, right] = True
            self.plans.append((batch, pairs, labels, prior[tuple(pairs.T)]))

    @torch.inference_mode()
    def predictions(self, model):
        if isinstance(model, torch.nn.Module):
            model.eval()
        return {batch.plan.sample_id: score_candidate_chunks(model, batch)[1]
                for batch, _, _, _ in self.plans}

    def quick(self, predictions):
        rows = list(self._rows(predictions))
        labels, logits = (np.concatenate(items) for items in zip(*[(lab, score) for _, _, lab, _, score in rows]))
        return (threshold_metrics(labels, logits) |
                summarize_budget([budget_counts(batch, lab, prior, score, 1.0)
                                  for batch, _, lab, prior, score in rows]))

    def _rows(self, predictions):
        for batch, pairs, labels, prior in self.plans:
            logits = predictions[batch.plan.sample_id].numpy()
            if logits.shape != labels.shape or not np.isfinite(logits).all():
                raise ValueError(f'{batch.plan.sample_id}: invalid full-candidate logits')
            yield batch, pairs, labels, prior, logits

    def detail(self, predictions, model):
        rows = list(self._rows(predictions))
        budgets = {str(rate): summarize_budget([budget_counts(batch, lab, prior, scores, rate)
                                                for batch, _, lab, prior, scores in rows])
                   for rate in RATES}
        by_class = {}
        for name in ('A', 'B', 'C'):
            group = [(batch, lab, prior, score) for batch, _, lab, prior, score in rows
                     if batch.plan.sample_class == name]
            if group:
                labels, logits = (np.concatenate(items) for items in zip(*[(lab, score) for _, lab, _, score in group]))
                by_class[name] = summarize_budget([budget_counts(*row, 1.0) for row in group]) | threshold_metrics(labels, logits)
        counts, unknown_above, source = Counter(), [], Counter()
        scores_by_label = {key: [] for key in LABELS}
        for batch, pairs, labels, _, logits in rows:
            k = min(len(logits), len(batch.plan.space_ids))
            weights, _, tied, slots = rank_weights(logits, k)
            n_tied = int(tied.sum())
            counts.update(unique_scores=int(np.unique(logits).size), candidates=len(logits),
                          partially_tied_graphs=int(0 < slots < n_tied),
                          partial_tie_slots=slots if 0 < slots < n_tied else 0,
                          partial_tie_pool=n_tied if 0 < slots < n_tied else 0)
            unknown = np.sort(logits[labels < 0])
            unknown_above.extend((len(unknown) - np.searchsorted(unknown, logits[labels == 1], side='right')).tolist())
            for key, code in LABELS.items():
                scores_by_label[key].extend(logits[labels == code].tolist())
            if isinstance(model, Frequency):
                signatures, uses = model.encode(batch.features, None)
                state = model.state_dict()
                for (i, j), weight, label in zip(pairs, weights, labels, strict=True):
                    if weight == 0:
                        continue
                    category = 'exact' if pair_key(signatures[i], signatures[j]) in state['exact'] else (
                        'use' if pair_key(uses[i], uses[j]) in state['use'] else 'global')
                    source[category+'_selected'] += weight
                    if label == 1:
                        source[category+'_hits'] += weight
        return {
            'budgets': budgets, 'by_class': by_class, 'ties': dict(counts),
            'logit_quantiles_50_90_99': {key: np.quantile(vals, (0.5, 0.9, 0.99)).tolist()
                                       for key, vals in scores_by_label.items()},
            'unknown_strictly_above_positive_median': float(np.median(unknown_above)),
            'frequency_selected_support': dict(source),
        }


def budget_counts(batch, labels, prior, scores, rate):
    k = min(math.ceil(len(batch.plan.space_ids) * rate), len(labels))
    weight, *_ = rank_weights(scores, k)
    known = labels >= 0
    oracle_weight, *_ = rank_weights(scores[known], min(k, int(known.sum())))
    positive = labels == 1
    outside = positive & ~prior
    return {
        'budget': k, 'positive': int(positive.sum()), 'labeled': int(known.sum()),
        'hits': float(weight[positive].sum()), 'labeled_selected': float(weight[known].sum()),
        'unknown_selected': float(weight[~known].sum()), 'without_prior_positive': int(outside.sum()),
        'without_prior_hits': float(weight[outside].sum()),
        'known_only_hits': float(oracle_weight[labels[known] == 1].sum()),
    }


def summarize_budget(rows):
    sums = Counter()
    for row in rows:
        sums.update(row)

    def ratio(numerator, denominator):
        return sums[numerator] / sums[denominator] if sums[denominator] else None

    return dict(sums) | {
        'recall': ratio('hits', 'positive'), 'precision': ratio('hits', 'labeled_selected'),
        'unknown_share': ratio('unknown_selected', 'budget'),
        'without_prior_recall': ratio('without_prior_hits', 'without_prior_positive'),
        'known_only_recall': ratio('known_only_hits', 'positive'),
    }
