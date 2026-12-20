"""Check historical data and checkpoint compatibility without training."""
import argparse
import json
from pathlib import Path
import sys

import torch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from baselines.relation_prediction.data import load_dataset
from baselines.relation_prediction.model import load_checkpoint


def verify(dataset, checkpoint_path):
    samples, _, vocabulary = load_dataset(dataset)
    if not samples:
        raise ValueError('Expected at least one graph in the dataset manifest')
    model, checkpoint = load_checkpoint(checkpoint_path)
    if checkpoint['configuration']['feature_order'] != vocabulary['node_feature_order']:
        raise ValueError('Checkpoint and dataset feature orders differ')
    sample = samples[0]
    pairs = sample['all_pairs']
    with torch.inference_mode():
        scores = model.score_pairs(sample['x'], pairs).sigmoid()
        reversed_scores = model.score_pairs(sample['x'], pairs.flip(dims=(1,))).sigmoid()
    if scores.shape != (len(pairs),) or not torch.isfinite(scores).all():
        raise ValueError('Expected one finite score per candidate pair')
    torch.testing.assert_close(scores, reversed_scores)
    return {
        'plans_loaded': len(samples),
        'nodes_loaded': sum(len(row['node_ids']) for row in samples),
        'confirmed_positive_pairs': sum(len(row['positive_pairs']) for row in samples),
        'confirmed_negative_pairs': sum(len(row['negative_pairs']) for row in samples),
        'unknown_pairs': sum(int((row['pair_labels'] == -1).sum()) for row in samples),
        'scored_plan': sample['plan_id'],
        'finite_symmetric_scores': len(scores),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, default=PROJECT / 'datasets/单层医院_v1')
    parser.add_argument('--checkpoint', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.dataset, args.checkpoint), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
