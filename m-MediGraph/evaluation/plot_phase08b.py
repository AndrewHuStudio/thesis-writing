"""Plot the original experts and preregistered 08-B fusion comparisons."""

import argparse
import json
from pathlib import Path
from statistics import mean

from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np


METHODS = ('Frequency', 'MLP', 'GCN', 'constant', 'rule', 'gate')
LABELS = ('Frequency', 'MLP', 'GCN', 'Constant', 'Zone rule', 'Zone gate')
COLORS = ('#A17130', '#788D94', '#3B6591', '#4D8196', '#4A8872', '#665693')


def plot(directory, output):
    summary = json.loads((directory / 'summary.json').read_bytes())
    record = json.loads((directory / 'run.json').read_bytes())
    means, comparisons = summary['means'], summary['comparisons']
    fig, ((recall, quality), (fold, weights)) = plt.subplots(2, 2, figsize=(12.8, 7.5), layout='constrained')
    x = np.arange(len(METHODS))
    recall.bar(x, [means[name]['recall'] for name in METHODS], color=COLORS, width=0.67)
    recall.axhline(means['Frequency']['recall'] + 0.02, linestyle=':', color='#7a5540', linewidth=1,
                   label='Frequency +2 pp gate')
    recall.set(xticks=x, xticklabels=LABELS, title='Known-positive recall at the fixed N budget',
               ylim=(0, max(means['Frequency']['recall'] + 0.045, max(means[m]['recall'] for m in METHODS))))
    recall.yaxis.set_major_formatter(PercentFormatter(1))
    recall.legend(frameon=False, fontsize=9)
    for j, (key, label, color) in enumerate((('precision', 'Verified-pair precision', '#3B6591'),
                                           ('unknown_share', 'Unknown candidate share', '#B08D5D'))):
        quality.bar(x + (j - 0.5) * 0.33, [means[name][key] for name in METHODS], width=0.31,
                    label=label, color=color)
    quality.set(xticks=x, xticklabels=LABELS, ylim=(0, 1.05), title='Precision and unknown share')
    quality.yaxis.set_major_formatter(PercentFormatter(1))
    quality.legend(frameon=False, fontsize=9, loc='upper center', ncol=2)
    for i, name in enumerate(METHODS[3:], start=3):
        values = comparisons[f'{name}_vs_Frequency']['fold_recall_deltas']
        fold.plot(list(values), np.array(list(values.values())) * 100, 'o-', linewidth=1.8,
                  label=LABELS[i], color=COLORS[i])
    fold.axhline(0, color='#526875', linewidth=1)
    fold.set(xlabel='Outer fold', ylabel='Recall difference (percentage points)', title='Paired changes vs Frequency')
    fold.legend(frameon=False, fontsize=9)
    slots = []
    for method in ('rule', 'gate'):
        for status in range(3):
            slots.append([mean(item['weights'][method][status][expert] / 1000
                               for seed in record['weights'].values() for item in seed.values())
                          for expert in range(3)])
    previous = np.zeros(len(slots))
    for expert, color in enumerate(COLORS[:3]):
        vector = np.array(slots)[:, expert]
        weights.bar(np.arange(len(slots)), vector, bottom=previous, width=0.64, color=color, label=LABELS[expert])
        previous += vector
    weights.set(xticks=np.arange(len(slots)), xticklabels=['Missing', 'Same', 'Cross'] * 2, ylim=(0, 1.18),
                title='Mean fitted expert weights by zone state')
    weights.yaxis.set_major_formatter(PercentFormatter(1))
    weights.set_xlabel('Rule                               Gate')
    weights.legend(frameon=False, fontsize=9, loc='upper center', ncol=3)
    for axis in (recall, quality, fold, weights):
        axis.spines[['top', 'right']].set_visible(False)
        axis.set_axisbelow(True)
        axis.grid(axis='y', color='#E5EAEC')
    fig.suptitle('08-B  |  Conditional fusion on the original 08-A outer predictions', fontsize=12)
    fig.savefig(output, dpi=200, facecolor='white')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('analysis', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    plot(args.analysis, args.output)


if __name__ == '__main__':
    main()
