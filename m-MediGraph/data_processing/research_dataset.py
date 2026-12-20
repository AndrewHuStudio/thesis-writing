"""Read the frozen GCN research data with one supervision and candidate contract."""

from collections import Counter
from dataclasses import dataclass
from itertools import combinations
import json
from math import comb
from pathlib import Path

import numpy as np

from audit_p0 import digest
from build_access_p1 import REVIEW_VERSION, node_pair, supervision_pairs
from build_prior_p1 import SOURCES, read_frozen, read_semantic_plans
from encode_nodes_p1 import INDEX_NAME, MATRIX_NAME
from semantics_p1 import DATASET, read_json


SPLITS = ('train', 'val', 'test')
CLASSES = ('A', 'B', 'C')
FORMAT = 'gcn-research-phase-06'
SEED = 20261207
ACCESS = 'access_review/direct_access.jsonl'
SCOPE = 'access_review/supervision_scope.jsonl'
PRIOR = 'prior_graph/graphs.jsonl'
ASSETS = (*SOURCES, ACCESS, SCOPE, 'access_review/summary.json',
          'access_review/decisions.json', PRIOR, 'prior_graph/freeze.json',
          'prior_graph/structure.json')


@dataclass(frozen=True)
class ResearchPlan:
    sample_id: str
    sample_class: str
    space_ids: tuple[str, ...]
    node_features: np.ndarray
    prior_edges: tuple[tuple[int, int, str], ...]
    positive_pairs: tuple[tuple[int, int], ...]
    negative_pairs: tuple[tuple[int, int], ...]

    def candidate_pairs(self):
        """Enumerate all undirected within-plan pairs in local index order."""
        return combinations(range(len(self.space_ids)), 2)


def asset_hashes(dataset):
    return {name: digest(dataset / name) for name in ASSETS}


def read_plans_by_id(path):
    result = {}
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            sample_id = row['sample_id']
            if sample_id in result:
                raise ValueError(f'{path}: duplicate plan {sample_id}')
            result[sample_id] = row
    return result


def read_research_plans(dataset, fingerprints):
    prior = read_frozen(dataset, dataset / 'prior_graph')
    review = read_json(dataset / 'access_review/summary.json')
    review_inputs = {name: fingerprints[path] for name, path in (
        ('decisions.json', 'access_review/decisions.json'), ('manifest.json', 'manifest.json'),
        (INDEX_NAME, f'features/{INDEX_NAME}'), (MATRIX_NAME, f'features/{MATRIX_NAME}'))}
    if (review['review_version'] != REVIEW_VERSION or review['inputs_sha256'] != review_inputs
            or review['outputs_sha256'] != {Path(path).name: fingerprints[path] for path in (ACCESS, SCOPE)}):
        raise ValueError('Direct-access data differ from the accepted supervision inputs or outputs')

    relations, scopes, graphs = (read_plans_by_id(dataset / path) for path in (ACCESS, SCOPE, PRIOR))
    decisions = read_json(dataset / 'access_review/decisions.json')['plans']
    plans = {}
    for index, sample_class, _, features in read_semantic_plans(dataset, fingerprints):
        sample_id = index['sample_id']
        relation, scope, graph = (rows.get(sample_id) for rows in (relations, scopes, graphs))
        space_ids = tuple(index['space_ids'])
        if (sample_class not in CLASSES or relation is None or scope is None or graph is None
                or relation['space_ids'] != index['space_ids'] or graph['sample_class'] != sample_class
                or any(graph[key] != index[key] for key in ('space_ids', 'row_start', 'row_stop'))):
            raise ValueError(f'{sample_id}: feature, supervision and prior nodes are misaligned')

        local = {space_id: row for row, space_id in enumerate(space_ids)}
        access = [node_pair(pair, local) for pair in relation['access']]
        areas = scope['areas']
        for area in areas:
            ids = area['space_ids']
            if len(ids) != len(set(ids)) or set(ids) - local.keys():
                raise ValueError(f'{sample_id}: invalid supervision area members')
        positive, negative = supervision_pairs(access, areas)
        withheld = {node_pair(change['space_ids'], local) for change in decisions[sample_id]['changes']
                    if change['action'] == 'withhold'}
        counts = (len(positive), len(negative), comb(len(local), 2) - len(positive) - len(negative))
        if (len(positive) != len(access) or withheld & (positive | negative)
                or counts != tuple(scope['counts'][key] for key in
                                   ('reviewed_access', 'negative_pairs', 'unknown_pairs'))):
            raise ValueError(f'{sample_id}: invalid or inconsistent supervision')

        edges = tuple(tuple(edge) for edge in graph['edges'])
        if (any(type(i) is not int or type(j) is not int or not 0 <= i < j < len(local)
                or rule not in prior['rule_family'] for i, j, rule in edges)
                or len({(i, j) for i, j, _ in edges}) != len(edges)):
            raise ValueError(f'{sample_id}: invalid prior edge')

        def local_pairs(pairs):
            return tuple(sorted(tuple(sorted((local[a], local[b]))) for a, b in pairs))

        features.setflags(write=False)
        plans[sample_id] = ResearchPlan(sample_id, sample_class, space_ids, features, edges,
                                        local_pairs(positive), local_pairs(negative))
    if any(rows.keys() != plans.keys() for rows in (relations, scopes, graphs, decisions)):
        raise ValueError('Feature, supervision and prior files must cover the same sample IDs')
    return plans


