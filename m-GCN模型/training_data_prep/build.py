"""Export metric supervision using the reviewed v1 boundaries and source annotations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

import numpy as np

from geometry import domain_from_rings
from export import convert_sample, apply_training_scope
from calibration import ROOT, AUDIT, BASE, OUT, read, sha, load_calibrations, output_directory


def save(path, value):
    tmp = path.with_name('.' + uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def link_review_previews(record, out):
    def reference(file):
        path = BASE / file
        if not path.is_file():
            raise FileNotFoundError(path)
        return Path(os.path.relpath(path, out)).as_posix()

    if 'evidence_preview' in record:
        record['evidence_preview'] = reference(record['evidence_preview'])
    for evidence in [record['review_evidence'], *record.get('single_room_review_evidence', {}).values()]:
        evidence['preview'] = reference(evidence['preview'])


def invalidate_export(out):
    for name in ('manifest.json', 'validation_report.json'):
        (out / name).unlink(missing_ok=True)


def reviewed_boundary(entry, calibration, out):
    br = read(BASE / entry['boundary_record'])
    if br['plan'] != calibration['plan_id'] or digest(br['outer_shells_and_holes_px']) != br['geometry_sha256']:
        raise ValueError('Boundary identity mismatch: ' + br['plan'])
    br.update(source_annotation=calibration['annotation'], source_image=calibration['base_image'],
              metric_scale_m_per_px=calibration['meters_per_pixel'],
              metric_scale_known=calibration['status'] == '已标定', calibration_record='calibration.json')
    link_review_previews(br, out)
    return br


def boundaries(out=OUT, ledger=None):
    out = output_directory(out)
    records = load_calibrations(ledger or out / 'calibration.json')
    invalidate_export(out)
    (out / '边界记录').mkdir(parents=True, exist_ok=True)
    if ledger and Path(ledger).resolve() != (out / 'calibration.json').resolve():
        copyfile(ledger, out / 'calibration.json')
    for entry in read(BASE / 'manifest.json')['plans']:
        save(out / entry['boundary_record'], reviewed_boundary(entry, records[entry['plan_id']], out))


def flatten_rings(parts):
    points, offsets, component, hole = [], [0], [], []
    for i, p in enumerate(parts):
        for j, ring in enumerate([p['outer']] + p.get('holes', [])):
            points.extend(ring)
            offsets.append(len(points))
            component.append(i)
            hole.append(j > 0)
    return dict(vertices=np.asarray(points, dtype=np.float64).reshape(-1, 2),
                offsets=np.asarray(offsets, dtype=np.int64),
                component=np.asarray(component, dtype=np.int64),
                hole=np.asarray(hole, dtype=bool))


def to_arrays(sample):
    y = sample['targets']
    masks = sample['masks']
    rels = y['relations']
    relation_types = ['access', 'service', 'shared_wall']
    points, offsets = [], [0]
    for p in y['polygons']:
        points.extend(p)
        offsets.append(len(points))
    arrays = {'x': np.asarray(sample['inputs']['node_features'], dtype=np.float32),
              'node_ids': np.asarray(sample['node_ids']), 'y_bbox': np.asarray(y['boxes'], dtype=np.float64),
              'y_area': np.asarray(y['area_normalized'], dtype=np.float64),
              'y_type': np.asarray(y['function_indices'], dtype=np.int64),
              'y_polygon_vertices': np.asarray(points, dtype=np.float64),
              'y_polygon_offsets': np.asarray(offsets, dtype=np.int64),
              'relation_label_index': np.asarray([[r['source_index'], r['target_index']] for r in rels], dtype=np.int64).reshape(-1, 2).T,
              'relation_label_type': np.asarray([relation_types.index(r['type']) for r in rels], dtype=np.int64),
              'relation_loss_mask': np.asarray([r['loss_mask'] for r in rels], dtype=bool),
              'negative_access_index': np.asarray([[r['source_index'], r['target_index']] for r in y['negative_relations']], dtype=np.int64).reshape(-1, 2).T,
              'entrance_target_index': np.asarray([r['target_index'] for r in y['entrances']], dtype=np.int64),
              'y_entrance_position': np.asarray([r['position'] for r in y['entrances']], dtype=np.float64).reshape(-1, 2),
              'entrance_position_loss_mask': np.asarray([r['position_loss_mask'] for r in y['entrances']], dtype=bool),
              'coordinate_origin_px': np.asarray(sample['coordinate_frame']['origin_px']),
              'coordinate_long_side_px': np.asarray(sample['coordinate_frame']['long_side_px']),
              'boundary_condition_mask': np.asarray(masks['boundary_condition']),
              'full_domain_partition_mask': np.asarray(masks.get('full_domain_partition', False))}
    # Old v1 JSON remains readable through this public converter.
    if 'area_m2' in y:
        scale = sample['coordinate_frame']['meters_per_pixel']
        arrays['meters_per_pixel'] = np.asarray(scale if scale is not None else 0., dtype=np.float64)
        arrays['metric_scale_known'] = np.asarray(sample['inputs']['metric_scale_known'], dtype=bool)
        arrays['y_area_m2'] = np.asarray([0. if a is None else a for a in y['area_m2']], dtype=np.float64)
    for k, v in masks.items():
        if isinstance(v, list):
            arrays[k + '_mask'] = np.asarray(v, dtype=bool)
    for prefix, parts in [('boundary', sample['inputs']['boundary']), ('target_domain', y['domain'])]:
        arrays.update({prefix + '_' + k: v for k, v in flatten_rings(parts).items()})
    return arrays


def export_one(entry, calibration, vocab, out):
    br = reviewed_boundary(entry, calibration, out)
    baseline = read(BASE / entry['sample'])
    provenance = baseline['provenance'].copy()
    if provenance['source_annotation_sha256'] != calibration['annotation_sha256']:
        raise ValueError('Annotation mismatch: ' + br['plan'])
    audit_file = AUDIT / '逐图审计' / (br['plan'] + '.json')
    if sha(audit_file) != provenance['audit_record_sha256']:
        raise ValueError('Audit mismatch: ' + br['plan'])
    audit = read(audit_file)
    data = apply_training_scope(read(ROOT / br['source_annotation']), br)
    domain = domain_from_rings(br['outer_shells_and_holes_px'])
    length = baseline['coordinate_frame']['long_side_px']
    record = dict(br, domain=domain, boundary_reviewed=br['boundary_condition_eligible'],
                  confirmed_negative_relations=audit['explicit_negative_evidence'],
                  masked_relation_ids=[f['relation'] for f in audit['opening_endpoint_flags']
                                       if max(f['distance_to_polygons_px']) / length > .01])
    sample = convert_sample(data, record, vocab['types'], vocab['levels'])
    sample['plan_id'] = br['plan']
    sample['provenance'] = dict(provenance, calibration_record='calibration.json')
    for key in ('regions', 'unallocated_inner_regions'):
        sample['targets'][key] = baseline['targets'][key]
    sample['masks']['full_domain_partition'] = baseline['masks']['full_domain_partition']
    for field in ('user_feedback', 'review_evidence_snapshot'):
        evidence = provenance.get(field)
        if evidence:
            src = BASE / evidence['file']
            if sha(src) != evidence['sha256']:
                raise ValueError('Evidence hash mismatch: ' + str(src))
            dst = out / evidence['file']
            dst.parent.mkdir(parents=True, exist_ok=True)
            copyfile(src, dst)
    save(out / entry['boundary_record'], br)
    save(out / entry['sample'], sample)
    tensor = out / entry['tensor']
    tmp = tensor.with_name('.' + uuid4().hex + '.npz')
    try:
        np.savez_compressed(tmp, **to_arrays(sample))
        tmp.replace(tensor)
    finally:
        tmp.unlink(missing_ok=True)
    return dict(entry, metric_scale_known=br['metric_scale_known'], area_m2_available=sum(sample['masks']['area_m2']))


def export_all(out=OUT, ledger=None):
    out = output_directory(out)
    ledger = Path(ledger or out / 'calibration.json')
    records = load_calibrations(ledger)
    for folder in ('边界记录', 'samples', 'tensors'):
        (out / folder).mkdir(parents=True, exist_ok=True)
    invalidate_export(out)
    if ledger.resolve() != (out / 'calibration.json').resolve():
        copyfile(ledger, out / 'calibration.json')
    manifest = read(BASE / 'manifest.json')
    vocab = read(BASE / 'vocabulary.json')
    copyfile(BASE / 'vocabulary.json', out / 'vocabulary.json')
    controls = read(BASE / 'boundary_controls.json')
    for control in controls.values():
        link_review_previews(control, out)
    save(out / 'boundary_controls.json', controls)
    # A manifest is published only after every plan has exported successfully.
    entries = [export_one(e, records[e['plan_id']], vocab, out) for e in manifest['plans']]
    save(out / 'manifest.json', dict(manifest, plans=entries, calibration='calibration.json',
                                     calibration_sha256=sha(out / 'calibration.json')))
    print(f'Exported {len(entries)} plans, {sum(e["metric_scale_known"] for e in entries)} calibrated.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=['boundaries', 'export'], default='export')
    parser.add_argument('--output', type=Path, default=OUT)
    parser.add_argument('--calibrations', type=Path)
    args = parser.parse_args()
    (boundaries if args.stage == 'boundaries' else export_all)(args.output, args.calibrations)
