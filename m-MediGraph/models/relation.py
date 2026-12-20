"""Frequency, MLP and GCN models for symmetric direct-access scoring."""

from collections import Counter
import math

import numpy as np
import torch
from torch import nn


MODEL_NAMES = ('Frequency', 'MLP', 'GCN')


def normalized_adjacency(num_nodes, prior_edges, device):
    """Return D^(-1/2)(A+I)D^(-1/2) in the frozen feature row order."""
    adjacency = torch.eye(num_nodes, device=device)
    if prior_edges:
        endpoints = torch.tensor([(i, j) for i, j, _ in prior_edges], device=device)
        left, right = endpoints.unbind(1)
        adjacency[left, right] = 1
        adjacency[right, left] = 1
    inv_sqrt_degree = adjacency.sum(dim=1).rsqrt()
    return inv_sqrt_degree[:, None] * adjacency * inv_sqrt_degree[None, :]


class PairNetwork(nn.Module):
    def set_decoder(self, hidden):
        self.decode = nn.Sequential(nn.Linear(2 * hidden, hidden), nn.ReLU(), nn.Linear(hidden, 1))

    def score_pairs(self, embeddings, pairs):
        left, right = embeddings[pairs].unbind(dim=1)
        pair_features = torch.cat(((left - right).abs(), left * right), dim=-1)
        return self.decode(pair_features).squeeze(-1)

    def forward(self, features, adjacency, pairs):
        return self.score_pairs(self.encode(features, adjacency), pairs)


class RelationNetwork(PairNetwork):
    def __init__(self, num_features, hidden, *, use_graph):
        super().__init__()
        self.use_graph = use_graph
        self.first = nn.Linear(num_features, hidden)
        self.second = nn.Linear(hidden, hidden)
        self.set_decoder(hidden)

    def encode(self, features, adjacency):
        if self.use_graph:
            if adjacency is None:
                raise ValueError('GCN requires the normalized prior adjacency')
            features = adjacency @ features
        hidden = self.first(features).relu()
        if self.use_graph:
            hidden = adjacency @ hidden
        return self.second(hidden)

def pair_key(left, right):
    return (left, right) if left <= right else (right, left)


class Frequency:
    """Smoothed exact signatures backed off to unordered use pairs and a global rate."""

    def __init__(self, use_slice, prior_strength):
        if not math.isfinite(prior_strength) or prior_strength <= 0:
            raise ValueError('Frequency smoothing strength must be positive')
        self.use_slice = use_slice
        self.prior_strength = prior_strength
        self._state = None

    def encode(self, features, adjacency):
        values = features.detach().cpu().numpy().astype(np.uint8, copy=False)
        signatures = tuple(row.tobytes().hex() for row in np.packbits(values, axis=1))
        use = values[:, self.use_slice]
        use_ids = tuple(np.where(use.any(axis=1), use.argmax(axis=1), -1).tolist())
        return signatures, use_ids

    def fit(self, training_plans):
        exact_total, exact_pos, use_total, use_pos = (Counter() for _ in range(4))
        for batch in training_plans:
            signatures, use_ids = self.encode(batch.features, None)
            for (i, j), label in zip(batch.pairs.tolist(), batch.labels.tolist(), strict=True):
                exact = pair_key(signatures[i], signatures[j])
                use = pair_key(use_ids[i], use_ids[j])
                exact_total[exact] += 1
                exact_pos[exact] += int(label)
                use_total[use] += 1
                use_pos[use] += int(label)
        if not exact_total:
            raise ValueError('Frequency requires labeled training pairs')
        self._state = {
            'positive': exact_pos.total(), 'labeled': exact_total.total(),
            'exact': {key: (exact_pos[key], count) for key, count in exact_total.items()},
            'use': {key: (use_pos[key], count) for key, count in use_total.items()},
        }

    def score_pairs(self, encoding, pairs):
        if self._state is None:
            raise ValueError('Fit or load Frequency before scoring')
        signatures, use_ids = encoding
        state, strength = self._state, self.prior_strength
        base = (state['positive'] + 1) / (state['labeled'] + 2)
        logits = []
        for i, j in pairs.tolist():
            pos, count = state['use'].get(pair_key(use_ids[i], use_ids[j]), (0, 0))
            backoff = (pos + strength * base) / (count + strength)
            pos, count = state['exact'].get(pair_key(signatures[i], signatures[j]), (0, 0))
            rate = (pos + strength * backoff) / (count + strength)
            logits.append(math.log(rate) - math.log1p(-rate))
        return torch.tensor(logits, dtype=torch.float32, device=pairs.device)

    def state_dict(self):
        if self._state is None:
            raise ValueError('Fit Frequency before saving its state')
        return self._state

    def load_state_dict(self, state):
        self._state = state