def validate_partitions(plans, groups, partitions):
    if set(partitions) != set(SPLITS) or any(not ids for ids in partitions.values()):
        raise ValueError('Expected nonempty train, val and test partitions')
    by_sample = {sample_id: group for group, ids in groups.items() for sample_id in ids}
    if (any(not ids for ids in groups.values()) or by_sample.keys() != plans.keys()
            or sum(map(len, groups.values())) != len(plans)):
        raise ValueError('Source groups must partition the sample pool exactly once')
    counts = Counter(sample_id for ids in partitions.values() for sample_id in ids)
    if counts.keys() != plans.keys() or any(count != 1 for count in counts.values()):
        raise ValueError('Splits must cover the sample pool exactly once')
    source_uses = Counter(group for ids in partitions.values() for group in {by_sample[i] for i in ids})
    if any(count != 1 for count in source_uses.values()):
        raise ValueError('A source group crosses split boundaries')
    for split in SPLITS:
        for sample_class in CLASSES:
            rows = [plans[i] for i in partitions[split] if plans[i].sample_class == sample_class]
            eligible = {by_sample[row.sample_id] for row in rows if row.positive_pairs and row.negative_pairs}
            if len(eligible) < (1 if split == 'train' else 2):
                raise ValueError(f'{split}/{sample_class}: insufficient sources with both labels')
            if split != 'train' and any(not row.positive_pairs or not row.negative_pairs for row in rows):
                raise ValueError(f'{split}/{sample_class}: a holdout plan lacks binary supervision')
    return by_sample


class ResearchDataset:
    """Shared entry point for Frequency, MLP, GCN and ablations."""

    def __init__(self, directory=DATASET):
        directory = Path(directory)
        split_file = directory / 'splits.json'
        fingerprint = digest(split_file)
        split = read_json(split_file)
        fingerprints = asset_hashes(directory)
        if (split['format'] != FORMAT or split['seed'] != SEED or split['assets_sha256'] != fingerprints):
            raise ValueError('The split, seed or research data differ from the phase 06 freeze')
        plans = read_research_plans(directory, fingerprints)
        self._source_group = validate_partitions(plans, split['source_groups'], split['partitions'])
        if asset_hashes(directory) != fingerprints or digest(split_file) != fingerprint:
            raise RuntimeError('Research data changed during loading')
        self.seed = split['seed']
        self.split_sha256 = fingerprint
        self._plans = plans
        self._partitions = split['partitions']

    def plans(self, split):
        return tuple(self._plans[sample_id] for sample_id in self._partitions[split])

    def source_group(self, sample_id):
        return self._source_group[sample_id]
