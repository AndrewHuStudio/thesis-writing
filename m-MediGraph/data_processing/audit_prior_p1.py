"""Describe frozen 05-B overlap with 05-A labels without feeding the builder."""

import argparse
from collections import Counter, defaultdict
import json
from math import comb
from pathlib import Path

from build_access_p1 import REVIEW_VERSION, supervision_pairs
from build_prior_p1 import DATASET, FREEZE_NAME, GRAPHS_NAME, PRIOR, read_frozen, read_semantic_plans, write_json
from encode_nodes_p1 import read_json, sha256
from prior_metrics_p1 import ratio
from prior_rules_p1 import RULE_FAMILY, applicable_zone


COVERAGE_NAME = 'label_overlap.json'
ACCESS_OUTPUTS = ('direct_access.jsonl', 'supervision_scope.jsonl')


def json_lines(path):
    with path.open(encoding='utf-8') as stream:
        yield from map(json.loads, stream)


def measure(spaces, graph, access, scope):
    ids = graph['space_ids']
    positions = {space_id: i for i, space_id in enumerate(ids)}
    positive_ids, negative_ids = supervision_pairs(access['access'], scope['areas'])
    positive, negative = ({tuple(sorted((positions[a], positions[b]))) for a, b in pairs}
                          for pairs in (positive_ids, negative_ids))
    if (len(positive), len(negative)) != (scope['counts']['reviewed_access'], scope['counts']['negative_pairs']):
        raise ValueError(f"{graph['sample_id']}: 05-A label counts differ from the replayed supervision domain")
    prior = {(a, b): RULE_FAMILY[rule] for a, b, rule in graph['edges']}
    universe = comb(len(ids), 2)
    overlap = Counter({'positive': len(prior.keys() & positive), 'negative': len(prior.keys() & negative)})
    overlap['unknown'] = len(prior) - overlap.total()
    cross_positive = {(a, b) for a, b in positive if applicable_zone(spaces[a]) and applicable_zone(spaces[b])
                      and spaces[a].functional_zone != spaces[b].functional_zone}
    counts = {'prior_edges': len(prior), 'all_pairs': universe, 'positive': len(positive), 'negative': len(negative),
              'unknown': universe - len(positive) - len(negative), 'prior_positive': overlap['positive'],
              'prior_negative': overlap['negative'], 'prior_unknown': overlap['unknown'],
              'known_cross_zone_positive': len(cross_positive), 'prior_known_cross_zone_positive': len(prior.keys() & cross_positive)}
    by_family = defaultdict(Counter)
    for pair, family in prior.items():
        label = 'positive' if pair in positive else 'negative' if pair in negative else 'unknown'
        by_family[family][label] += 1
    return counts, by_family


def add_ratios(counts):
    return dict(counts) | {
        'positive_coverage': ratio(counts['prior_positive'], counts['positive']),
        'negative_coverage': ratio(counts['prior_negative'], counts['negative']),
        'known_cross_zone_positive_coverage': ratio(counts['prior_known_cross_zone_positive'], counts['known_cross_zone_positive']),
        'labelled_share_of_prior_edges': ratio(counts['prior_positive'] + counts['prior_negative'], counts['prior_edges']),
    }


def audit(dataset, prior, output):
    freeze = read_frozen(dataset, prior)
    freeze_hash = sha256(prior / FREEZE_NAME)
    review = dataset / 'access_review'
    paths = [review / name for name in (*ACCESS_OUTPUTS, 'summary.json')]
    source = {path.name: sha256(path) for path in paths}
    upstream = read_json(paths[-1])
    if upstream['review_version'] != REVIEW_VERSION or upstream['outputs_sha256'] != {
            name: source[name] for name in ACCESS_OUTPUTS}:
        raise ValueError('05-A label files differ from their replay summary')
    plans = []
    totals, categories = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    rows = zip(read_semantic_plans(dataset, freeze['inputs_sha256']), json_lines(prior / GRAPHS_NAME),
               json_lines(paths[0]), json_lines(paths[1]), strict=True)
    for (plan, sample_class, spaces, _), graph, access, scope in rows:
        sample_id = plan['sample_id']
        if (any(row['sample_id'] != sample_id for row in (graph, access, scope))
                or any(row['space_ids'] != plan['space_ids'] for row in (graph, access))):
            raise ValueError(f'{sample_id}: 05-A, 05-B and Phase 04 graph indices disagree')
        counts, groups = measure(spaces, graph, access, scope)
        plans.append({'sample_id': sample_id, 'sample_class': sample_class} | add_ratios(counts))
        for label in ('all', sample_class):
            totals[label].update(counts)
            for family, labels in groups.items():
                categories[label][family].update(labels)
    if sha256(prior / FREEZE_NAME) != freeze_hash or read_frozen(dataset, prior) != freeze or source != {
            path.name: sha256(path) for path in paths}:
        raise RuntimeError('The frozen graph or supervision changed during evaluation')
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, {'version': freeze['version'], 'freeze_sha256': freeze_hash, 'access_sha256': source,
                        'aggregate': {label: add_ratios(counts) | {'by_family': categories[label]}
                                      for label, counts in totals.items()}, 'plans': plans})
    return add_ratios(totals['all'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prior', type=Path, default=PRIOR)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    prior = args.prior.resolve()
    result = audit(DATASET, prior, (args.output or prior / COVERAGE_NAME).resolve())
    print(f"Frozen prior contains {result['prior_positive']} of {result['positive']} reviewed positive pairs")
