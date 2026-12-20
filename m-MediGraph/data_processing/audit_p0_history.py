"""Replay archived baseline predictions on CPU without restoring old datasets."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import torch

from audit_p0 import GCN, OUTPUT, ROOT, write_json

sys.path.insert(0, str(GCN / 'baselines/relation_prediction'))
from data import prepare_sample
from metrics import budget_recall, score_sample
from model import load_checkpoint

BASELINE_COMMIT = '3446fe4fd02cb943b09bb16da8e143eedc395e4f'
DATA = 'p-平面标注与数据处理/训练数据/单层医院_v1'
RUN = 'e-实验评估/20261114_Windows显卡训练/batch_20261114_103153_574675/seed_7'
GROUP = 'e-实验评估/20261116_关系模型分组对照/run_20261116_111027_795796/summary.json'


def archived(path):
    return subprocess.check_output(['git', 'show', f'{BASELINE_COMMIT}:{path}'], cwd=ROOT)


def audit_history():
    torch.set_num_threads(2)
    weights = archived(f'{RUN}/weights.pt')
    model, checkpoint = load_checkpoint(BytesIO(weights))
    vocabulary = json.loads(archived(f'{DATA}/vocabulary.json'))
    if checkpoint['configuration']['feature_order'] != vocabulary['node_feature_order']:
        raise ValueError('Checkpoint feature order differs from historical vocabulary')
    samples = []
    manifest = json.loads(archived(f'{DATA}/manifest.json'))
    selected = [row for row in manifest['plans'] if row['plan_id'].split('_')[0] in {'01', '44', '53'}]
    for row in selected:
        original = archived(f'{DATA}/{row["sample"]}')
        graph = prepare_sample(json.loads(original))
        with torch.inference_mode():
            scores = score_sample(model, graph).sigmoid().cpu().numpy()
        expected = archived(f'{RUN}/predictions/{row["plan_id"]}.npz')
        with np.load(BytesIO(expected), allow_pickle=False) as recorded:
            np.testing.assert_array_equal(recorded['node_ids'], graph['node_ids'])
            np.testing.assert_array_equal(recorded['pairs'], graph['all_pairs'].numpy())
            np.testing.assert_allclose(scores, recorded['scores'], rtol=2e-5, atol=2e-6)
            max_error = float(np.abs(scores - recorded['scores']).max())
        labels = graph['pair_labels']
        nodes, positive = len(graph['node_ids']), int((labels == 1).sum())
        samples.append({'plan_id': row['plan_id'], 'input_sha256': sha256(original).hexdigest(),
                        'archived_prediction_sha256': sha256(expected).hexdigest(),
                        'pairs': len(scores), 'max_score_error': max_error,
                        'observed_positive_recall_at_n': budget_recall(scores, labels, nodes),
                        'observed_positive_recall_at_positive_count': budget_recall(scores, labels, positive)})

    metric = 'group_macro_recall_at_n'
    scope_path, = (GCN / 'experiments/功能分区输入对照').glob('run_*/summary.json')
    scope_bytes = scope_path.read_bytes()
    scope = json.loads(scope_bytes)
    grouped = json.loads(archived(GROUP))
    historical = {
        'archive_commit': BASELINE_COMMIT, 'weights_sha256': sha256(weights).hexdigest(),
        'replay_device': 'cpu', 'replay_torch_version': str(torch.__version__), 'seed': 7,
        'averaging_metric': metric, 'replayed_training_pool_examples': samples,
        'grouped_archive': [{'model': row['model'], 'seed': row['seed'], 'recall': row['summary'][metric]}
                            for row in grouped['per_seed']],
        'scope_summary_sha256': sha256(scope_bytes).hexdigest(),
        'scope_archive': [{'seed': row['seed'], 'recall': row['summary'][metric]}
                          for row in scope['scoped']['per_seed']],
        'scope_encoding_coverage': scope['scope_and_encoding'],
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_json(OUTPUT / '基线复现记录.json', historical)
    print(json.dumps(historical, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    audit_history()
