"""Encode the five approved GCN V2 semantic fields into a dense binary matrix."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

DATASET = Path(__file__).resolve().parents[1] / 'datasets'
BLOCK_WIDTHS = {'type': 42, 'level': 6, 'known': 1, 'scope': 10, 'functional_zone': 15}
UNKNOWN = 'unknown'
MATRIX_NAME = 'node_features.npy'
INDEX_NAME = 'node_features_index.json'


def read_json(path):
    return json.loads(path.read_bytes())


def sha256(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def feature_layout(taxonomy):
    if taxonomy['semantic_fields'].keys() != BLOCK_WIDTHS.keys():
        raise ValueError('The active taxonomy must describe exactly the five approved fields')

    blocks, lookup = {}, {}
    start = 0
    for field, width in BLOCK_WIDTHS.items():
        vocabulary = taxonomy[taxonomy['semantic_fields'][field]['vocabulary']]
        codes = sorted(vocabulary.keys() - {UNKNOWN})
        if len(codes) != width:
            raise ValueError(f'{field}: expected {width} feature columns, found {len(codes)}')
        if field == 'known' and codes != ['confirmed']:
            raise ValueError('The confirmation column must represent confirmed function')
        stop = start + width
        blocks[field] = {'start': start, 'stop': stop, 'codes': codes}
        lookup[field] = {code: start + offset for offset, code in enumerate(codes)}
        start = stop
    return blocks, lookup


def active_columns(row, lookup, locator):
    columns = []
    for field, positions in lookup.items():
        code = row.get(field)
        if code == UNKNOWN:
            continue
        if not isinstance(code, str) or code not in positions:
            raise ValueError(f'{locator}: missing or invalid {field} value {code!r}')
        columns.append(positions[code])
    return columns


def encode_rows(stream, samples, lookup, matrix):
    plans = []
    row_index = 0
    for sample in samples:
        sample_id = sample['sample_id']
        row_start = row_index
        space_ids, seen = [], set()
        for _ in range(sample['annotation_counts']['nodes']):
            line = stream.readline()
            if not line:
                raise ValueError(f'{sample_id}: missing space rows in semantic data')
            row = json.loads(line)
            sid = row.get('space_id')
            if row.get('sample_id') != sample_id or not isinstance(sid, str) or not sid or sid in seen:
                raise ValueError(f'Unexpected or duplicate node at matrix row {row_index}: {sample_id}/{sid}')
            matrix[row_index, active_columns(row, lookup, f'{sample_id}/{sid}')] = 1
            space_ids.append(sid)
            seen.add(sid)
            row_index += 1
        plans.append({'sample_id': sample_id, 'row_start': row_start, 'row_stop': row_index,
                      'space_ids': space_ids})
    if stream.readline():
        raise ValueError('Semantic data contains extra rows beyond the fixed catalog')
    return plans


def run(dataset, output):
    taxonomy = read_json(dataset / 'taxonomy.json')
    manifest = read_json(dataset / 'manifest.json')
    semantics = read_json(dataset / 'semantic_summary.json')
    source_payloads = ('taxonomy.json', 'manifest.json', 'space_semantics.jsonl')
    fingerprints = {name: sha256(dataset / name) for name in source_payloads}
    expected = {'taxonomy.json': manifest['taxonomy']['sha256'],
                'manifest.json': semantics['source_fingerprints']['manifest.json'],
                'space_semantics.jsonl': semantics['artifacts']['space_semantics.jsonl']}
    if fingerprints != expected or fingerprints['taxonomy.json'] != semantics['source_fingerprints']['taxonomy.json']:
        raise ValueError('The catalog, taxonomy and semantic export must come from the same verified run')

    samples = manifest['samples']
    if len({sample['sample_id'] for sample in samples}) != len(samples) or len(samples) != manifest['sample_count']:
        raise ValueError('The catalog has duplicate or missing plans')
    shape = (sum(sample['annotation_counts']['nodes'] for sample in samples), sum(BLOCK_WIDTHS.values()))
    if shape[0] != semantics['raw_annotation_totals']['nodes']:
        raise ValueError('The catalog and semantic export disagree on the number of spaces')

    blocks, lookup = feature_layout(taxonomy)
    matrix = np.zeros(shape, dtype=np.uint8)
    with (dataset / 'space_semantics.jsonl').open(encoding='utf-8') as stream:
        plans = encode_rows(stream, samples, lookup, matrix)

    for field, block in blocks.items():
        segment = matrix[:, block['start']:block['stop']]
        block['active_rows_by_code'] = dict(zip(block['codes'], segment.sum(axis=0).tolist()))
        block['all_zero_rows'] = int((~segment.any(axis=1)).sum())
        source = semantics['field_coverage'][field]
        expected_counts = {code: source['counts'].get(code, 0) for code in block['codes']}
        if block['active_rows_by_code'] != expected_counts or block['all_zero_rows'] != source['unknown']:
            raise ValueError(f'{field}: encoded frequencies disagree with the semantic export')

    if any(sha256(dataset / name) != fingerprint for name, fingerprint in fingerprints.items()):
        raise RuntimeError('Source data changed during encoding')
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase04-', dir=output) as temp:
        staging = Path(temp)
        matrix_path = staging / MATRIX_NAME
        np.save(matrix_path, matrix, allow_pickle=False)
        index = {'taxonomy_version': taxonomy['version'], 'matrix': MATRIX_NAME, 'shape': list(shape),
                 'dtype': matrix.dtype.name, 'matrix_sha256': sha256(matrix_path), 'source_sha256': fingerprints,
                 'blocks': blocks, 'plans': plans}
        (staging / INDEX_NAME).write_bytes((json.dumps(index, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
        matrix_path.replace(output / MATRIX_NAME)
        (staging / INDEX_NAME).replace(output / INDEX_NAME)
    print(f'Encoded {len(samples)} plans and {shape[0]} spaces into {shape[1]} features')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DATASET / 'features')
    run(DATASET, parser.parse_args().output.resolve())
