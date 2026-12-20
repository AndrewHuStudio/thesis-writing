"""Plot the frozen 07-E budget and binary threshold curves from run.json."""

import argparse
import json
from pathlib import Path

from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np


COLORS = {'Frequency': '#A86419', 'MLP': '#348067', 'GCN': '#2E5DA8'}


def plot(record, destination):
    seed_runs = record['results']
    first_seed = str(record['initialization_seeds'][0])
    first = seed_runs[first_seed]
    rates = list(first['GCN']['budgets'])
    baseline = first['GCN']['binary']['overall']
    prevalence = baseline['positive'] / (baseline['positive'] + baseline['negative'])
    fig, axes = plt.subplots(2, 3, figsize=(13, 7.5), layout='constrained')
    for ax, key, title in zip(axes[0], ('recall', 'precision', 'unknown_share'),
                              ('Known-positive recall', 'Verified-pair precision', 'Unknown share'), strict=True):
        for name, color in COLORS.items():
            values = np.array([[rows[name]['budgets'][r]['overall'][key] for r in rates]
                               for rows in seed_runs.values()])
            x = np.arange(len(rates))
            ax.plot(x, values.mean(axis=0), 'o-', color=color, label=name, linewidth=2, markersize=4)
            ax.fill_between(x, values.min(axis=0), values.max(axis=0), color=color, alpha=0.13)
        ax.axvline(rates.index('1'), color='#65747b', linestyle=':', linewidth=1)
        ax.set(xticks=x, xticklabels=[f'{r}N' if r != '1' else 'N' for r in rates],
               xlabel='Global budget per plan', title=title)
    roc, pr, f1 = axes[1]
    for name, color in COLORS.items():
        curve = first[name]['binary']['overall']['curve']
        roc.plot(curve['fpr'], curve['recall'], color=color, linewidth=1.8)
        pr.step(curve['recall'], [1] + curve['precision'][1:], where='pre', color=color, linewidth=1.8)
        thresholds = np.asarray(curve['threshold'][1:])
        f1.step(thresholds[::-1], curve['f1'][1:][::-1], where='pre', color=color, linewidth=1.8)
    roc.plot([0, 1], [0, 1], color='#65747b', linestyle=':', linewidth=1)
    pr.axhline(prevalence, color='#65747b', linestyle=':', linewidth=1)
    f1.axvline(0, color='#65747b', linestyle=':', linewidth=1)
    roc.set(xlabel='False-positive rate', title='ROC', xlim=(0, 1), ylim=(0, 1.03))
    pr.set(xlabel='Recall', title='Precision–recall', xlim=(0, 1), ylim=(0, 1.03))
    f1.set(xlabel='Logit threshold', title='F1 by threshold', ylim=(0, 1.03))
    roc.xaxis.set_major_formatter(PercentFormatter(1))
    pr.xaxis.set_major_formatter(PercentFormatter(1))
    for ax in axes.flat:
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.grid(axis='y', color='#e0e6e7', linewidth=0.6)
        ax.spines[['top', 'right']].set_visible(False)
    axes[0, 0].legend(loc='upper left', frameon=False)
    fig.suptitle(f'07-E  |  Validation ranking and classification\n'
                 f'Budget curves show the mean and range across three paired seeds. Binary curves use seed {first_seed}.',
                 fontsize=12)
    fig.savefig(destination, dpi=200, facecolor='white')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    plot(json.loads(args.run.read_bytes()), args.output)


if __name__ == '__main__':
    main()
