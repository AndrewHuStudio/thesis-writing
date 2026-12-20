"""Source-cross-fitted Frequency logits and an additive training offset."""

from collections import defaultdict
from dataclasses import dataclass

import torch

from models.relation import Frequency, RelationNetwork
from training.data import PlanBatch


def fit_frequency(batches, schema, strength):
    frequency = Frequency(slice(*schema['use_range']), strength)
    frequency.fit(batches)
    return frequency


def cross_fit_frequency(batches, source_group, schema, strength):
    """Fit each table exclusively on batches outside the scored source."""
    groups = defaultdict(list)
    for batch in batches:
        groups[source_group(batch.plan.sample_id)].append(batch)
    if len(groups) < 2:
        raise ValueError('Frequency cross-fitting requires multiple distinct training sources')
    offsets, audit = {}, {}
    for source, held in sorted(groups.items()):
        fit_sources = sorted(groups.keys() - {source})
        fit_batches = [batch for key in fit_sources for batch in groups[key]]
        frequency = fit_frequency(fit_batches, schema, strength)
        for batch in held:
            encoding = frequency.encode(batch.features, None)
            offsets[batch.plan.sample_id] = frequency.score_pairs(encoding, batch.pairs)
        audit[source] = {
            'scored_ids': [batch.plan.sample_id for batch in held],
            'fit_sources': fit_sources,
            'fit_pairs': frequency.state_dict()['labeled'],
            'scored_pairs': sum(batch.labels.numel() for batch in held),
        }
    return offsets, audit


@dataclass(frozen=True, kw_only=True)
class ResidualBatch(PlanBatch):
    offsets: torch.Tensor

    def graph_for(self, model):
        return self.adjacency, self.offsets


def with_offsets(batch, pairs, offsets, device):
    """Keep offsets symmetric and fail closed on pairs without a supplied score."""
    n = len(batch.plan.space_ids)
    matrix = torch.full((n, n), float('nan'), dtype=batch.features.dtype, device=device)
    i, j = pairs.to(device).unbind(dim=1)
    fixed = offsets.detach().to(device)
    matrix[i, j] = matrix[j, i] = fixed
    return ResidualBatch(batch.plan, batch.features.to(device), batch.adjacency.to(device),
                         batch.pairs.to(device), batch.labels.to(device), offsets=matrix)


class ResidualNetwork(RelationNetwork):
    """Score the original neural branch plus a frozen Frequency logit."""

    def encode(self, features, graph):
        adjacency, offsets = graph
        return super().encode(features, adjacency), offsets

    def score_pairs(self, encoding, pairs):
        embeddings, offsets = encoding
        i, j = pairs.unbind(dim=1)
        return super().score_pairs(embeddings, pairs) + offsets[i, j]
