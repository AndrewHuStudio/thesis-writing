"""Build Phase 05-B graphs and structural statistics from Phase 04 inputs."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from encode_nodes_p1 import DATASET, INDEX_NAME, MATRIX_NAME, active_columns, feature_layout, read_json, sha256
from prior_metrics_p1 import compare_plan, summarize
from prior_rules_p1 import BACKBONE_CAP, DEGREE_CAPS, RULE_FAMILY, VERSION, Space, build_edges


PRIOR = DATASET / 'prior_graph'
GRAPHS_NAME = 'graphs.jsonl'
STRUCTURE_NAME = 'structure.json'
FREEZE_NAME = 'freeze.json'
SOURCES = ('manifest.json', 'taxonomy.json', 'space_semantics.jsonl',
           f'features/{INDEX_NAME}', f'features/{MATRIX_NAME}')
CONSTRUCTION = ('build_prior_p1.py', 'prior_rules_p1.py', 'prior_metrics_p1.py', 'encode_nodes_p1.py')


def source_hashes(dataset):
    return {name: sha256(dataset / name) for name in SOURCES}


def code_hashes():
    return {name: sha256(Path(__file__).with_name(name)) for name in CONSTRUCTION}


def read_semantic_plans(dataset, fingerprints):
    manifest = read_json(dataset / 'manifest.json')
    taxonomy = read_json(dataset / 'taxonomy.json')
    index = read_json(dataset / 'features' / INDEX_NAME)
    matrix = np.load(dataset / 'features' / MATRIX_NAME, allow_pickle=False)
    expected_sources = {name: fingerprints[name] for name in SOURCES[:3]}
    if (index['source_sha256'] != expected_sources or manifest['taxonomy']['sha256'] != expected_sources['taxonomy.json']
            or index['matrix'] != MATRIX_NAME or index['matrix_sha256'] != fingerprints[f'features/{MATRIX_NAME}']
            or index['taxonomy_version'] != taxonomy['version']):
        raise ValueError('The semantic export, catalog, taxonomy and Phase 04 features must match')
    if index['shape'] != [10523, 74] or list(matrix.shape) != index['shape'] or matrix.dtype != np.uint8:
        raise ValueError('Invalid fixed Phase 04 feature matrix')

    samples, plans = manifest['samples'], index['plans']
    sample_ids = [sample['sample_id'] for sample in samples]
    if len(sample_ids) != 110 or len(set(sample_ids)) != 110 or sample_ids != [plan['sample_id'] for plan in plans]:
        raise ValueError('The catalog and Phase 04 index must contain the same 110 plans in order')
    _, lookup = feature_layout(taxonomy)
    if tuple(lookup) != Space._fields:
        raise ValueError('Phase 04 semantics differ from the prior input fields')
    with (dataset / 'space_semantics.jsonl').open(encoding='utf-8') as stream:
        row_start = 0
        for sample, plan in zip(samples, plans, strict=True):
            sample_id, space_ids = plan['sample_id'], plan['space_ids']
            row_stop = row_start + len(space_ids)
            if (plan['row_start'] != row_start or plan['row_stop'] != row_stop or row_stop > len(matrix)
                    or len(space_ids) != len(set(space_ids)) or len(space_ids) != sample['annotation_counts']['nodes']):
                raise ValueError(f'{sample_id}: invalid Phase 04 row span or node IDs')
            spaces = []
            for i, space_id in enumerate(space_ids, start=row_start):
                line = stream.readline()
                if not line:
                    raise ValueError(f'{sample_id}/{space_id}: missing semantic data')
                row = json.loads(line)
                if (row['sample_id'], row['space_id']) != (sample_id, space_id):
                    raise ValueError(f'{sample_id}/{space_id}: semantic order differs from Phase 04')
                columns = active_columns(row, lookup, f'{sample_id}/{space_id}')
                if (np.flatnonzero(matrix[i]).tolist() != columns or not np.all(matrix[i, columns] == 1)):
                    raise ValueError(f'{sample_id}/{space_id}: semantics differ from the encoded feature row')
                spaces.append(Space(*(row[field] for field in Space._fields)))
            yield plan, sample['sample_class'], spaces, matrix[row_start:row_stop]
            row_start = row_stop
        if row_start != len(matrix) or stream.readline():
            raise ValueError('Phase 04 matrix and semantic rows must cover the same nodes')


def write_json(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8'))


def build(dataset, output):
    inputs, implementation = source_hashes(dataset), code_hashes()
    output.mkdir(parents=True, exist_ok=True)
    stats = []
    with TemporaryDirectory(prefix='.phase05b-', dir=output) as temp:
        staging = Path(temp)
        with (staging / GRAPHS_NAME).open('w', encoding='utf-8', newline='\n') as stream:
            for plan, sample_class, spaces, matrix in read_semantic_plans(dataset, inputs):
                edges, truncated = build_edges(spaces)
                graph = plan | {'sample_class': sample_class, 'edges': edges}
                stream.write(json.dumps(graph, ensure_ascii=False, separators=(',', ':')) + '\n')
                stats.append({'sample_id': plan['sample_id'], 'sample_class': sample_class}
                             | compare_plan(spaces, edges, matrix, truncated))
        aggregate = summarize(stats)
        write_json(staging / STRUCTURE_NAME, {'version': VERSION, 'aggregate': aggregate, 'plans': stats})
        if inputs != source_hashes(dataset) or implementation != code_hashes():
            raise RuntimeError('Source data or implementation changed during construction')
        write_json(staging / FREEZE_NAME, {
            'version': VERSION, 'inputs_sha256': inputs, 'code_sha256': implementation,
            'outputs_sha256': {name: sha256(staging / name) for name in (GRAPHS_NAME, STRUCTURE_NAME)},
            'rule_family': RULE_FAMILY, 'degree_caps_regular_hub': DEGREE_CAPS,
            'backbone_circulation_degree_cap': BACKBONE_CAP,
            'edge_columns': ['local_row_i', 'local_row_j', 'rule'],
        })
        for name in (GRAPHS_NAME, STRUCTURE_NAME, FREEZE_NAME):
            (staging / name).replace(output / name)
    return aggregate['all']['prior']


def read_frozen(dataset, prior):
    freeze = read_json(prior / FREEZE_NAME)
    if (freeze['version'] != VERSION or freeze['inputs_sha256'] != source_hashes(dataset)
            or freeze['code_sha256'] != code_hashes()
            or freeze['outputs_sha256'] != {name: sha256(prior / name) for name in (GRAPHS_NAME, STRUCTURE_NAME)}):
        raise ValueError('The prior or its inputs differ from the frozen construction')
    return freeze


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=PRIOR)
    args = parser.parse_args()
    totals = build(DATASET, args.output.resolve())
    print(f"{totals['plans']} plans, {totals['nodes']} nodes, {totals['edges']} prior edges")
