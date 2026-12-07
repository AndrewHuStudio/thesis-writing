"""Structural comparison of the semantic prior and the complete graph."""

from collections import Counter, defaultdict
from math import comb

import numpy as np

from prior_rules_p1 import MISSING, RULE_FAMILY


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def component_sizes(neighbors):
    sizes, remaining = [], set(range(len(neighbors)))
    while remaining:
        stack = [remaining.pop()]
        size = 0
        while stack:
            node = stack.pop()
            size += 1
            unseen = remaining.intersection(neighbors[node])
            remaining.difference_update(unseen)
            stack.extend(unseen)
        sizes.append(size)
    return sorted(sizes, reverse=True)


def propagation(features, neighbors, degrees):
    """Apply symmetric normalization of adjacency with unit self-loops."""
    weight = np.reciprocal(np.sqrt(degrees + 1.0))
    scaled = features * weight[:, None]
    messages = scaled.copy()
    for node, adjacent in enumerate(neighbors):
        if adjacent:
            messages[node] += scaled[adjacent].sum(axis=0)
    return messages * weight[:, None]


def rounded_signatures(vectors):
    return [tuple(row) for row in np.round(vectors, decimals=10)]


def context_statistics(matrix, neighbors, degrees):
    _, unique_labels = np.unique(matrix, axis=0, return_inverse=True)
    codes = unique_labels.tolist()
    classes = defaultdict(list)
    for node, code in enumerate(codes):
        classes[code].append(node)
    repeated = [members for members in classes.values() if len(members) > 1]
    messages = propagation(matrix, neighbors, degrees)
    first = rounded_signatures(messages)
    second = rounded_signatures(propagation(messages, neighbors, degrees))
    signatures = {
        'neighbor_ids': [tuple(adjacent) for adjacent in neighbors],
        'neighbor_feature_multiset': [tuple(sorted(codes[node] for node in adjacent)) for adjacent in neighbors],
        'normalized_1hop': first,
        'normalized_2hop': second,
    }
    separated = {}
    duplicate_pairs = sum(comb(len(members), 2) for members in repeated)
    for name, values in signatures.items():
        separated[name] = duplicate_pairs - sum(
            comb(count, 2) for members in repeated for count in Counter(values[i] for i in members).values()
        )
    common = {
        'repeated_groups': len(repeated), 'repeated_nodes': sum(map(len, repeated)), 'repeated_pairs': duplicate_pairs,
    }
    return (
        common | {'separated_repeated_pairs': separated, 'distinct_normalized_1hop': len(set(first)),
                  'distinct_normalized_2hop': len(set(second))},
        common | {'separated_repeated_pairs': dict.fromkeys(signatures, 0) | {'neighbor_ids': duplicate_pairs},
                  'distinct_normalized_1hop': 1, 'distinct_normalized_2hop': 1},
    )


def graph_stats(degrees, edges, components, zones, zones_with_external, zones_with_cross, cross, context):
    n = len(degrees)
    return {
        'edges': edges, 'density': ratio(edges, comb(n, 2)),
        'degree_histogram': dict(sorted(Counter(degrees.tolist()).items())),
        'isolated_nodes': int(np.count_nonzero(degrees == 0)), 'components': len(components),
        'largest_component_nodes': components[0], 'components_by_size': dict(sorted(Counter(components).items())),
        'known_zone_edges': cross[0], 'cross_zone_edges': cross[1],
        'known_zone_cross_share': ratio(cross[1], cross[0]), 'known_zones': len(zones),
        'zones_without_external_edges': sorted(zones.keys() - zones_with_external),
        'zones_without_known_cross_edges': sorted(zones.keys() - zones_with_cross),
        'context': context,
    }


