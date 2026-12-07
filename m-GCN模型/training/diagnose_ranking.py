"""Read 07-B validation checkpoints and replay their training trajectories for 07-C."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import torch

from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.selection_metrics import selection_metrics
from training.data import PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_splits
from training.engine import fit, load_checkpoint, make_model, save_checkpoint
from training.run import SELECTION_SEEDS, sha256, source_revision


REFERENCES = {'A': ('GCN', {}), 'MLP': ('MLP', {}), 'Frequency': ('Frequency', {})}
DECODERS = {
    'A-sum': ('GCN', {'decoder_variant': 'sum'}),
    'A-exchange': ('GCN', {'decoder_variant': 'exchange'}),
    'A-relations': ('GCN', {'decoder_variant': 'relations'}),
    'MLP-relations': ('MLP', {'decoder_variant': 'relations'}),
}
EPOCH_RULES = ('BCE', 'AP', 'Recall')
DIAGNOSTIC_FILES = ('evaluation/ranking_diagnostics.py', 'training/diagnose_ranking.py', 'models/decoder_variants.py')


def metadata(dataset):
    result = source_revision()
    result['source_sha256'].update({path: sha256(PROJECT / path) for path in DIAGNOSTIC_FILES})
    return {'split_seed': dataset.seed, 'split_sha256': dataset.split_sha256,
            'implementation': result, 'torch': str(torch.__version__)}


def read_previous(root, dataset, seed):
    parent = root / f'phase07b-reference-{seed}'
    record = json.loads((parent / 'run.json').read_bytes())
    if (record['split_sha256'] != dataset.split_sha256 or record['initialization_seed'] != seed
            or record['mode'] != 'selection'
            or any(record['partitions'][split]['sample_ids'] != [p.sample_id for p in dataset.plans(split)]
                   for split in ('train', 'val'))):
        raise ValueError(f'{parent}: incompatible 07-B reference')
    return parent, record


def load_previous(parent, record, name, dataset, schema, device):
    path = parent / record['models'][name]['checkpoint']
    if sha256(path) != record['models'][name]['checkpoint_sha256']:
        raise ValueError(f'{path}: checkpoint fingerprint differs from its 07-B record')
    return load_checkpoint(path, dataset, schema, device)


def audit(dataset, validation, schema, root, device):
    ranking = ValidationRanking(validation)
    results = {}
    for seed in SELECTION_SEEDS:
        parent, record = read_previous(root, dataset, seed)
        results[seed] = {}
        for name in REFERENCES:
            model = load_previous(parent, record, name, dataset, schema, device)
            logits = ranking.predictions(model)
            results[seed][name] = ranking.detail(logits, model) | {'main': ranking.quick(logits)}
    return results


def replay_variant(name, variant_config, config, seed, train, validation, dataset, schema, out, device,
                   reference=None, budget_prediction=None):
    torch.manual_seed(seed)
    config = config | variant_config | {'initialization_seed': seed}
    model = make_model(name, schema, config, device)
    ranking = ValidationRanking(validation)
    best, trace = {}, []

    def observe(candidate, epoch, val_bce):
        predictions = ranking.predictions(candidate)
        metrics = ranking.quick(predictions)
        trace.append({'epoch': epoch, 'val_bce': val_bce} | metrics)
        objectives = {'AP': metrics['average_precision'], 'Recall': metrics['recall']}
        for rule, value in objectives.items():
            if rule not in best or value > best[rule][0]:
                best[rule] = (value, epoch, {key: val.detach().cpu().clone()
                                            for key, val in candidate.state_dict().items()})

    epoch, history = fit(model, train, validation, config, seed, monitor=observe)
    if budget_prediction is not None:
        baseline = ranking.predictions(model)
        if any(not torch.equal(value, budget_prediction[key]) for key, value in baseline.items()):
            raise ValueError(f'{name}/{seed}: replay changed the 07-B BCE-selected scores')
        if epoch != reference['best_epoch']:
            raise ValueError(f'{name}/{seed}: replay changed the 07-B BCE-selected epoch')
    best['BCE'] = (history[epoch - 1]['val_bce'], epoch, {key: value.detach().cpu().clone()
                                                        for key, value in model.state_dict().items()})
    selections = {}
    for rule in EPOCH_RULES:
        value, chosen, state = best[rule]
        model.load_state_dict(state)
        predictions = ranking.predictions(model)
        filename = f'{rule}.pt'
        checkpoint = out / filename
        save_checkpoint(checkpoint, model, name, schema, config, dataset.seed, dataset.split_sha256, chosen)
        restored = load_checkpoint(checkpoint, dataset, schema, device)
        restored_scores = ranking.predictions(restored)
        if any(not torch.equal(score, restored_scores[key]) for key, score in predictions.items()):
            raise ValueError(f'{checkpoint}: checkpoint restoration changed validation scores')
        selections[rule] = {
            'epoch': chosen, 'objective': value, 'checkpoint': filename, 'sha256': sha256(checkpoint),
            'ranking': ranking.detail(predictions, model) | {'main': ranking.quick(predictions)},
            'stratified': selection_metrics(validation, predictions, schema, dataset.source_group, RULE_FAMILY),
        }
    return {'parameters': sum(p.numel() for p in model.parameters()), 'config': config,
            'matched_07b_bce_checkpoint': reference is not None, 'trace': trace,
            'history': history, 'selections': selections}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('audit', 'replay', 'decoders'))
    parser.add_argument('--reference-root', type=Path, default=PROJECT.parent / '.venv/gcn-runs')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seed', type=int, choices=SELECTION_SEEDS)
    parser.add_argument('--device', default='cuda:0')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output directory')
    if args.mode != 'audit' and args.seed is None:
        parser.error('Training diagnostics require --seed')
    device = torch.device(args.device)
    if device.type == 'cuda':
        os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    dataset = ResearchDataset()
    schema = feature_schema()
    train, val = prepare_splits(dataset, device, explicit=args.mode == 'decoders')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.ranking-', dir=args.output.parent) as tmp:
        out = Path(tmp) / 'result'
        out.mkdir()
        record = metadata(dataset) | {'mode': args.mode, 'device': str(device), 'seed': args.seed,
                                     'partitions': {key: [p.sample_id for p in dataset.plans(key)]
                                                    for key in ('train', 'val')}}
        if args.mode == 'audit':
            record['models'] = audit(dataset, val, schema, args.reference_root, device)
        elif args.mode == 'replay':
            parent, old = read_previous(args.reference_root, dataset, args.seed)
            ranking = ValidationRanking(val)
            record['models'] = {}
            for label in ('A', 'MLP'):
                name, variant_config = REFERENCES[label]
                print(f'Replaying {label}, seed {args.seed}', flush=True)
                previous = load_previous(parent, old, label, dataset, schema, device)
                previous_scores = ranking.predictions(previous)
                subdir = out / label
                subdir.mkdir()
                record['models'][label] = replay_variant(
                    name, variant_config, old['config'], args.seed, train, val, dataset, schema, subdir, device,
                    reference=old['models'][label], budget_prediction=previous_scores)
        else:
            _, old = read_previous(args.reference_root, dataset, args.seed)
            record['models'] = {}
            for label, (name, variant_config) in DECODERS.items():
                print(f'Training {label}, seed {args.seed}', flush=True)
                subdir = out / label
                subdir.mkdir()
                record['models'][label] = replay_variant(
                    name, variant_config, old['config'], args.seed, train, val, dataset, schema, subdir, device)
        (out / 'run.json').write_bytes((json.dumps(record, indent=2, allow_nan=False) + '\n').encode('utf-8'))
        out.rename(args.output)
    print(args.output)


if __name__ == '__main__':
    main()
