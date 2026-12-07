"""Replay the Phase 05-A plan reviews against the frozen Phase 04 sample pool."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from math import comb
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from PIL import Image

from audit_annotation import valid_point
from audit_p0 import digest
from semantics_p1 import DATASET, read_json, source_assets


REVIEW = DATASET / 'access_review'
REVIEW_VERSION = '05-A.1'
OUTPUT_FILES = ('direct_access.jsonl', 'supervision_scope.jsonl', 'summary.json')


def node_pair(ids, nodes):
    if len(ids) != 2 or ids[0] == ids[1] or any(node not in nodes for node in ids):
        raise ValueError(f'Invalid space pair: {ids}')
    return tuple(sorted(ids))


def area_pairs(areas):
    """Return same-area pairs. Overlap never joins two areas into one."""
    return {pair for area in areas for pair in combinations(sorted(area['space_ids']), 2)}


def supervision_pairs(access, areas):
    """Build the binary label domain without treating unreviewed pairs as zeros."""
    positive = {tuple(sorted(pair)) for pair in access}
    negative = area_pairs(areas) - positive
    return positive, negative


def original_relations(data, nodes):
    types, access, openings = Counter(), {}, {}
    width, height = (data['image'][key] for key in ('width', 'height'))
    for relation in data['relations']:
        kind = relation['type']
        types[kind] += 1
        if kind == 'entrance':
            if relation['source'] is not None or relation['target'] not in nodes:
                raise ValueError(f'Invalid entrance: {relation}')
            continue
        pair = node_pair([relation['source'], relation['target']], nodes)
        if kind in {'service', 'shared_wall'} and not relation.get('openings'):
            continue
        if kind != 'access' or pair in access:
            raise ValueError(f'Unexpected or repeated relation: {relation}')
        access[pair] = relation['id']
        for opening in relation.get('openings', []):
            opening_id = opening['id']
            if opening_id in openings or not valid_point(opening['position_px'], width, height):
                raise ValueError(f'Invalid or repeated opening: {opening}')
            openings[opening_id] = (relation['id'], pair, opening['kind'])
    return types, access, openings


def verify_svg(path, openings):
    seen = {}
    for _, element in ElementTree.iterparse(path, ('end',)):
        attrs = element.attrib
        if 'data-opening-id' in attrs:
            opening = attrs['data-opening-id']
            if opening in seen:
                raise ValueError(f'SVG repeats opening {opening}')
            pair = tuple(sorted((attrs['data-source'], attrs['data-target'])))
            seen[opening] = (attrs['data-relation-id'], pair, attrs['data-kind'])
        element.clear()
    if seen != openings:
        raise ValueError('SVG and annotation disagree on opening identifiers, endpoints or kinds')


def validate_evidence(entry, size):
    box = entry['box_px']
    if (not isinstance(box, list) or len(box) != 4 or any(type(x) is not int for x in box)
            or not (0 <= box[0] < box[2] <= size[0] and 0 <= box[1] < box[3] <= size[1])):
        raise ValueError(f'Invalid original-image crop: {box}')
    if not entry['basis'].strip():
        raise ValueError('Each spatial decision needs a review basis')


def replay_plan(sample, index, review):
    sample_id = sample['sample_id']
    assets = source_assets(sample)
    data = read_json(assets['annotation'])
    nodes = [space['id'] for space in data['spaces']]
    if nodes != index['space_ids'] or len(set(nodes)) != len(nodes):
        raise ValueError('Annotation nodes disagree with the Phase 04 index')
    node_ids = set(nodes)
    size = (data['image']['width'], data['image']['height'])
    with Image.open(assets['image']) as image:
        if image.size != size:
            raise ValueError('Image size differs from the annotation coordinate frame')
    types, original, openings = original_relations(data, node_ids)
    counts = {'nodes': len(nodes), 'relation_rows': types.total(),
              'recorded_access': len(original), 'valid_openings': len(openings)}
    if counts != sample['annotation_counts']:
        raise ValueError('Annotation counts differ from the frozen inventory')
    verify_svg(assets['svg'], openings)

    areas = review['areas']
    if not review['scope_note'].strip():
        raise ValueError('Missing plan scope review')
    for area in areas:
        ids = area['space_ids']
        if len(set(ids)) != len(ids) or len(ids) < 2 or set(ids) - node_ids:
            raise ValueError(f'Invalid supervision area: {ids}')
        validate_evidence(area, size)

    edits = {'add': set(), 'remove': set(), 'withhold': set()}
    for change in review['changes']:
        validate_evidence(change, size)
        pair = node_pair(change['space_ids'], node_ids)
        action = change['action']
        existing_id = original.get(pair)
        if (any(pair in pairs for pairs in edits.values())
                or action not in edits
                or (action == 'add') != (existing_id is None)
                or change.get('relation_id') != existing_id):
            raise ValueError(f'Invalid or conflicting decision: {change}')
        edits[action].add(pair)

    retained = original.keys() - edits['remove'] - edits['withhold']
    access = sorted(retained | edits['add'])
    positive, negative = supervision_pairs(access, areas)
    if edits['withhold'] & negative:
        raise ValueError('A deferred pair is inside a negative-label area')
    supervised = positive | negative
    stats = {
        'nodes': len(nodes), 'within_plan_pairs': comb(len(nodes), 2),
        'raw_relation_rows': types.total(), 'raw_service_rows': types['service'],
        'raw_shared_wall_rows': types['shared_wall'], 'raw_entrance_rows': types['entrance'],
        'raw_access': len(original), 'retained_access': len(retained), 'added_access': len(edits['add']),
        'removed_access': len(edits['remove']), 'withheld_access': len(edits['withhold']),
        'reviewed_access': len(positive), 'negative_pairs': len(negative),
        'unknown_pairs': comb(len(nodes), 2) - len(supervised),
        'supervised_nodes': len({node for pair in supervised for node in pair}),
        'area_nodes': len({node for area in areas for node in area['space_ids']}),
        'negative_nodes': len({node for pair in negative for node in pair}),
        'scope_areas': len(areas), 'plans': 1, 'plans_with_negatives': int(bool(negative)),
        'plans_with_edits': int(any(edits.values())),
    }
    return ({'sample_id': sample_id, 'space_ids': nodes, 'access': access},
            {'sample_id': sample_id, 'areas': areas, 'scope_note': review['scope_note'], 'counts': stats})


def write_jsonl(path, rows):
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')


def build(decision_path, output):
    manifest_path = DATASET / 'manifest.json'
    index_path = DATASET / 'features/node_features_index.json'
    manifest = read_json(manifest_path)
    index = read_json(index_path)
    all_decisions = read_json(decision_path)
    inputs = {path: digest(path) for path in (decision_path, manifest_path, index_path,
                                              index_path.parent / index['matrix'])}
    if (all_decisions['version'] != REVIEW_VERSION
            or inputs[manifest_path] != index['source_sha256']['manifest.json']
            or inputs[manifest_path] != all_decisions['manifest_sha256']
            or inputs[index_path] != all_decisions['node_index_sha256']
            or inputs[index_path.parent / index['matrix']] != index['matrix_sha256']):
        raise ValueError('Review decisions, source inventory and Phase 04 features must match')
    samples = manifest['samples']
    reviews = all_decisions['plans']
    sample_ids = [row['sample_id'] for row in samples]
    if (len(sample_ids) != 110 or len(set(sample_ids)) != len(sample_ids)
            or sample_ids != [row['sample_id'] for row in index['plans']]
            or set(reviews) != set(sample_ids)):
        raise ValueError('The inventory, reviews and node index must cover the same 110 plans')

    relations, scopes = [], []
    rows_count = 0
    totals = Counter()
    by_class = defaultdict(Counter)
    for sample, plan_index in zip(samples, index['plans'], strict=True):
        sample_id = sample['sample_id']
        try:
            relation, scope = replay_plan(sample, plan_index, reviews[sample_id])
        except (ValueError, KeyError, OSError, ElementTree.ParseError) as error:
            raise ValueError(f'{sample_id}: {error}') from error
        end = rows_count + len(relation['space_ids'])
        if (plan_index['row_start'], plan_index['row_stop']) != (rows_count, end):
            raise ValueError(f'{sample_id}: inconsistent Phase 04 matrix row range')
        rows_count = end
        relations.append(relation)
        scopes.append(scope)
        totals.update(scope['counts'])
        by_class[sample['sample_class']].update(scope['counts'])

    if index['shape'] != [10523, 74] or rows_count != index['shape'][0]:
        raise ValueError('Unexpected Phase 04 feature matrix shape or row count')
    if any(digest(path) != fingerprint for path, fingerprint in inputs.items()):
        raise RuntimeError('An input changed during replay')

    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase05a-', dir=output) as temp:
        staging = Path(temp)
        write_jsonl(staging / OUTPUT_FILES[0], relations)
        write_jsonl(staging / OUTPUT_FILES[1], scopes)
        summary = {'review_version': REVIEW_VERSION, 'inputs_sha256': {path.name: hash_value
                   for path, hash_value in inputs.items()},
                   'outputs_sha256': {name: digest(staging / name) for name in OUTPUT_FILES[:2]},
                   'totals': dict(totals), 'by_sample_class': dict(sorted(by_class.items()))}
        (staging / OUTPUT_FILES[2]).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
            encoding='utf-8', newline='\n',
        )
        for name in OUTPUT_FILES:
            (staging / name).replace(output / name)
    return totals


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--decisions', type=Path, default=REVIEW / 'decisions.json')
    parser.add_argument('--output', type=Path, default=REVIEW)
    args = parser.parse_args()
    stats = build(args.decisions.resolve(), args.output.resolve())
    print(f"{stats['plans']} plans, {stats['nodes']} nodes, {stats['reviewed_access']} direct access pairs, "
          f"{stats['negative_pairs']} eligible negative pairs")
