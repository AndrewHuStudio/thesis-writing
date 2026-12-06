"""Refresh the fixed V2 catalog using its approved classes and annotated sources."""

from collections import Counter

from audit_annotation import inspect_graph
from audit_p0 import ROOT, digest, write_json
from semantics_p1 import DATASET, read_json, source_assets

COUNT_FIELDS = ('nodes', 'relation_rows', 'recorded_access', 'valid_openings')
BLOCKERS = {'invalid_endpoint', 'duplicate_node_id', 'unknown_relation_type'}


def main():
    manifest_path = DATASET / 'manifest.json'
    taxonomy_path = DATASET / 'taxonomy.json'
    manifest = read_json(manifest_path)
    taxonomy = read_json(taxonomy_path)
    decisions = read_json(DATASET / 'semantic_decisions.json')
    samples = manifest['samples']
    if len({sample['sample_id'] for sample in samples}) != manifest['sample_count'] or len(samples) != 110:
        raise ValueError('The approved inventory must contain 110 distinct plans')
    if {sample['sample_class'] for sample in samples} - taxonomy['sample_classes'].keys():
        raise ValueError('A sample class is missing from the vocabulary')

    seen = set()
    for sample in samples:
        assets = source_assets(sample)
        if seen.intersection(assets.values()):
            raise ValueError(f'{sample["sample_id"]}: an asset is shared across catalog entries')
        seen.update(assets.values())
        findings = []

        def record(code, locator='', detail=''):
            if code in BLOCKERS:
                findings.append((code, locator, detail))

        counts, _, _, _ = inspect_graph(read_json(assets['annotation']), record)
        if findings:
            raise ValueError(f'{sample["sample_id"]}: {findings}')
        sample['annotation_counts'] = {key: counts[key] for key in COUNT_FIELDS}
        review = decisions['plan_review'].get(sample['sample_id'], {})
        if 'floor' in review:
            sample['floor'] = review['floor']
            sample['floor_evidence'] = {'path': sample['files']['image']['path'],
                                        'text': review['coverage_note']}

    manifest['files_indexed'] = len(seen)
    manifest['class_counts'] = dict(sorted(Counter(row['sample_class'] for row in samples).items()))
    manifest['classification_status_counts'] = dict(sorted(
        Counter(row['classification_status'] for row in samples).items()))
    manifest['taxonomy'] = {'path': taxonomy_path.name, 'version': taxonomy['version'],
                            'sha256': digest(taxonomy_path)}
    if any(digest(ROOT / source['path']) != source['sha256']
           for sample in samples for source in sample['files'].values()):
        raise RuntimeError('Original files changed during the catalog refresh')
    write_json(manifest_path, manifest)
    print(f'{len(samples)} plans and {len(seen)} original files verified')


if __name__ == '__main__':
    main()
