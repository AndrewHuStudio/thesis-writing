"""Render publication-ready P0 audit figures from the saved statistics."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager

ARTIFACTS = Path(__file__).resolve().parents[1] / 'experiments/GCN-V2/P0'


def draw():
    summary = json.loads((ARTIFACTS / '审计统计.json').read_text(encoding='utf-8'))
    review = json.loads((ARTIFACTS / '关系监督统计.json').read_text(encoding='utf-8'))
    available = {font.name for font in font_manager.fontManager.ttflist}
    if 'Microsoft YaHei' in available:
        plt.rcParams['font.family'] = 'Microsoft YaHei'
    else:
        plt.rcParams['font.family'] = 'DejaVu Sans'
    chinese = 'Microsoft YaHei' in available
    plt.rcParams.update({'axes.spines.top': False, 'axes.spines.right': False,
                         'svg.fonttype': 'path', 'font.size': 10})
    figure, axes = plt.subplots(1, 2, figsize=(10.4, 4.2), layout='constrained')
    grains = ['A', 'B', 'C', '待定', '无标注']
    labels = grains if chinese else ['A', 'B', 'C', 'Pending', 'Unannotated']
    counts = [summary['candidate_grains'][key] for key in grains]
    bars = axes[0].barh(labels, counts, color=['#2B6472'] * 3 + ['#B07D36', '#8B949C'])
    axes[0].bar_label(bars, padding=4)
    axes[0].invert_yaxis()
    axes[0].set_xlim(0, max(counts) * 1.20)
    axes[0].set_xlabel('编号项目数' if chinese else 'Numbered projects')
    axes[0].set_title('a  样本粒度初筛' if chinese else 'a  Preliminary sample classes', loc='left')

    counts = review['totals']
    labels = (['有定位开口', '无定位开口', '未记录通行'] if chinese
              else ['Located opening', 'No located opening', 'Access unrecorded'])
    values = [counts[key] for key in ('located_access', 'unlocated_access', 'unlabeled_pairs')]
    bars = axes[1].barh(labels, values, color=['#2B6472', '#4C8B91', '#8B949C'])
    axes[1].set_xscale('log')
    axes[1].set_xlim(100, 3_000_000)
    axes[1].bar_label(bars, labels=[f'{value:,}' for value in values], padding=4)
    axes[1].invert_yaxis()
    axes[1].set_xlabel('无向空间对数（对数轴）' if chinese else 'Unordered node pairs (log scale)')
    axes[1].set_title('b  直接通行证据' if chinese else 'b  Existing access evidence', loc='left')
    figure.savefig(ARTIFACTS / 'P0_样本粒度与通行证据.svg', metadata={'Date': None})
    figure.savefig(ARTIFACTS / 'P0_样本粒度与通行证据.png', dpi=300)
    plt.close(figure)


if __name__ == '__main__':
    draw()
