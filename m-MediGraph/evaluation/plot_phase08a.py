"""Visualize the fixed fold-out results and propagation diagnostics."""

import argparse
import json
from pathlib import Path
from statistics import mean

from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np


MODELS = {'Frequency': ('Frequency', '#9C702F'), 'MLP': ('MLP', '#627980'),
          'GCN': ('GCN', '#285A8E'), 'GCN_dropout': ('GCN + Dropout', '#448975')}


def plot(directory, output):
    summary = json.loads((directory / 'summary.json').read_bytes())
    heterophily = json.loads((directory / 'heterophily.json').read_bytes())['similarity']
    seeds = json.loads((directory / 'results.json').read_bytes())['provenance']['seeds']
    fig, (folds, groups, propagation) = plt.subplots(1, 3, figsize=(15.5, 4.7), layout='constrained')
    fold_ids = ['1', '2', '3', '4', '5']
    for key, (label, color) in MODELS.items():
        by_fold = summary['means'][key]['by_fold']
        folds.plot(fold_ids, [by_fold[fold]['recall'] for fold in fold_ids], marker='o', linewidth=2,
                   label=label, color=color)
    oracle = summary['complementarity']
    folds.plot(fold_ids, [oracle[fold]['oracle_recall'] for fold in fold_ids], '--', marker='.', linewidth=1.4,
               color='#273536', label='Per-plan label oracle')
    folds.set(xlabel='Outer fold', title='Fold-out N-budget recall')
    folds.yaxis.set_major_formatter(PercentFormatter(1))
    folds.legend(frameon=False, fontsize=8)
    cohorts = ['A', 'B', 'C', 'same_zone', 'cross_zone', 'with_prior', 'without_prior']
    x = np.arange(len(cohorts))
    for i, (key, (_, color)) in enumerate(MODELS.items()):
        values = [summary['strata'][g]['experts'][key]['pooled_recall'] for g in cohorts]
        groups.bar(x + (i - 1.5) * 0.19, values, width=0.18, color=color)
    groups.set(xticks=x, xticklabels=['A', 'B', 'C', 'Same\nzone', 'Cross\nzone', 'With\nprior', 'Without\nprior'],
               title='Recall by subgroup')
    groups.yaxis.set_major_formatter(PercentFormatter(1))
    for scope, label, color in (('overall', 'All verified', '#273536'),
                                ('with_prior', 'With prior edge', '#9C702F'),
                                ('without_prior', 'Without prior edge', '#285A8E')):
        stats = heterophily[scope]
        field = 'source_macro_within_plan_auc'
        raw = [stats[name][field] for name in ('X', 'AX', 'A2X')]
        learned = [mean(stats[f'{seed}_{name}'][field] for seed in seeds) for name in ('H', 'AH', 'Z')]
        propagation.plot([0, 1, 2], raw, marker='o', color=color, label=label)
        propagation.plot([3, 4, 5], learned, marker='o', color=color)
    propagation.axhline(0.5, color='#65747b', linestyle=':', linewidth=1)
    propagation.set(xticks=range(6), xticklabels=['X', 'ÂX', 'Â²X', 'H', 'ÂH', 'Z'],
                    ylabel='Within-plan similarity AUROC', title='Feature similarity and propagation')
    propagation.legend(frameon=False, fontsize=8)
    for axis in (folds, groups, propagation):
        axis.spines[['top', 'right']].set_visible(False)
        axis.set_axisbelow(True)
        axis.grid(axis='y', color='#E5EAEC')
    fig.suptitle('08-A  |  98 fold-out plans from 93 sources', fontsize=12)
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
