"""Run shared Frequency, MLP and GCN training and validation."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import evaluate
from evaluation.selection_metrics import selection_metrics
from models.enhanced_relation import ARCHITECTURES
from models.relation import MODEL_NAMES
from training.data import DATASET, PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_splits, read_json
from training.engine import fit, load_checkpoint, make_model, save_checkpoint


SMOKE_TRAIN = ('02', '62', '66', '107')
SMOKE_VAL = ('01', '57', '59')
SOURCE_FILES = ('models/relation.py', 'evaluation/relation_metrics.py', 'training/data.py',
                'training/engine.py', 'training/run.py', 'data_processing/research_dataset.py',
                'models/enhanced_relation.py', 'evaluation/selection_metrics.py',
                'evaluation/ranking_diagnostics.py', 'training/heldout.py')
SELECTION_SEEDS = (20261207, 20261208, 20261209)
SELECTION_VARIANTS = ('Frequency', 'MLP', 'A', *ARCHITECTURES)
FORMAL_PROTOCOL = {
    'version': 1, 'selection_split': 'val', 'evaluation_split': 'test',
    'checkpoint_objective': 'maximum micro known-positive recall over all validation candidates',
    'epoch_ties': 'earliest epoch', 'budget_per_node': 1.0,
    'budget': 'min(node count, undirected within-plan candidate count)',
    'cutoff_ties': 'uniform fractional weights at the cutoff',
    'precision': 'known positives selected / all known pairs selected',
    'average_precision': 'pooled stepwise AP on all verified pairs, grouped by score ties',
    'unknown_share': 'unknown pairs selected / budget',
    'without_prior_recall': 'positive recall restricted to pairs without a prior edge',
    'strata': ['A', 'B', 'C'],
}


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def source_revision():
    try:
        revision = subprocess.run(['git', '-C', str(PROJECT), 'rev-parse', 'HEAD'],
                                  text=True, capture_output=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
    return {'git_head': revision, 'source_sha256': {path: sha256(PROJECT / path) for path in SOURCE_FILES}}


def run(mode, output, config, device, variants=None, initialization_seed=None):
    if output.exists():
        raise FileExistsError(f'Choose a new output directory: {output}')
    if device.type == 'cuda':
        os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    dataset = ResearchDataset()
    schema = feature_schema()
    smoke = mode in ('smoke', 'selection-smoke')
    selection = mode in ('selection', 'selection-smoke')
    chosen = (variants or ('U', 'D')) if selection else MODEL_NAMES
    initialization_seed = dataset.seed if initialization_seed is None else initialization_seed
    limits = (SMOKE_TRAIN, SMOKE_VAL) if smoke else (None, None)
    train, val = prepare_splits(dataset, device, *limits, enhanced=selection)
    formal = mode == 'fit'
    ranking = None
    if formal:
        if config['budget_per_node'] != FORMAL_PROTOCOL['budget_per_node']:
            raise ValueError('Formal fit uses one candidate per node, capped by the candidate count')
        if (len(train), len(val), len(dataset.plans('test')),
                sum(batch.labels.numel() for batch in train)) != (88, 10, 12, 16421):
            raise ValueError('Formal training requires the complete frozen partitions and supervision')
        ranking = ValidationRanking(val)
        status = subprocess.run(['git', '-C', str(PROJECT), '-c', 'core.quotepath=false',
                                 'status', '--porcelain=v1'], capture_output=True, check=True).stdout.decode('utf-8')
        assets = read_json(DATASET / 'splits.json')['assets_sha256']
    records = {
        'mode': mode, 'seed': dataset.seed, 'initialization_seed': initialization_seed,
        'split_sha256': dataset.split_sha256, 'config': config, 'variants': list(chosen),
        'implementation': source_revision(),
        'environment': {'python': platform.python_version(), 'torch': str(torch.__version__),
                        'numpy': np.__version__, 'device': str(device),
                        'hardware': torch.cuda.get_device_name(device) if device.type == 'cuda' else 'CPU'},
        'partitions': {split: {'sample_ids': [b.plan.sample_id for b in batches],
                               'source_groups': sorted({dataset.source_group(b.plan.sample_id) for b in batches}),
                               'supervised_pairs': sum(b.labels.numel() for b in batches)}
                       for split, batches in (('train', train), ('val', val))},
        'models': {},
    }
    if formal:
        records.update(protocol=FORMAL_PROTOCOL, worktree_status=status.splitlines(), assets_sha256=assets)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.gcn-run-', dir=output.parent) as staging:
        artifacts = Path(staging) / 'artifacts'
        artifacts.mkdir()
        for variant in chosen:
            name = 'GCN' if variant == 'A' or variant in ARCHITECTURES else variant
            model_config = config | {'initialization_seed': initialization_seed}
            if formal:
                model_config['checkpoint_selection'] = 'validation_budget_recall' if name != 'Frequency' else 'none'
            if variant in ARCHITECTURES:
                model_config['architecture'] = variant
            torch.manual_seed(initialization_seed)
            model = make_model(name, schema, model_config, device)
            print(f'Starting {variant}, initialization {initialization_seed}', flush=True)
            neural = isinstance(model, torch.nn.Module)
            initial = [p.detach().clone() for p in model.parameters()] if neural else []
            epoch, history = fit(model, train, val, model_config, initialization_seed,
                                 validation_ranking=ranking)
            changed = (any(not torch.equal(old, new) for old, new in zip(initial, model.parameters(), strict=True))
                       if neural else None)
            if neural and smoke and not changed:
                raise ValueError(f'{name}: smoke training did not update the weights')
            learned = sum(p.numel() for p in model.parameters()) if neural else 0
            if not neural and model.state_dict()['labeled'] != records['partitions']['train']['supervised_pairs']:
                raise ValueError('Frequency training counts do not match the frozen training subset')

            checkpoint = artifacts / f'{variant}.pt'
            save_checkpoint(checkpoint, model, name, schema, model_config, dataset.seed, dataset.split_sha256, epoch)
            validation, logits = evaluate(model, val, config['budget_per_node'], schema)
            restored = load_checkpoint(checkpoint, dataset, schema, device)
            evaluate(restored, val, config['budget_per_node'], schema, reference=logits)
            records['models'][variant] = {
                'model': name, 'config': model_config,
                'parameters': learned, 'best_epoch': epoch, 'weights_updated': changed, 'history': history,
                'checkpoint': checkpoint.name, 'checkpoint_sha256': sha256(checkpoint),
                'checkpoint_reversed_pair_scores_match': True, 'validation': validation,
            }
            if selection or formal:
                records['models'][variant]['selection'] = selection_metrics(
                    val, logits, schema, dataset.source_group, RULE_FAMILY)
            if formal and neural:
                recalled = ranking.quick(logits)['recall']
                if recalled != history[epoch - 1]['validation_budget']['recall']:
                    raise ValueError(f'{name}: restored validation recall differs from the selected epoch')
            metrics = validation['overall']
            print(f'{variant}: parameters={learned}, validation_pairs={metrics["labeled"]}, '
                  f'candidates={metrics["candidates"]}, BCE={metrics["binary_bce"]:.6f}, checkpoint verified', flush=True)
        run_path = artifacts / 'run.json'
        run_path.write_bytes((json.dumps(records, indent=2, allow_nan=False) + '\n').encode('utf-8'))
        if formal:
            freeze = {'run_sha256': sha256(run_path), 'checkpoints': {
                name: row['checkpoint_sha256'] for name, row in records['models'].items()}}
            (artifacts / 'freeze.json').write_text(json.dumps(freeze, indent=2) + '\n', encoding='utf-8')
        if output.exists():
            raise FileExistsError(f'Run destination appeared during training: {output}')
        artifacts.rename(output)
    return records


def positive_number(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError('Expected a finite positive number')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('smoke', 'fit', 'selection-smoke', 'selection'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--epochs', type=int)
    parser.add_argument('--hidden', type=int, default=64)
    parser.add_argument('--learning-rate', type=positive_number, default=0.001)
    parser.add_argument('--frequency-strength', type=positive_number, default=4.0)
    parser.add_argument('--budget-per-node', type=positive_number, default=1.0)
    parser.add_argument('--device', default='cpu', help='cpu or a CUDA device such as cuda:0')
    parser.add_argument('--variants', nargs='+', choices=SELECTION_VARIANTS)
    parser.add_argument('--initialization-seed', type=int, choices=SELECTION_SEEDS)
    args = parser.parse_args()
    epochs = args.epochs if args.epochs is not None else (2 if args.mode.endswith('smoke') else 30)
    if args.hidden <= 0 or epochs <= 0:
        parser.error('Hidden width and epochs must be positive')
    device = torch.device(args.device)
    if device.type not in ('cpu', 'cuda'):
        parser.error('Use cpu or cuda')
    if (args.variants or args.initialization_seed is not None) and not args.mode.startswith('selection'):
        parser.error('Variants and paired initialization seeds require a selection mode')
    if args.variants and len(args.variants) != len(set(args.variants)):
        parser.error('Selection variants must be distinct')
    config = {'hidden': args.hidden, 'epochs': epochs, 'learning_rate': args.learning_rate,
              'frequency_strength': args.frequency_strength, 'budget_per_node': args.budget_per_node}
    run(args.mode, args.output.resolve(), config, device, args.variants, args.initialization_seed)


if __name__ == '__main__':
    main()
