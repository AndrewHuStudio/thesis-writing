"""Plot N-budget subgroup recall and paired residual contrasts from summary.json."""

import argparse
import json
from pathlib import Path

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter


METHODS = ('Frequency', 'MLP', 'GCN', 'Frequency+MLP', 'Frequency+GCN')
LABELS = ('Frequency', 'MLP', 'GCN', 'F + MLP', 'F + GCN')
COLORS = ('#9C702F', '#8D9AA0', '#39668A', '#408472', '#443F94')
CONTRASTS = (
    ('Frequency+MLP :: MLP', 'Prior effect with MLP'),
    ('Frequency+GCN :: GCN', 'Prior effect with GCN'),
    ('Frequency+GCN :: Frequency+MLP', 'Graph effect with prior'),
    ('GCN :: MLP', 'Graph effect without prior'),
)


def plot(summary, output):
    fig, (recall, paired) = plt.subplots(1, 2, figsize=(12, 4.4), layout='constrained',
                                         gridspec_kw={'width_ratios': [1.3, 1]})
    rates = ('recall', 'a_recall', 'cross_zone_recall', 'without_prior_recall')
    nodes = np.arange(len(rates))
    for i, (method, label, color) in enumerate(zip(METHODS, LABELS, COLORS, strict=True)):
        recall.bar(nodes + (i - 2) * 0.15, [summary['means'][method][key] for key in rates],
                   width=0.14, color=color, label=label)
    recall.set(xticks=nodes, xticklabels=['Overall', 'Class A', 'Cross-zone', 'Without prior edge'],
               ylabel='Known-positive recall', title='N-budget recall by subgroup')
    recall.yaxis.set_major_formatter(PercentFormatter(1))
    recall.legend(frameon=False, fontsize=9, ncol=3, loc='upper center')
    recall.set_ylim(0, max(recall.get_ylim()[1] * 1.23, 0.30))
    for idx, (key, _) in enumerate(CONTRASTS):
        series = np.array(summary['paired_comparisons'][key]['by_seed']['recall']) * 100
        paired.hlines(idx, series.min(), series.max(), color='#39668A', alpha=0.6)
        paired.scatter(series, [idx] * len(series), color='#39668A', alpha=0.7, s=20)
        paired.scatter(series.mean(), idx, color='#443F94', marker='D', s=33, zorder=3)
    paired.axvline(0, color='#6C787E', linewidth=1)
    paired.set(yticks=range(len(CONTRASTS)), yticklabels=[label for _, label in CONTRASTS],
               xlabel='Paired N-recall difference (percentage points)', title='Prior and graph contributions')
    paired.invert_yaxis()
    for axis in (recall, paired):
        axis.spines[['top', 'right']].set_visible(False)
        axis.set_axisbelow(True)
    recall.grid(axis='y', color='#E5EAEC')
    paired.grid(axis='x', color='#E5EAEC')
    fig.suptitle('07-G  |  Three paired seeds on the frozen validation split', fontsize=12)
    fig.savefig(output, dpi=200, facecolor='white')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    plot(json.loads(args.summary.read_bytes()), args.output)


if __name__ == '__main__':
    main()
