"""Train and verify the two preregistered Frequency-offset candidates."""

import argparse
from pathlib import Path
import os
import platform
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.candidate_selection import CandidatePlan
from evaluation.phase07e import verified_scores
from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import evaluate
from evaluation.residual_comparison import measure, summarize
from training.data import DATASET, PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_splits, read_json
from training.engine import fit, load_checkpoint, make_model, save_checkpoint
from training.fusion_selection import unpack_scores, write_json
from training.residual_prior import ResidualNetwork, cross_fit_frequency, fit_frequency, with_offsets
from training.run import SELECTION_SEEDS, sha256, source_revision


PROTOCOL = 'experiments/07-G统计先验残差学习预登记.md'
CONFIG = {'hidden': 64, 'epochs': 30, 'learning_rate': 0.001, 'frequency_strength': 4.0,
          'offset_scale': 1.0, 'budget_per_node': 1.0}
BRANCHES = ('MLP', 'GCN')


def train_branch(name, seed, train, val, ranking, schema, dataset, device, output):
    config = CONFIG | {'initialization_seed': seed, 'training_frequency': 'leave_one_source_out'}
    torch.manual_seed(seed)
    baseline = make_model(name, schema, config, device)
    torch.manual_seed(seed)
    model = ResidualNetwork(schema['features'], config['hidden'], use_graph=name == 'GCN').to(device)
    if any(not torch.equal(weight, baseline.state_dict()[key]) for key, weight in model.state_dict().items()):
        raise ValueError('The additive model initialization differs from the corresponding pure network')
    print(f'Training {seed}/Frequency+{name}', flush=True)

    def monitor(_model, epoch, bce):
        if epoch in (10, 20, 30):
            print(f'  epoch {epoch}: val BCE={bce:.5f}', flush=True)

    epoch, history = fit(model, train, val, config, seed, monitor=monitor, validation_ranking=ranking)
    if any((item['train_pairs'], item['optimizer_steps']) != (16421, 88) for item in history):
        raise ValueError('Expected one update per graph and every frozen effective pair in each epoch')
    predictions = ranking.predictions(model)
    path = output / f'{seed}-{name}-residual.pt'
    save_checkpoint(path, model, name, schema, config, dataset.seed, dataset.split_sha256, epoch)
    neural = load_checkpoint(path, dataset, schema, device)
    restored = ResidualNetwork(schema['features'], config['hidden'], use_graph=name == 'GCN').to(device)
    restored.load_state_dict(neural.state_dict())
    evaluate(restored, val, 1.0, schema, reference=predictions)
    parameters = sum(weight.numel() for weight in model.parameters())
    if parameters != 17281 or ranking.quick(predictions)['recall'] != history[epoch - 1]['validation_budget']['recall']:
        raise ValueError('Parameter count or restored selection objective is inconsistent')
    meta = {'epoch': epoch, 'config': config, 'parameters': parameters, 'checkpoint': path.name,
            'sha256': sha256(path), 'history': history, 'frequency_checkpoint': 'frequency.pt',
            'restored_reversed_logits_match': True}
    print(f'Selected {seed}/Frequency+{name}, epoch {epoch}', flush=True)
    return {sample: logit.numpy() for sample, logit in predictions.items()}, meta


