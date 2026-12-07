"""Adapt the frozen ResearchDataset to Torch without changing its data contract."""

from dataclasses import dataclass
from itertools import islice
from pathlib import Path
import sys

import torch

from models.relation import normalized_adjacency
from models.enhanced_relation import normalized_relations
from models.decoder_variants import PairFeatures


PROJECT = Path(__file__).resolve().parents[1]
# The phase 06 reader uses sibling imports from its existing script directory.
sys.path.append(str(PROJECT / 'data_processing'))
from research_dataset import ResearchDataset, ResearchPlan  # noqa: E402
from prior_rules_p1 import RULE_FAMILY  # noqa: E402
from semantics_p1 import DATASET, read_json  # noqa: E402


@dataclass(frozen=True)
class PlanBatch:
    plan: ResearchPlan
    features: torch.Tensor
    adjacency: torch.Tensor
    pairs: torch.Tensor
    labels: torch.Tensor
    typed_adjacency: torch.Tensor | None = None
    pooled_adjacency: torch.Tensor | None = None
    pair_features: PairFeatures | None = None

    def candidates(self):
        return pair_tensor(list(self.plan.candidate_pairs()), self.features.device)

    def candidate_chunks(self, chunk_size):
        pairs = self.plan.candidate_pairs()
        while chunk := list(islice(pairs, chunk_size)):
            yield pair_tensor(chunk, self.features.device)

    def graph_for(self, model):
        if getattr(model, 'uses_pair_features', False):
            if self.pair_features is None:
                raise ValueError('Relation decoder requires prepared spatial-pair features')
            return self.adjacency, self.pair_features
        relations = getattr(model, 'relation_count', 0)
        if not relations:
            return self.adjacency
        if self.typed_adjacency is None:
            raise ValueError('Enhanced GCN requires the prepared relation adjacencies')
        return self.pooled_adjacency if relations == 1 else self.typed_adjacency


def pair_tensor(pairs, device):
    return torch.tensor(pairs, dtype=torch.long, device=device).reshape(-1, 2)


def prepare_plan(plan, device, *, enhanced=False, pair_blocks=None):
    positive, negative = plan.positive_pairs, plan.negative_pairs
    features = torch.tensor(plan.node_features, dtype=torch.float32, device=device)
    adjacency = normalized_adjacency(len(plan.space_ids), plan.prior_edges, device)
    labels = torch.cat((torch.ones(len(positive), device=device), torch.zeros(len(negative), device=device)))
    typed = normalized_relations(len(plan.space_ids), plan.prior_edges, RULE_FAMILY, device) if enhanced else None
    pooled = typed.sum(dim=0, keepdim=True) if typed is not None else None
    context = (PairFeatures.prepare(features, plan.prior_edges, pair_blocks, RULE_FAMILY)
               if pair_blocks is not None else None)
    return PlanBatch(plan, features, adjacency, pair_tensor(positive + negative, device), labels, typed, pooled, context)


def prepare_splits(dataset, device, train_ids=None, val_ids=None, *, enhanced=False, explicit=False):
    def select(split, requested):
        available = {plan.sample_id: plan for plan in dataset.plans(split)}
        ids = tuple(available) if requested is None else tuple(requested)
        if not ids or len(ids) != len(set(ids)) or set(ids) - available.keys():
            raise ValueError(f'{split}: expected distinct IDs from the frozen {split} partition')
        return tuple(available[i] for i in ids)

    train, val = select('train', train_ids), select('val', val_ids)
    train_groups, val_groups = ({dataset.source_group(plan.sample_id) for plan in split} for split in (train, val))
    if train_groups & val_groups:
        raise ValueError('Training and validation source groups overlap')
    pair_blocks = pair_feature_schema() if explicit else None
    return tuple(tuple(prepare_plan(plan, device, enhanced=enhanced, pair_blocks=pair_blocks)
                       for plan in rows) for rows in (train, val))


def pair_feature_schema():
    blocks = read_json(DATASET / 'features/node_features_index.json')['blocks']
    return {name: (blocks[key]['start'], blocks[key]['stop'], blocks[key]['codes'].index('not_applicable'))
            for name, key in (('zone', 'functional_zone'), ('scope', 'scope'))}


def feature_schema():
    index = read_json(DATASET / 'features/node_features_index.json')
    use = index['blocks']['type']
    zones = index['blocks']['functional_zone']
    return {
        'features': index['shape'][1],
        'use_range': (use['start'], use['stop']),
        'zone_range': (zones['start'], zones['stop']),
        'zone_not_applicable': zones['codes'].index('not_applicable'),
    }
