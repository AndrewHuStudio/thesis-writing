"""Plot the archived independent evaluation budget curves."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator, PercentFormatter


def plot(summary, output):
    rates = ('0.5', '1', '2', '3', '5', '10')
    positions = list(range(len(rates)))
    styles = {'Frequency': ('#285785', 'o'), 'MLP': ('#00806F', 's'), 'GCN': ('#B34B24', '^')}
    measures = (('recall', 'Known-positive recall'), ('precision', 'Precision on verified pairs'),
                ('unknown_share', 'Share of selected pairs unknown'))
    fig, axes = plt.subplots(1, 3, figsize=(11.4, 3.65), layout='constrained')
    for ax, (field, description) in zip(axes, measures, strict=True):
        for model, (color, marker) in styles.items():
            points = [summary['means'][model]['budgets'][rate][field] for rate in rates]
            ax.plot(positions, points, color=color, marker=marker, linewidth=2, markersize=5, label=model)
        ax.axvline(1, color='#A3A8AD', linestyle=':', linewidth=1, zorder=0)
        ax.set_xticks(positions, [f'{rate}N' if rate != '1' else 'N' for rate in rates])
        ax.set_title(description, fontsize=11, loc='left')
        ax.yaxis.set_major_locator(MultipleLocator(0.1 if field == 'recall' else 0.05))
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.grid(axis='y', color='#EBEDF0', zorder=0)
        ax.spines[['top', 'right']].set_visible(False)
        ax.set_xlabel('Candidate budget per plan', fontsize=10)
    axes[0].legend(frameon=False, loc='upper left', fontsize=9)
    fig.suptitle('Independent evaluation | 12 plans, mean of three fixed seeds', fontsize=13, fontweight='bold')
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=240, facecolor='white')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    plot(json.loads(args.summary.read_bytes()), args.output)


if __name__ == '__main__':
    main()
