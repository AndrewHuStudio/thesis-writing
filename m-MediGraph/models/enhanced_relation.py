"""Shallow, relation-aware propagation over the frozen GCN prior."""

import torch
from torch import nn

from models.relation import PairNetwork


RELATIONS = ('local', 'business', 'circulation')
ARCHITECTURES = {
    'U': (1, True, True),
    'B': (3, False, False),
    'C': (3, True, False),
    'D': (3, True, True),
    'D-no-residual': (3, False, True),
}


def normalized_relations(num_nodes, edges, rule_family, device):
    adjacency = torch.zeros((len(RELATIONS), num_nodes, num_nodes), device=device)
    if edges:
        indices = torch.tensor([(RELATIONS.index(rule_family[rule]), i, j) for i, j, rule in edges],
                               device=device)
        relation, left, right = indices.unbind(1)
        adjacency[relation, left, right] = 1
        adjacency[relation, right, left] = 1
    scale = (1 + adjacency.sum(dim=(0, 2))).rsqrt()
    return adjacency * (scale[:, None] * scale[None, :])


class EnhancedBlock(nn.Module):
    def __init__(self, hidden, relations):
        super().__init__()
        self.own = nn.Linear(hidden, hidden)
        self.message = nn.Linear(hidden, hidden, bias=False)
        self.theta = nn.Parameter(torch.zeros(relations, hidden))

    def forward(self, hidden, adjacency):
        messages = adjacency @ self.message(hidden)
        gains = 2 * self.theta.sigmoid()
        return (self.own(hidden) + (messages * gains[:, None, :]).sum(dim=0)).relu()


class EnhancedRelationNetwork(PairNetwork):
    def __init__(self, num_features, hidden, architecture):
        super().__init__()
        self.relation_count, self.residual, self.fusion = ARCHITECTURES[architecture]
        self.project = nn.Linear(num_features, hidden)
        self.first = EnhancedBlock(hidden, self.relation_count)
        self.second = EnhancedBlock(hidden, self.relation_count)
        self.set_decoder(hidden)

    def encode(self, features, adjacency):
        initial = self.project(features).relu()
        first = self.first(initial, adjacency)
        if self.residual:
            first = first + initial
        second = self.second(first, adjacency)
        if self.residual:
            second = second + first
        return (initial + first + second) / 3 if self.fusion else second
