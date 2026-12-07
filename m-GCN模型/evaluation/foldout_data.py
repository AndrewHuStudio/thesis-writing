"""Read and verify 08-A fold-out archives against the frozen candidate layout."""

from dataclasses import dataclass

import numpy as np
import torch

from evaluation.candidate_selection import CandidatePlan
from training.data import DATASET, RULE_FAMILY, ResearchDataset, feature_schema, prepare_plan, read_json
from training.phase08a import FOLDS_SHA256, NEURAL
from training.run import SELECTION_SEEDS, sha256


MODELS = ('Frequency', *NEURAL)


@dataclass
class FoldoutPlan:
    fold: int
    candidate: CandidatePlan
    known_labels: np.ndarray
    known_prior: np.ndarray
    masks: dict
    use_pairs: np.ndarray
    disagreement: dict
    scores: dict
    similarities: dict


def _codes(features, block):
    values = features[:, block['start']:block['stop']]
    indices = values.argmax(axis=1)
    applicable = values.any(axis=1)
    if 'not_applicable' in block['codes']:
        applicable &= indices != block['codes'].index('not_applicable')
    return np.where(applicable, indices, -1)


def attributes(batch, candidate, blocks):
    plan = batch.plan
    rows = candidate.pairs
    known = batch.pairs.numpy()
    edges = np.zeros((candidate.nodes, candidate.nodes), dtype=bool)
    for i, j, _ in plan.prior_edges:
        edges[i, j] = True
    prior = edges[tuple(rows.T)]
    fields = {name: _codes(plan.node_features, blocks[name]) for name in ('type', 'scope', 'functional_zone')}
    zones = fields['functional_zone'][rows]
    both_zones = (zones >= 0).all(axis=1)
    equal = zones[:, 0] == zones[:, 1]
    masks = {candidate.sample_class: np.ones(len(rows), dtype=bool), 'with_prior': prior, 'without_prior': ~prior,
             'same_zone': both_zones & equal, 'cross_zone': both_zones & ~equal}
    degrees = edges.sum(axis=0) + edges.sum(axis=1)
    _, inverse, counts = np.unique(plan.node_features, axis=0, return_inverse=True, return_counts=True)
    masks.update(zero_degree=(degrees[rows] == 0).any(axis=1),
                 repeated_semantics=(counts[inverse.ravel()][rows] > 1).any(axis=1))
    types = np.sort(fields['type'][rows] + 1, axis=1)
    use_pairs = types[:, 0] * (len(blocks['type']['codes']) + 1) + types[:, 1]
    disagreement = {}
    for name, indices in fields.items():
        both = indices[known]
        valid = (both >= 0).all(axis=1)
        disagreement[name] = (valid, valid & (both[:, 0] != both[:, 1]))
    return masks, use_pairs, disagreement, edges[tuple(known.T)]


def load_archives(root):
    dataset = ResearchDataset()
    schema = feature_schema()
    dataset_plans = {plan.sample_id: plan for key in ('train', 'val') for plan in dataset.plans(key)}
    source = dataset.source_group
    blocks = read_json(DATASET / 'features/node_features_index.json')['blocks']
    manifest = read_json(root / 'partitions.json')
    provenance = manifest['provenance']
    if provenance['split_sha256'] != dataset.split_sha256 or provenance['folds_sha256'] != FOLDS_SHA256:
        raise ValueError('Archived folds do not match the frozen data')
    rows, epoch_choices = [], {}
    for fold in manifest['folds']:
        index = fold['fold']
        directory = root / f'fold-{index}'
        record = read_json(directory / 'fold.json')
        if record['fold'] != fold or record['provenance'] != provenance:
            raise ValueError(f'{directory}: fold metadata mismatch')
        for filename, expected in record['files_sha256'].items():
            if sha256(directory / filename) != expected:
                raise ValueError(f'{directory / filename}: archived fingerprint mismatch')
        assessment = fold['partitions']['outer_assessment']['ids']
        if assessment != [row['id'] for row in record['layout']]:
            raise ValueError(f'{directory}: assessment sequence mismatch')
        epoch_choices[index] = {key: row['epoch'] for key, row in record['fitted'].items()}
        with (np.load(directory / 'logits.npz', allow_pickle=False) as logits_file,
              np.load(directory / 'similarities.npz', allow_pickle=False) as similarity_file):
            logits, sim = dict(logits_file), dict(similarity_file)
        expected_logits = {'Frequency'} | {f'{seed}_{name}' for seed in SELECTION_SEEDS for name in NEURAL}
        expected_sim = {'X', 'AX', 'A2X'} | {f'{seed}_{name}' for seed in SELECTION_SEEDS for name in ('H', 'AH', 'Z')}
        if logits.keys() != expected_logits or sim.keys() != expected_sim:
            raise ValueError(f'{directory}: unexpected model or representation keys')
        cstart, kstart = 0, 0
        for row in record['layout']:
            plan = dataset_plans[row['id']]
            batch = prepare_plan(plan, torch.device('cpu'))
            candidate = CandidatePlan.from_batch(batch, schema, source(plan.sample_id), RULE_FAMILY)
            cend, kend = cstart + len(candidate.labels), kstart + batch.labels.numel()
            if (row['space_ids'] != list(plan.space_ids) or row['candidates'] != cend - cstart
                    or row['known_pairs'] != kend - kstart):
                raise ValueError(f'{plan.sample_id}: candidate or supervision layout mismatch')
            masks, use_pairs, disagreement, known_prior = attributes(batch, candidate, blocks)
            rows.append(FoldoutPlan(index, candidate, batch.labels.numpy(), known_prior, masks, use_pairs, disagreement,
                                    {key: a[cstart:cend] for key, a in logits.items()},
                                    {key: a[kstart:kend] for key, a in sim.items()}))
            cstart, kstart = cend, kend
        if (any(a.shape != (cstart,) or not np.isfinite(a).all() for a in logits.values())
                or any(a.shape != (kstart,) or not np.isfinite(a).all() for a in sim.values())):
            raise ValueError(f'{directory}: archived scores are malformed')
    ids = {row.candidate.sample_id for row in rows}
    if ids != dataset_plans.keys() or len(rows) != len(ids):
        raise ValueError('Expected one set of fold-out scores per development plan')
    return rows, ['unknown', *blocks['type']['codes']], manifest, epoch_choices
