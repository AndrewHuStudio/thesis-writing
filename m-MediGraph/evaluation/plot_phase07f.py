"""Plot paired validation effects and the baseline fit trajectory."""

import argparse
import json
from pathlib import Path

from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np


LABELS = {
    'lower-lr': 'LR 0.0005', 'higher-lr': 'LR 0.002', 'adam-beta2': 'Adam β2 = 0.99',
    'dropout': 'Dropout 0.2', 'weight-decay': 'Weight decay 0.0001', 'pair-balanced': 'Pair-weighted',
    'large-weighted': 'Large plans ×2', 'small-weighted': 'Small plans ×2', 'hard-weighted': 'Hard pairs ×2',
}


def plot(runs, destination):
    summary = json.loads((runs / 'summary.json').read_bytes())
    histories = [json.loads((runs / str(seed) / 'baseline/run.json').read_bytes())['history']
                 for seed in summary['seeds']]
    epochs = [row['epoch'] for row in histories[0]]
    fig, (loss, recall, effects) = plt.subplots(1, 3, figsize=(14, 4.6), layout='constrained',
                                               gridspec_kw={'width_ratios': [1, 1, 1.3]})
    for key, label, color in (('train_eval_bce', 'Train', '#26698A'), ('val_bce', 'Validation', '#A6661C')):
        values = np.array([[row[key] for row in history] for history in histories])
        loss.plot(epochs, values.mean(axis=0), label=label, color=color, linewidth=2)
        loss.fill_between(epochs, values.min(axis=0), values.max(axis=0), color=color, alpha=0.14)
    recalls = np.array([[row['n_budget']['recall'] for row in history] for history in histories])
    recall.plot(epochs, recalls.mean(axis=0), color='#26698A', linewidth=2)
    recall.fill_between(epochs, recalls.min(axis=0), recalls.max(axis=0), color='#26698A', alpha=0.14)
    for idx, history in enumerate(histories):
        epoch = summary['strategies']['baseline']['checkpoint_rules']['recall'][idx]['epoch']
        recall.scatter(epoch, history[epoch - 1]['n_budget']['recall'], color='#A6661C', s=19, zorder=3,
                       label='Selected epoch' if idx == 0 else None)
    for idx, name in enumerate(reversed(LABELS)):
        result = summary['strategies'][name]
        values = np.array(result['paired_deltas']['recall']) * 100
        color = '#267559' if all(result['gates'].values()) else '#26698A'
        effects.hlines(idx, values.min(), values.max(), color=color, alpha=0.5)
        effects.scatter(values, [idx] * len(values), color=color, alpha=0.7, s=14)
        effects.scatter(values.mean(), idx, marker='D', color=color, s=26, zorder=3)
    effects.axvline(0, color='#636D74', linewidth=1)
    effects.axvline(2, color='#A6661C', linestyle=':', linewidth=1.4)
    effects.set(yticks=range(len(LABELS)), yticklabels=list(reversed(LABELS.values())),
                xlabel='Recall change vs paired baseline (percentage points)', title='Paired strategy effects')
    loss.set(xlabel='Epoch', ylabel='BCE', title='Baseline learning curves', xlim=(1, 30))
    loss.legend(frameon=False)
    recall.set(xlabel='Epoch', ylabel='Recall', title='Baseline N-budget recall', xlim=(1, 30))
    recall.yaxis.set_major_formatter(PercentFormatter(1))
    recall.legend(frameon=False)
    for ax in (loss, recall):
        ax.grid(axis='y', color='#E4E8E9')
    effects.grid(axis='x', color='#E4E8E9')
    for ax in (loss, recall, effects):
        ax.spines[['top', 'right']].set_visible(False)
    fig.suptitle('07-F  |  Three paired seeds. Bands show ranges, diamonds show mean paired changes.')
    fig.savefig(destination, dpi=200, facecolor='white')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    plot(args.runs, args.output)


if __name__ == '__main__':
    main()
