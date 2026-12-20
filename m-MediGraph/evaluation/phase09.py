"""Freeze the formal inputs and archive a single independent three-seed scoring run."""

import argparse
import os
from pathlib import Path
import platform
import shutil
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.candidate_selection import CandidatePlan
from evaluation.relation_metrics import score_candidate_chunks
from models.relation import MODEL_NAMES
from training.data import DATASET, PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_plan, read_json
from training.engine import load_checkpoint
from training.fusion_selection import write_json
from training.heldout import read_frozen_run
from training.run import SELECTION_SEEDS, sha256, source_revision


PROTOCOL = 'experiments/09最终独立评价协议.md'
SPLIT_SHA256 = '960e619a73f45e19de3a7ef544e2e596cd6683a15bb893a2de2d179e06dade72'
CONFIG = {'hidden': 64, 'epochs': 30, 'learning_rate': 0.001, 'frequency_strength': 4.0, 'budget_per_node': 1.0}
SOURCES = ('evaluation/phase09.py', 'evaluation/phase09_metrics.py', 'evaluation/candidate_selection.py',
           'evaluation/multidimensional.py', 'evaluation/foldout_data.py', 'evaluation/foldout_metrics.py',
           'evaluation/phase07e.py', 'models/decoder_variants.py', PROTOCOL)


def implementation():
    return source_revision()['source_sha256'] | {name: sha256(PROJECT / name) for name in SOURCES}


def environment(device):
    return {'python': platform.python_version(), 'torch': str(torch.__version__), 'numpy': np.__version__,
            'device': str(device), 'hardware': torch.cuda.get_device_name(device) if device.type == 'cuda' else 'CPU'}


def verified_partitions(dataset):
    if dataset.split_sha256 != SPLIT_SHA256:
        raise ValueError('Unexpected 06 partition fingerprint')
    partitions = {}
    for split in ('train', 'val', 'test'):
        rows = dataset.plans(split)
        partitions[split] = {'sample_ids': [p.sample_id for p in rows],
                             'source_groups': sorted({dataset.source_group(p.sample_id) for p in rows}),
                             'supervised_pairs': sum(len(p.positive_pairs) + len(p.negative_pairs) for p in rows)}
    counts = [(len(p['sample_ids']), len(p['source_groups'])) for p in partitions.values()]
    if counts != [(88, 83), (10, 10), (12, 12)] or partitions['train']['supervised_pairs'] != 16421:
        raise ValueError('Frozen partition coverage changed')
    return partitions


def validate_run(run, seed, partitions, assets, sources, expected_environment):
    if (run['split_sha256'] != SPLIT_SHA256 or run['seed'] != SELECTION_SEEDS[0]
            or run['initialization_seed'] != seed or run['config'] != CONFIG
            or run['assets_sha256'] != assets or run['partitions'] != {k: partitions[k] for k in ('train', 'val')}
            or run['implementation']['source_sha256'] != {name: sources[name] for name in source_revision()['source_sha256']}
            or run['environment'] != expected_environment or set(run['models']) != set(MODEL_NAMES)):
        raise ValueError(f'{seed}: incompatible formal training provenance')
    for name, row in run['models'].items():
        trained = name != 'Frequency'
        expected = CONFIG | {'initialization_seed': seed,
                             'checkpoint_selection': 'validation_budget_recall' if trained else 'none'}
        history = row['history']
        expected_epochs = list(range(1, 31)) if trained else [None]
        epoch = max(history, key=lambda item: item['validation_budget']['recall'])['epoch'] if trained else None
        if (row['model'] != name or row['config'] != expected or row['best_epoch'] != epoch
                or not row['checkpoint_reversed_pair_scores_match']
                or [item['epoch'] for item in history] != expected_epochs
                or any(item['train_pairs'] != 16421 or item['optimizer_steps'] != (88 if trained else 0)
                       for item in history)):
            raise ValueError(f'{seed}/{name}: incompatible optimization or checkpoint selection')


