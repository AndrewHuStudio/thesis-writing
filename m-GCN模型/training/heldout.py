"""Score the independent partition using an already frozen formal run."""

import argparse
import json
import os
from pathlib import Path

import torch

from evaluation.relation_metrics import evaluate
from evaluation.selection_metrics import selection_metrics
from training.data import RULE_FAMILY, ResearchDataset, feature_schema, prepare_plan
from training.engine import load_checkpoint
from training.run import FORMAL_PROTOCOL, sha256, source_revision


def read_frozen_run(directory):
    path = directory / 'run.json'
    freeze = json.loads((directory / 'freeze.json').read_bytes())
    if freeze['run_sha256'] != sha256(path):
        raise ValueError('Formal run record differs from its freeze')
    run = json.loads(path.read_bytes())
    if (run['mode'] != 'fit' or run['protocol'] != FORMAL_PROTOCOL
            or freeze['checkpoints'] != {name: row['checkpoint_sha256']
                                         for name, row in run['models'].items()}):
        raise ValueError('Incompatible formal evaluation freeze')
    for row in run['models'].values():
        if sha256(directory / row['checkpoint']) != row['checkpoint_sha256']:
            raise ValueError(f'{row["checkpoint"]}: frozen checkpoint changed')
    return run, freeze


def score(directory, device):
    run, freeze = read_frozen_run(directory)
    if run['implementation']['source_sha256'] != source_revision()['source_sha256']:
        raise ValueError('Training or evaluation sources differ from the frozen run')
    dataset = ResearchDataset()
    if run['split_sha256'] != dataset.split_sha256:
        raise ValueError('Independent partition differs from the frozen split')
    if device.type == 'cuda':
        os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    schema = feature_schema()
    test = tuple(prepare_plan(plan, device) for plan in dataset.plans('test'))
    models = {}
    for name, row in run['models'].items():
        model = load_checkpoint(directory / row['checkpoint'], dataset, schema, device)
        overall, logits = evaluate(model, test, FORMAL_PROTOCOL['budget_per_node'], schema)
        models[name] = {
            'epoch': row['best_epoch'], 'checkpoint_sha256': row['checkpoint_sha256'],
            'test': overall, 'selection': selection_metrics(test, logits, schema, dataset.source_group, RULE_FAMILY),
        }
    return {
        'protocol': FORMAL_PROTOCOL, 'split_sha256': dataset.split_sha256,
        'freeze': freeze, 'device': str(device), 'torch': str(torch.__version__),
        'sample_ids': [b.plan.sample_id for b in test],
        'source_groups': sorted({dataset.source_group(b.plan.sample_id) for b in test}),
        'models': models,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--device', default='cpu')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Choose a new result file: {args.output}')
    result = score(args.run, torch.device(args.device))
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')


if __name__ == '__main__':
    main()
