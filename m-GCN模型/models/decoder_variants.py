"""07-C diagnostics: parameter-matched symmetric spatial-pair decoders."""

import math
from dataclasses import dataclass

import torch
from torch import nn

from models.enhanced_relation import RELATIONS
from models.relation import RelationNetwork


@dataclass(frozen=True)
class PairFeatures:
    zone: torch.Tensor
    scope: torch.Tensor
    typed: torch.Tensor
    shared: torch.Tensor
    degree: torch.Tensor

    @classmethod
    def prepare(cls, features, edges, blocks, families):
        def codes(block):
            start, stop, not_applicable = blocks[block]
            active = features[:, start:stop]
            code = active.argmax(dim=1)
            known = active.any(dim=1) & (code != not_applicable)
            return torch.where(known, code, -1)

        n = features.shape[0]
        typed = torch.zeros((len(RELATIONS), n, n), dtype=torch.bool, device=features.device)
        if edges:
            triples = [(RELATIONS.index(families[rule]), i, j) for i, j, rule in edges]
            kind, left, right = torch.tensor(triples, device=features.device).unbind(1)
            typed[kind, left, right] = True
            typed[kind, right, left] = True
        aggregate = typed.any(dim=0).to(features.dtype)
        return cls(codes('zone'), codes('scope'), typed, aggregate @ aggregate.T, aggregate.sum(dim=1))

    def select(self, pairs):
        i, j = pairs.unbind(dim=1)
        fields = []
        for codes in (self.zone, self.scope):
            left, right = codes[i], codes[j]
            known = (left >= 0) & (right >= 0)
            fields.extend(((known & (left == right))[:, None], known[:, None]))
        common = self.shared[i, j]
        union = self.degree[i] + self.degree[j] - common
        return torch.cat((*fields, self.typed[:, i, j].T,
                          (common.log1p() / math.log(max(2, len(self.degree))))[:, None],
                          (common / union.clamp_min(1))[:, None]), dim=1).to(dtype=common.dtype)


class DecoderVariant(RelationNetwork):
    """Keep the 07 encoder and vary only the decoder and its optional pair inputs."""

    def __init__(self, num_features, hidden, *, use_graph, variant):
        if variant not in ('sum', 'exchange', 'relations'):
            raise ValueError(f'Unknown decoder variant: {variant}')
        super().__init__(num_features, hidden, use_graph=use_graph)
        self.variant = variant
        self.uses_pair_features = variant == 'relations'
        if variant != 'exchange':
            input_width = 3 * hidden if variant == 'sum' else 2 * hidden + 9
            base_parameters = (2 * hidden + 2) * hidden
            width = max(1, round(base_parameters / (input_width + 2)))
            self.decode = nn.Sequential(nn.Linear(input_width, width), nn.ReLU(), nn.Linear(width, 1))

    def encode(self, features, adjacency):
        if self.uses_pair_features:
            graph, context = adjacency
            return super().encode(features, graph), context
        return super().encode(features, adjacency)

    def score_pairs(self, encoding, pairs):
        if self.uses_pair_features:
            embeddings, context = encoding
        else:
            embeddings = encoding
        left, right = embeddings[pairs].unbind(dim=1)
        if self.variant == 'exchange':
            lr = self.decode(torch.cat((left, right), dim=-1))
            rl = self.decode(torch.cat((right, left), dim=-1))
            return ((lr + rl) * 0.5).squeeze(-1)
        pair = ((left - right).abs(), left * right)
        extra = left + right if self.variant == 'sum' else context.select(pairs)
        return self.decode(torch.cat((*pair, extra), dim=-1)).squeeze(-1)