def run(root, output):
    if output.exists():
        raise FileExistsError(f'Choose a new output directory: {output}')
    if not torch.cuda.is_available():
        raise RuntimeError('Use the existing CUDA environment for the paired comparison')
    os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    device = torch.device('cuda:0')
    dataset = ResearchDataset()
    schema = feature_schema()
    train_cpu, val_cpu = prepare_splits(dataset, torch.device('cpu'))
    train_groups = {dataset.source_group(batch.plan.sample_id) for batch in train_cpu}
    if (len(train_cpu), len(val_cpu), len(train_groups), sum(b.labels.numel() for b in train_cpu)) != (88, 10, 83, 16421):
        raise ValueError('Unexpected frozen partition or supervision counts')
    plans = [CandidatePlan.from_batch(batch, schema, dataset.source_group(batch.plan.sample_id), RULE_FAMILY)
             for batch in val_cpu]
    references, cache_hash, cache = verified_scores(root / 'phase07d-fusion', root, dataset, val_cpu, plans)
    train_offsets, audit = cross_fit_frequency(train_cpu, dataset.source_group, schema, CONFIG['frequency_strength'])
    for source, fold in audit.items():
        if (set(fold['fit_sources']) != train_groups - {source}
                or fold['fit_pairs'] + fold['scored_pairs'] != 16421):
            raise ValueError(f'{source}: cross-fit table does not have the expected source complement')
    print('Verified 83 source exclusions for 88 training plans', flush=True)
    train = [with_offsets(batch, batch.pairs, train_offsets[batch.plan.sample_id], device) for batch in train_cpu]
    model_f = fit_frequency(train_cpu, schema, CONFIG['frequency_strength'])
    val_offsets = ValidationRanking(val_cpu).predictions(model_f)
    val = [with_offsets(batch, batch.candidates(), val_offsets[batch.plan.sample_id], device) for batch in val_cpu]
    ranking = ValidationRanking(val)

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.residual-', dir=output.parent) as temporary:
        stage = Path(temporary) / 'result'
        stage.mkdir()
        frequency_path = stage / 'frequency.pt'
        save_checkpoint(frequency_path, model_f, 'Frequency', schema, CONFIG, dataset.seed, dataset.split_sha256, None)
        reloaded_f = ValidationRanking(val_cpu).predictions(load_checkpoint(frequency_path, dataset, schema,
                                                                            torch.device('cpu')))
        if any(not torch.equal(scores, reloaded_f[sample]) for sample, scores in val_offsets.items()):
            raise ValueError('Reloaded Frequency table changed its validation scores')
        seeds, checkpoints, residual_predictions = {}, {}, {}
        for seed in SELECTION_SEEDS:
            base = unpack_scores(cache, plans, seed)
            if any(not np.array_equal(base[sample]['Frequency'], scores.numpy()) for sample, scores in val_offsets.items()):
                raise ValueError('The full training Frequency does not match 07-D')
            seeds[seed] = {name: measure(plans, {sample: scores[name] for sample, scores in base.items()})
                           for name in ('Frequency', 'MLP', 'GCN')}
            checkpoints[seed] = {}
            for name in BRANCHES:
                scores, record = train_branch(name, seed, train, val, ranking, schema, dataset, device, stage)
                label = 'Frequency+' + name
                seeds[seed][label] = measure(plans, scores)
                checkpoints[seed][label] = record
                residual_predictions[f'{seed}_{label}'] = np.concatenate([scores[plan.sample_id] for plan in plans])
        offsets_file, predictions_file = stage / 'frequency-offsets.npz', stage / 'residual-predictions.npz'
        np.savez_compressed(offsets_file, **{f'train_{i}': s.numpy() for i, s in train_offsets.items()},
                            **{f'val_{i}': s.numpy() for i, s in val_offsets.items()})
        np.savez_compressed(predictions_file, **residual_predictions)
        implementation = source_revision()
        implementation['source_sha256'].update({name: sha256(PROJECT / name) for name in (
            PROTOCOL, 'training/phase07g.py', 'training/residual_prior.py', 'evaluation/residual_comparison.py',
            'evaluation/phase07e.py', 'evaluation/candidate_selection.py', 'evaluation/multidimensional.py',
            'training/fusion_selection.py')})
        write_json(stage / 'cross-fit-audit.json', audit)
        write_json(stage / 'run.json', {
            'split_sha256': dataset.split_sha256, 'assets_sha256': read_json(DATASET / 'splits.json')['assets_sha256'],
            'seed': dataset.seed, 'initialization_seeds': SELECTION_SEEDS, 'base_config': CONFIG,
            'environment': {'python': platform.python_version(), 'torch': str(torch.__version__),
                            'numpy': np.__version__, 'device': str(device), 'hardware': torch.cuda.get_device_name(device)},
            'implementation': implementation, 'reference_checkpoints': references, 'reference_cache_sha256': cache_hash,
            'train_ids': [batch.plan.sample_id for batch in train_cpu], 'val_ids': [plan.sample_id for plan in plans],
            'cross_fit_audit_sha256': sha256(stage / 'cross-fit-audit.json'),
            'frequency_checkpoint_sha256': sha256(frequency_path), 'offsets_sha256': sha256(offsets_file),
            'residual_predictions_sha256': sha256(predictions_file), 'checkpoints': checkpoints, 'validation': seeds,
        })
        summary = summarize(seeds)
        write_json(stage / 'summary.json', summary)
        stage.rename(output)
    print(f'07-G recommendation: {summary["recommendation"]}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-root', type=Path, default=PROJECT.parent / '.venv/gcn-runs')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.reference_root.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