def freeze(runs, output, device):
    if output.exists():
        raise FileExistsError(output)
    dataset = ResearchDataset()
    schema = feature_schema()
    partitions = verified_partitions(dataset)
    assets = read_json(DATASET / 'splits.json')['assets_sha256']
    sources, env = implementation(), environment(device)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase09-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'frozen'
        staged.mkdir()
        references = {}
        frequency = None
        for seed, run_path in zip(SELECTION_SEEDS, runs, strict=True):
            run, freeze_record = read_frozen_run(run_path)
            validate_run(run, seed, partitions, assets, sources, env)
            destination = staged / str(seed)
            destination.mkdir()
            references[seed] = {'origin': run_path.name, 'freeze': freeze_record, 'models': {}}
            for name, row in run['models'].items():
                checkpoint = run_path / row['checkpoint']
                model = load_checkpoint(checkpoint, dataset, schema, torch.device('cpu'))
                saved = torch.load(checkpoint, map_location='cpu', weights_only=True)
                if any(saved[key] != row[key] for key in ('model', 'config', 'best_epoch')):
                    raise ValueError(f'{checkpoint}: checkpoint metadata differs from the training record')
                if name == 'Frequency':
                    if frequency is not None and model.state_dict() != frequency:
                        raise ValueError('Frequency should be identical across initialization seeds')
                    frequency = model.state_dict()
                shutil.copyfile(checkpoint, destination / checkpoint.name)
                references[seed]['models'][name] = {k: row[k] for k in ('checkpoint', 'checkpoint_sha256', 'best_epoch')}
            for name in ('run.json', 'freeze.json'):
                shutil.copyfile(run_path / name, destination / name)
            read_frozen_run(destination)
        files = {file.relative_to(staged).as_posix(): sha256(file) for file in sorted(staged.glob('*/*'))}
        write_json(staged / 'evaluation-freeze.json', {'protocol': PROTOCOL, 'seeds': SELECTION_SEEDS,
                   'split_sha256': SPLIT_SHA256, 'assets_sha256': assets, 'partitions': partitions,
                   'config': CONFIG, 'environment': env, 'source_sha256': sources, 'references': references,
                   'frozen_files_sha256': files})
        staged.rename(output)


def score(frozen, output, device):
    if output.exists():
        raise FileExistsError(f'Prediction archive already exists: {output}')
    frozen_path = frozen / 'evaluation-freeze.json'
    record = read_json(frozen_path)
    if record['source_sha256'] != implementation() or record['environment'] != environment(device):
        raise ValueError('Evaluation implementation or environment changed after freezing')
    for file, expected in record['frozen_files_sha256'].items():
        if sha256(frozen / file) != expected:
            raise ValueError(f'Frozen file changed: {file}')
    dataset, schema = ResearchDataset(), feature_schema()
    if record['partitions'] != verified_partitions(dataset):
        raise ValueError('Test partition differs from the evaluation freeze')
    batches = [prepare_plan(plan, device) for plan in dataset.plans('test')]
    plans = [CandidatePlan.from_batch(batch, schema, dataset.source_group(batch.plan.sample_id), RULE_FAMILY)
             for batch in batches]
    arrays = {'pairs': np.concatenate([p.pairs for p in plans]), 'labels': np.concatenate([p.labels for p in plans])}
    for seed in SELECTION_SEEDS:
        for name, row in record['references'][str(seed)]['models'].items():
            key = f'{seed}_{name}'
            if name == 'Frequency' and seed != SELECTION_SEEDS[0]:
                arrays[key] = arrays[f'{SELECTION_SEEDS[0]}_Frequency']
                continue
            model = load_checkpoint(frozen / str(seed) / row['checkpoint'], dataset, schema, device)
            if isinstance(model, torch.nn.Module):
                model.eval()
            vectors = []
            for batch, plan in zip(batches, plans, strict=True):
                pairs, logits = score_candidate_chunks(model, batch)
                values = logits.numpy()
                if not np.array_equal(pairs.numpy(), plan.pairs) or not np.isfinite(values).all():
                    raise ValueError(f'{key}/{plan.sample_id}: invalid candidate scores')
                vectors.append(values)
            arrays[key] = np.concatenate(vectors)
            print(f'Scored frozen {key}', flush=True)
    layout = [{'id': plan.sample_id, 'source': plan.source, 'class': plan.sample_class,
               'space_ids': list(batch.plan.space_ids), 'candidates': len(plan.pairs)}
              for plan, batch in zip(plans, batches, strict=True)]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase09-score-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'result'
        staged.mkdir()
        archive = staged / 'predictions.npz'
        np.savez_compressed(archive, **arrays)
        write_json(staged / 'prediction-manifest.json', {'format': '09-independent', 'layout': layout,
                   'candidate_order': 'Within each plan use the archived pairs of zero-based space indexes',
                   'label_codes': {'-1': 'unknown', '0': 'known negative', '1': 'known positive'},
                   'evaluation_freeze_sha256': sha256(frozen_path), 'predictions_sha256': sha256(archive)})
        staged.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    freezing = modes.add_parser('freeze')
    freezing.add_argument('runs', nargs=3, type=Path)
    scoring = modes.add_parser('score')
    scoring.add_argument('frozen', type=Path)
    for command in (freezing, scoring):
        command.add_argument('--output', required=True, type=Path)
        command.add_argument('--device', default='cuda:0')
    args = parser.parse_args()
    device = torch.device(args.device)
    if device.type == 'cuda':
        os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if args.mode == 'freeze':
        freeze(args.runs, args.output, device)
    else:
        score(args.frozen, args.output, device)


if __name__ == '__main__':
    main()
