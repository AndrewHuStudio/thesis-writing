"""Rebuild the approved semantic features from V2 annotations and fit only MLP."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import evaluate
from training.data import DATASET, PROJECT, ResearchDataset, feature_schema, prepare_plan, read_json
from training.engine import fit, load_checkpoint, make_model, save_checkpoint
from training.run import FORMAL_PROTOCOL, sha256, source_revision
from encode_nodes_p1 import active_columns, feature_layout
from semantics_p1 import build_context, extract_space, index_names, read_svg_regions, vocabularies_for


POOL = PROJECT.parent / 'p-平面标注与数据处理'
CPU = torch.device('cpu')


def encode_plan(plan, annotation, regions, decisions):
    """Only replay reviewed semantics. Retrospective enrichment never supplies labels or inputs."""
    sid = plan.sample_id
    if annotation.get('schema') != 'outpatient.annotation.v2' or annotation['metadata']['sample_id'] != sid:
        raise ValueError(f'{sid}: wrong annotation version or identity')
    spaces = {s['id']: s for s in annotation['spaces']}
    if len(spaces) != len(annotation['spaces']) or set(spaces) != set(plan.space_ids):
        raise ValueError(f'{sid}: missing, extra or duplicate spaces')
    taxonomy = read_json(DATASET / 'taxonomy.json')
    context, overrides = build_context(sid, spaces, regions, decisions, vocabularies_for(taxonomy))
    names = index_names(decisions['name_review'])
    _, lookup = feature_layout(taxonomy)
    features = np.zeros_like(plan.node_features)
    for n, space_id in enumerate(plan.space_ids):
        row = extract_space(spaces[space_id], context[space_id], overrides.get(space_id, {}), names, decisions)
        features[n, active_columns(row, lookup, f'{sid}/{space_id}')] = 1
    if not np.array_equal(features, plan.node_features):
        raise ValueError(f'{sid}: V2 features differ from the frozen semantic matrix')
    features.setflags(write=False)
    return replace(plan, node_features=features)


def prepare_v2(dataset):
    catalog = read_json(DATASET / 'manifest.json')['samples']
    frozen = {s['sample_id']: s for s in catalog}
    decisions_path = DATASET / 'semantic_decisions.json'
    decisions = read_json(decisions_path)
    index_path = POOL / '样本索引.json'
    rows = read_json(index_path)['samples']
    index = {s['sample_id']: s for s in rows}
    if len(rows) != len(index) or index.keys() != frozen.keys():
        raise ValueError('V2 index must cover the frozen pool exactly once')
    fingerprints = {'index': sha256(index_path), 'semantic_decisions': sha256(decisions_path),
                    'annotations': {}, 'svg': {}}
    batches = {}
    for partition in ('train', 'val'):
        batches[partition] = []
        for plan in dataset.plans(partition):
            sid = plan.sample_id
            row = index[sid]
            if row['partition'] != partition or row['source_group'] != dataset.source_group(sid):
                raise ValueError(f'{sid}: split or group mismatch')
            sources = frozen[sid]['files']
            paths = {key: POOL / row['files'][key] for key in ('annotation', 'svg')}
            if any(path != PROJECT.parent / sources[key]['path'] for key, path in paths.items()):
                raise ValueError(f'{sid}: index and manifest disagree on source paths')
            payload = paths['annotation'].read_bytes()
            fingerprints['annotations'][sid] = hashlib.sha256(payload).hexdigest()
            regions = {}
            if sid in decisions['region_review']:
                fingerprint = sha256(paths['svg'])
                if fingerprint != sources['svg']['sha256']:
                    raise ValueError(f'{sid}: region source changed')
                fingerprints['svg'][sid] = fingerprint
                regions = read_svg_regions(paths['svg'])
            rebuilt = encode_plan(plan, json.loads(payload), regions, decisions)
            batches[partition].append(prepare_plan(rebuilt, CPU))
    return batches, fingerprints


def run(output):
    if output.exists():
        raise FileExistsError(output)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    dataset = ResearchDataset()
    batches, fingerprints = prepare_v2(dataset)
    train, val = batches['train'], batches['val']
    if (len(train), len(val), sum(b.labels.numel() for b in train)) != (88, 10, 16421):
        raise ValueError('Incomplete training split or supervision')
    schema = feature_schema()
    config = {'hidden': 64, 'epochs': 30, 'learning_rate': 0.001, 'initialization_seed': dataset.seed,
              'checkpoint_selection': 'validation_budget_recall', 'budget_per_node': FORMAL_PROTOCOL['budget_per_node']}
    implementation = source_revision()
    for source in ('training/fit_annotation_v2.py', 'data_processing/semantics_p1.py',
                   'data_processing/encode_nodes_p1.py'):
        implementation['source_sha256'][source] = sha256(PROJECT / source)
    torch.manual_seed(dataset.seed)
    model = make_model('MLP', schema, config, CPU)
    initial = [p.detach().clone() for p in model.parameters()]
    ranking = ValidationRanking(val)
    print('V2 inputs match Phase 06. Starting MLP on 88 training and 10 validation plans.', flush=True)
    epoch, history = fit(model, train, val, config, dataset.seed, validation_ranking=ranking)
    if all(torch.equal(x, y) for x, y in zip(initial, model.parameters(), strict=True)):
        raise RuntimeError('MLP weights did not change')
    budget = config['budget_per_node']
    validation, logits = evaluate(model, val, budget, schema)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        folder = Path(staging) / 'artifacts'
        folder.mkdir()
        checkpoint = folder / 'MLP.pt'
        save_checkpoint(checkpoint, model, 'MLP', schema, config, dataset.seed, dataset.split_sha256, epoch)
        restored = load_checkpoint(checkpoint, dataset, schema, CPU)
        _, restored_logits = evaluate(restored, val, budget, schema, reference=logits)
        recall = ranking.quick(restored_logits)['recall']
        if recall != history[epoch - 1]['validation_budget']['recall']:
            raise RuntimeError('Restored MLP differs from the selected epoch')
        records = {
            'mode': 'annotation_v2_mlp', 'seed': dataset.seed, 'config': config,
            'split_sha256': dataset.split_sha256, 'annotation_inputs_sha256': fingerprints,
            'assets_sha256': read_json(DATASET / 'splits.json')['assets_sha256'],
            'implementation': implementation, 'protocol': FORMAL_PROTOCOL, 'held_out_evaluation': None,
            'environment': {'torch': str(torch.__version__), 'python': platform.python_version(),
                            'numpy': np.__version__, 'device': str(CPU)},
            'partitions': {name: {'sample_ids': [b.plan.sample_id for b in split],
                                  'nodes': sum(len(b.plan.space_ids) for b in split),
                                  'supervised_pairs': sum(b.labels.numel() for b in split)}
                           for name, split in batches.items()},
            'models': {'MLP': {'model': 'MLP', 'parameters': sum(p.numel() for p in model.parameters()),
                               'best_epoch': epoch, 'weights_updated': True, 'history': history,
                               'validation': validation, 'checkpoint': checkpoint.name,
                               'checkpoint_sha256': sha256(checkpoint), 'checkpoint_reversed_pair_scores_match': True}},
        }
        run_path = folder / 'run.json'
        run_path.write_bytes((json.dumps(records, indent=2, allow_nan=False) + '\n').encode())
        freeze = {'run_sha256': sha256(run_path), 'checkpoints': {'MLP': sha256(checkpoint)}}
        (folder / 'freeze.json').write_text(json.dumps(freeze, indent=2) + '\n', encoding='utf-8')
        if output.exists():
            raise FileExistsError(output)
        folder.rename(output)
    print(f'MLP verified: epoch {epoch}, validation recall {recall:.6f}, saved to {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output.resolve())