def compare_plan(spaces, edges, matrix, truncated):
    n = len(spaces)
    neighbors = [[] for _ in spaces]
    labels = [space.functional_zone for space in spaces]
    zones = Counter(zone for zone in labels if zone not in MISSING)
    known_edges = cross_edges = 0
    zones_with_external, zones_with_cross = set(), set()
    zone_pairs, rules, families = Counter(), Counter(), Counter()
    for left, right, rule in edges:
        neighbors[left].append(right)
        neighbors[right].append(left)
        rules[rule] += 1
        families[RULE_FAMILY[rule]] += 1
        a, b = labels[left], labels[right]
        if a in zones and b in zones:
            known_edges += 1
            if a != b:
                cross_edges += 1
                zones_with_cross.update((a, b))
                zone_pairs['/'.join(sorted((a, b)))] += 1
        if a != b:
            zones_with_external.update((a, b))
    degrees = np.asarray([len(adjacent) for adjacent in neighbors], dtype=np.int64)
    for adjacent in neighbors:
        adjacent.sort()
    prior_context, complete_context = context_statistics(matrix, neighbors, degrees)
    complete_known = comb(sum(zones.values()), 2)
    complete_cross = complete_known - sum(comb(count, 2) for count in zones.values())
    complete_external = {zone for zone, size in zones.items() if size < n}
    complete_cross_zones = set(zones) if len(zones) > 1 else set()
    prior = graph_stats(degrees, len(edges), component_sizes(neighbors), zones, zones_with_external,
                        zones_with_cross, (known_edges, cross_edges), prior_context)
    complete = graph_stats(np.full(n, n - 1), comb(n, 2), [n], zones, complete_external,
                           complete_cross_zones, (complete_known, complete_cross), complete_context)
    prior.update({'edges_by_family': dict(sorted(families.items())), 'edges_by_rule': dict(sorted(rules.items())),
                  'cross_zone_pairs': dict(sorted(zone_pairs.items())), 'pairs_trimmed_by_degree_cap': truncated,
                  'isolated_nodes_by_zone': dict(sorted(Counter(labels[i] for i in np.flatnonzero(degrees == 0)).items()))})
    return {'nodes': n, 'zones': dict(sorted(zones.items())), 'prior': prior, 'complete': complete}


def combine(plans, key):
    graphs = [plan[key] for plan in plans]
    n = sum(plan['nodes'] for plan in plans)
    values = [graph['density'] for graph in graphs if graph['density'] is not None]
    sizes = Counter()
    for graph in graphs:
        sizes.update(graph['degree_histogram'])
    degrees = np.repeat(list(sizes), list(sizes.values()))
    context = [graph['context'] for graph in graphs]
    edge_total = sum(graph['edges'] for graph in graphs)
    known = sum(graph['known_zone_edges'] for graph in graphs)
    cross = sum(graph['cross_zone_edges'] for graph in graphs)
    result = {
        'plans': len(plans), 'nodes': n, 'edges': edge_total,
        'density': ratio(edge_total, sum(comb(plan['nodes'], 2) for plan in plans)),
        'plan_median_density': float(np.median(values)), 'plan_max_density': max(values),
        'degree': dict(zip(('min', 'median', 'p90', 'p95', 'max'), np.quantile(degrees, (0, .5, .9, .95, 1)).tolist())),
        'mean_degree': float(degrees.mean()), 'isolated_nodes': sum(graph['isolated_nodes'] for graph in graphs),
        'edgeless_plans': sum(graph['edges'] == 0 for graph in graphs),
        'components': sum(graph['components'] for graph in graphs),
        'largest_component_node_share': ratio(sum(graph['largest_component_nodes'] for graph in graphs), n),
        'largest_component_median_share': float(np.median([
            graph['largest_component_nodes'] / plan['nodes'] for graph, plan in zip(graphs, plans, strict=True)
        ])),
        'known_zone_edges': known, 'cross_zone_edges': cross, 'known_zone_cross_share': ratio(cross, known),
        'known_zones': sum(graph['known_zones'] for graph in graphs),
        'zones_without_external_edges': sum(len(graph['zones_without_external_edges']) for graph in graphs),
        'zones_without_known_cross_edges': sum(len(graph['zones_without_known_cross_edges']) for graph in graphs),
        'repeated_nodes': sum(row['repeated_nodes'] for row in context),
        'repeated_pairs': sum(row['repeated_pairs'] for row in context),
        'separated_repeated_pairs': {metric: sum(row['separated_repeated_pairs'][metric] for row in context)
                                     for metric in context[0]['separated_repeated_pairs']},
        'nonconstant_1hop_plans': sum(row['distinct_normalized_1hop'] > 1 for row in context),
        'nonconstant_2hop_plans': sum(row['distinct_normalized_2hop'] > 1 for row in context),
        'onehop_context_median_count': float(np.median([row['distinct_normalized_1hop'] for row in context])),
    }
    if key == 'prior':
        for field in ('edges_by_family', 'edges_by_rule', 'cross_zone_pairs', 'pairs_trimmed_by_degree_cap',
                      'isolated_nodes_by_zone'):
            counts = Counter()
            for graph in graphs:
                counts.update(graph[field])
            result[field] = dict(sorted(counts.items()))
    return result


def summarize(plans):
    groups = defaultdict(list)
    for plan in plans:
        groups[plan['sample_class']].append(plan)
    return {label: {key: combine(group, key) for key in ('prior', 'complete')}
            for label, group in [('all', plans), *sorted(groups.items())]}
