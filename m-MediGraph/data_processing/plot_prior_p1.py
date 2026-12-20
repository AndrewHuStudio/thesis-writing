"""Draw representative frozen message graphs in semantic adjacency order."""

import argparse
import json
from pathlib import Path

from matplotlib import pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
import numpy as np

from build_prior_p1 import DATASET, GRAPHS_NAME, PRIOR, STRUCTURE_NAME, read_frozen, read_semantic_plans
from encode_nodes_p1 import read_json
from prior_rules_p1 import RULE_FAMILY


CASES = (
    ('15', 'A  |  Hospital floor', 'Public backbone and disconnected functions'),
    ('107', 'B  |  Outpatient group', 'Example with all three rule families'),
    ('100', 'C  |  Small clinical plan', 'Sparse graph at a smaller scale'),
    ('42', 'B  |  Infectious disease clinic', 'Internal links without cross-zone edges'),
)
FAMILIES = ('local', 'business', 'circulation')
COLORS = ('#f3f6fa', '#007e78', '#bd560e', '#3658b3')
ZONE_LABELS = {'unknown': '?', 'not_applicable': 'N/A'}
DEFAULT_OUTPUT = DATASET.parent / 'experiments/GCN-V2/P1/05-B先验图案例.png'


def draw_panel(axis, spaces, graph, stats, title, note):
    n = len(spaces)
    order = sorted(range(n), key=lambda i: (spaces[i].functional_zone in ZONE_LABELS,
                                            spaces[i].functional_zone, spaces[i].type, i))
    positions = {node: local_row for local_row, node in enumerate(order)}
    pixels = np.zeros((n, n), dtype=np.uint8)
    for left, right, rule in graph['edges']:
        i, j = positions[left], positions[right]
        pixels[i, j] = pixels[j, i] = 1 + FAMILIES.index(RULE_FAMILY[rule])
    axis.imshow(pixels, cmap=ListedColormap(COLORS), vmin=0, vmax=3, interpolation='nearest')

    zones = [spaces[i].functional_zone for i in order]
    starts = [0] + [i for i in range(1, n) if zones[i - 1] != zones[i]]
    ends = starts[1:] + [n]
    major = [(a, b) for a, b in zip(starts, ends, strict=True) if b - a >= 0.045 * n]
    labels = [ZONE_LABELS.get(zones[a], zones[a]) for a, _ in major]
    midpoints = [(a + b - 1) / 2 for a, b in major]
    for stop in starts[1:]:
        axis.axvline(stop - .5, color='#9caabc', linewidth=.45, alpha=.7)
        axis.axhline(stop - .5, color='#9caabc', linewidth=.45, alpha=.7)
    axis.set_xticks(midpoints, labels, rotation=40, ha='right', fontsize=8)
    axis.set_yticks(midpoints, labels, fontsize=8)
    axis.tick_params(length=0, pad=4, labelcolor='#495971')
    for spine in axis.spines.values():
        spine.set_color('#a5b2c3')
    axis.set_title(f"Plan {graph['sample_id']}  |  {title}\n{note}", loc='left', fontsize=11, pad=9,
                   color='#16263b', linespacing=1.45)
    prior, complete = stats['prior'], stats['complete']
    axis.set_xlabel(f"{n} nodes   |   {prior['edges']:,} / {complete['edges']:,} edges   |   "
                    f"{prior['isolated_nodes']} isolates   |   {prior['cross_zone_edges']} cross-zone",
                    fontsize=8, color='#263850', labelpad=9)


def plot(prior, output):
    freeze = read_frozen(DATASET, prior)
    wanted = {sample_id for sample_id, _, _ in CASES}
    spaces = {plan['sample_id']: rows for plan, _, rows, _ in read_semantic_plans(DATASET, freeze['inputs_sha256'])
              if plan['sample_id'] in wanted}
    with (prior / GRAPHS_NAME).open(encoding='utf-8') as stream:
        graphs = {graph['sample_id']: graph for graph in map(json.loads, stream) if graph['sample_id'] in wanted}
    stats = {row['sample_id']: row for row in read_json(prior / STRUCTURE_NAME)['plans']}

    figure, axes = plt.subplots(2, 2, figsize=(10.4, 11.5), facecolor='white')
    figure.subplots_adjust(left=.10, right=.95, top=.88, bottom=.11, hspace=.51, wspace=.29)
    figure.text(.084, .967, 'Semantic prior message graphs', fontsize=20, weight='bold', color='#16263b')
    figure.text(.084, .933, 'Nodes are reordered for display by functional zone and use. Matrix axes do not encode floor geometry.',
                fontsize=9, color='#495971')
    for axis, (sample_id, title, note) in zip(axes.flat, CASES, strict=True):
        draw_panel(axis, spaces[sample_id], graphs[sample_id], stats[sample_id], title, note)
    legend = ['No message edge', 'Within-zone function', 'Cross-zone service', 'Circulation']
    figure.legend([Patch(facecolor=color, edgecolor='#c3ceda', linewidth=.5) for color in COLORS], legend,
                  loc='lower center', bbox_to_anchor=(.5, .041), frameon=False, ncols=4, fontsize=9)
    figure.text(.5, .028, 'Edge counts show prior / complete, with self-loops omitted.  ?  Unknown zone.  N/A  Not applicable.',
                ha='center', fontsize=8, color='#495971')
    figure.text(.5, .013, 'Only larger zone bands are labelled. Cross-zone counts require two known, different zones.',
                ha='center', fontsize=8, color='#495971')
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, dpi=180, facecolor='white')
    plt.close(figure)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prior', type=Path, default=PRIOR)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    plot(args.prior.resolve(), args.output.resolve())
