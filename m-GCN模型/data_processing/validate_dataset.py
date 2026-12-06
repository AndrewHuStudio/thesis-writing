"""Validate source integrity, masks, normalized tensors and review provenance."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from calibration import BASE, read, sha, audited_hashes, load_calibrations, output_directory

from build import ROOT, AUDIT, OUT, digest, save, to_arrays
from geometry import domain_from_rings, denormalize_points
from export import apply_training_scope


def assert_tensor_matches(sample, arrays):
    expected = to_arrays(sample)
    assert set(expected) == set(arrays), 'Tensor field set differs from JSON contract'
    for name, value in expected.items():
        assert arrays[name].dtype == value.dtype, 'Tensor dtype mismatch: ' + name
        np.testing.assert_array_equal(arrays[name], value, err_msg='Tensor/JSON mismatch: '+name)


def check_metric(sample, boundary, tensor, row, source, entry):
    scale = row['meters_per_pixel']
    known = scale is not None
    assert boundary['metric_scale_known'] is sample['inputs']['metric_scale_known'] is known
    assert entry['metric_scale_known'] is known
    assert bool(tensor['metric_scale_known']) == known
    assert tensor['metric_scale_known'].shape == tensor['meters_per_pixel'].shape == ()
    assert boundary['metric_scale_m_per_px'] == sample['coordinate_frame']['meters_per_pixel'] == scale
    assert tensor['meters_per_pixel'].item() == (scale if known else 0.0)
    mask = tensor['area_m2_mask']
    assert mask.dtype == bool
    np.testing.assert_array_equal(mask, known & tensor['geometry_mask'])
    assert entry['area_m2_available'] == int(mask.sum())
    labels = sample['targets']['area_m2']
    assert len(labels) == len(source['spaces']) == len(mask)
    for i, space in enumerate(source['spaces']):
        if mask[i]:
            area_px = Polygon(space['polygon_px']).area
            np.testing.assert_allclose(labels[i], area_px * scale**2, rtol=1e-12, atol=0)
            assert tensor['y_area_m2'][i] == labels[i] > 0
        else:
            assert labels[i] is None and tensor['y_area_m2'][i] == 0


def check_baseline(sample, baseline, tensor, entry):
    # Equality of all legacy fields also guards the input feature matrix against target leakage.
    for group in ('masks', 'targets', 'inputs', 'coordinate_frame', 'provenance'):
        for key, old in baseline[group].items():
            if (group, key) not in {('inputs', 'metric_scale_known'), ('coordinate_frame', 'meters_per_pixel')}:
                assert sample[group][key] == old, f'Changed v1 {group}.{key}'
    for key in ('node_ids', 'metadata', 'plan_id', 'task_contract'):
        assert sample[key] == baseline[key], f'Changed v1 {key}'
    with np.load(BASE / entry['tensor'], allow_pickle=False) as old:
        for key in old.files:
            np.testing.assert_array_equal(tensor[key], old[key], err_msg='Changed v1 tensor: ' + key)


def validate(out=OUT, *, write_report=True):
    if not __debug__:
        raise RuntimeError('Run validation without Python optimization (-O)')
    out = output_directory(out)
    report = out / 'validation_report.json'
    if write_report:
        report.unlink(missing_ok=True)
    manifest = read(out / 'manifest.json')
    vocab = read(out / 'vocabulary.json')
    controls = read(out / 'boundary_controls.json')
    expected = audited_hashes()
    assert all(sha(p) == h for p, h in expected.items()), 'Audited source hash mismatch'
    assert vocab == read(BASE / 'vocabulary.json')
    records = load_calibrations(out / 'calibration.json')
    assert manifest['calibration_sha256'] == sha(out / 'calibration.json')
    assert [e['plan_id'] for e in manifest['plans']] == list(e['plan_id'] for e in read(BASE / 'manifest.json')['plans'])
    for key, folder, suffix in [('sample','samples','.json'), ('tensor','tensors','.npz'),
                                ('boundary_record','边界记录','.json')]:
        assert {e[key] for e in manifest['plans']} == {
            p.relative_to(out).as_posix() for p in (out/folder).glob('*'+suffix)}
    counts = Counter()
    errors, roundtrip = [], 0.0
    for entry in manifest['plans']:
        plan = entry['plan_id']
        try:
            sample=read(out / entry['sample'])
            br=read(out / entry['boundary_record'])
            original=read(ROOT / sample['provenance']['source_annotation'])
            source=apply_training_scope(original,br)
            with np.load(out / entry['tensor'], allow_pickle=False) as npz:
                tensor = dict(npz)
            row = records[plan]
            assert br['plan'] == sample['plan_id'] == plan
            assert br['source_annotation'] == sample['provenance']['source_annotation'] == row['annotation']
            assert sample['provenance']['source_annotation_sha256'] == row['annotation_sha256']
            assert br['source_image'] == row['base_image']
            assert br['source_image_sha256'] == sample['provenance']['source_image_sha256'] == row['base_sha256']
            assert br['outer_shells_and_holes_px'] == read(BASE / entry['boundary_record'])['outer_shells_and_holes_px']
            check_metric(sample, br, tensor, row, source, entry)
            check_baseline(sample, read(BASE / entry['sample']), tensor, entry)
            for evidence in [br['review_evidence'], *br['single_room_review_evidence'].values()]:
                assert (out / evidence['preview']).is_file()
            counts['metric_plans'] += int(entry['metric_scale_known'])
            counts['metric_nodes'] += entry['area_m2_available']
            counts['metric_single_rooms'] += int((tensor['area_m2_mask'] & tensor['single_room_mask']).sum())
            counts['metric_known_single_rooms'] += int((tensor['area_m2_mask'] & tensor['known_single_room_mask']).sum())

            assert_tensor_matches(sample, tensor)
            n=len(sample['node_ids'])
            assert sample['node_ids']==[s['id'] for s in source['spaces']]
            assert tensor['node_ids'].tolist()==sample['node_ids']
            assert tensor['x'].shape==(n,len(vocab['node_feature_order']))
            assert tensor['y_bbox'].shape==(n,4)
            assert all(np.isfinite(v).all() for v in tensor.values() if np.issubdtype(v.dtype,np.number))
            assert 'edge_index' not in sample['inputs'] and 'edge_index' not in tensor
            assert sample['inputs']['provided_constraint_edges']==[]
            assert all(not p['holes'] for p in sample['inputs']['boundary'])
            assert not sample['masks']['full_domain_partition']
            assert not tensor['full_domain_partition_mask']
            assert set(sample['inputs'])=={'node_features','boundary','provided_constraint_edges','metric_scale_known'}
            assert br['boundary_reviewed'] and br['review_evidence']['method']=='assistant_visual_source_overlay_review'
            assert controls[plan[:2]]['reviewed_shape_sha256']==digest(br['outer_shells_and_holes_px'])
            assert br['geometry_sha256']==sample['provenance']['boundary_geometry_sha256']
            evidence=sample['provenance'].get('review_evidence_snapshot')
            if evidence:
                snapshot=out/evidence['file']
                assert hashlib.sha256(snapshot.read_bytes()).hexdigest()==evidence['sha256']
            feedback=sample['provenance'].get('user_feedback')
            if feedback:
                assert hashlib.sha256((out/feedback['file']).read_bytes()).hexdigest()==feedback['sha256']
            assert bool(tensor['boundary_condition_mask'])==entry['boundary_condition_eligible']
            domain=domain_from_rings(br['outer_shells_and_holes_px'])
            assert domain.is_valid and domain.area>0
            assert br['uncovered_indoor_area_fraction']<1e-8
            for s in br['explicit_exclusions_px']:
                assert domain.intersection(Polygon(s['polygon_px'])).area<1e-6
            frame=sample['coordinate_frame']
            for i,s in enumerate(source['spaces']):
                assert sample['metadata'][i]['name']==s['name']
                assert sample['metadata'][i]['type']==s['type']
                assert tensor['y_type'][i]==vocab['types'].index(s['type'])
                if s['type']=='unknown':assert not tensor['function_mask'][i]
                if s['id'] in br['uncertain_space_ids']:assert not tensor['geometry_mask'][i]
                if s['type'] in ['landscape','courtyard'] or s['level']=='landscape':assert not tensor['layout_mask'][i]
                restored=np.asarray(denormalize_points(sample['targets']['polygons'][i],frame))
                roundtrip=max(roundtrip,float(np.max(np.abs(restored-np.asarray(s['polygon_px'])))))
                bounds=Polygon(s['polygon_px']).bounds
                center=denormalize_points([sample['targets']['boxes'][i][:2]],frame)[0]
                np.testing.assert_allclose(center,[(bounds[0]+bounds[2])/2,(bounds[1]+bounds[3])/2],atol=1e-9,rtol=0)
                a,b=tensor['y_polygon_offsets'][i:i+2]
                np.testing.assert_allclose(tensor['y_polygon_vertices'][a:b],sample['targets']['polygons'][i],atol=0,rtol=0)
            r=sample['targets']['relations']
            assert len(r)==len([x for x in source['relations'] if x['type']!='entrance'])
            assert tensor['relation_label_index'].shape==(2,len(r))
            assert (tensor['relation_label_index']>=0).all() and (tensor['relation_label_index']<n).all()
            positive_access={frozenset([x['source_index'],x['target_index']]) for x in r if x['type']=='access'}
            for negative in sample['targets']['negative_relations']:
                assert frozenset([negative['source_index'],negative['target_index']]) not in positive_access
            assert all(not op['position_loss_mask'] for x in r for op in x['openings'])
            assert not tensor['entrance_position_loss_mask'].any()
            counts['plans']+=1;counts['nodes']+=n
            counts['boundary_condition_plans']+=entry['boundary_condition_eligible']
            counts['geometry_available']+=int(tensor['geometry_mask'].sum())
            counts['layout_nodes']+=int(tensor['layout_mask'].sum())
            counts['function_known']+=int(tensor['function_mask'].sum())
            counts['known_single_rooms']+=int(tensor['known_single_room_mask'].sum())
            counts['relation_targets']+=len(r)
            counts['relation_targets_masked']+=int((~tensor['relation_loss_mask']).sum())
            counts['entrance_targets']+=len(sample['targets']['entrances'])
            counts['confirmed_negative_access']+=len(sample['targets']['negative_relations'])
            counts['auxiliary_regions']+=len(sample['targets']['regions'])
            assert all(set(region['member_space_ids'])<=set(sample['node_ids']) for region in sample['targets']['regions'])
            if entry['boundary_condition_eligible']:
                counts['boundary_condition_layout_nodes']+=int(tensor['layout_mask'].sum())
        except Exception as error:
            errors.append({'plan':plan,'error':repr(error)})
    partial=[e['plan_id'][:2] for e in manifest['plans'] if not e['boundary_condition_eligible']]
    if counts['nodes'] != sum(e['nodes'] for e in manifest['plans']) or counts['plans'] != 53:
        errors.append({'dataset': 'Unexpected node/plan count'})
    if roundtrip >= 1e-8:
        errors.append({'dataset': 'Coordinate roundtrip exceeds 1e-8 px'})
    result={'valid':not errors,'review_status_counts':dict(Counter(r['status'] for r in records.values())),
            'original_base_identical_pairs':len(records),'calibration_sha256':manifest['calibration_sha256'],'counts':dict(counts),'errors':errors,'source_files_unchanged':len(expected),
            'coordinate_roundtrip_max_error_px':roundtrip,
            'all_53_split':'train','test_split':None,
            'precision':'reviewed_conceptual_outer_envelopes_not_surveyed_walls',
            'partial_boundary_condition_masked':partial}
    if write_report:
        save(report,result)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    assert not errors, 'Dataset validation failed'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=OUT)
    parser.add_argument('--read-only', action='store_true', help='Print results without replacing the dataset report')
    args = parser.parse_args()
    validate(args.output, write_report=not args.read_only)
