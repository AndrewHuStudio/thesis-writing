"""Finite 07-D experiment matrix and preregistered decision gates."""

from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean

from evaluation.candidate_selection import fused_priority, overlap_counts, selection_priorities, summarize_counts


MODELS = ('Frequency', 'MLP', 'GCN')
FUSION_QUARTERS = (1, 2, 3)
SELECTOR_MODELS = ('GCN', 'F50+GCN', 'F50+MLP')
SENSITIVITY_MODELS = (*MODELS, 'F50+GCN', 'F50+MLP')
OVERLAP_PAIRS = (*combinations(MODELS, 2), ('Frequency', 'F50+GCN'), ('GCN', 'F50+GCN'))
METRICS = ('recall', 'precision', 'unknown_share', 'node_coverage', 'without_prior_recall',
           'cross_zone_recall', 'hub_share', 'top_node_share')


def scores_for_plan(plan, logits):
    scores = dict(logits)
    for neural in ('GCN', 'MLP'):
        for quarters in FUSION_QUARTERS:
            scores[f'F{25 * quarters}+{neural}'] = fused_priority(logits['Frequency'], logits[neural], quarters)
    for name in SELECTOR_MODELS:
        for mode, score in selection_priorities(plan.pairs, scores[name], plan.nodes).items():
            scores[f'{name}/{mode}'] = score
    return scores


def seed_results(plans, predictions):
    cases = defaultdict(dict)
    sensitivity = {name: defaultdict(list) for name in SENSITIVITY_MODELS}
    overlaps = defaultdict(lambda: defaultdict(Counter))
    for plan in plans:
        scores = scores_for_plan(plan, predictions[plan.sample_id])
        weights = {}
        for name, score in scores.items():
            cases[name][plan.sample_id], weights[name] = plan.evaluate(score, 1.0)
        for name in SENSITIVITY_MODELS:
            for rate in (0.5, 2.0):
                sensitivity[name][str(rate)].append(plan.evaluate(scores[name], rate)[0])
        for left, right in OVERLAP_PAIRS:
            for category, counts in overlap_counts(plan.labels, weights[left], weights[right]).items():
                overlaps[f'{left}|{right}'][category].update(counts)

    def aggregate(counts):
        sources, classes = defaultdict(list), defaultdict(list)
        for plan in plans:
            row = counts[plan.sample_id]
            sources[plan.source].append(row)
            classes[plan.sample_class].append(row)
        return {
            'overall': summarize_counts(counts.values()),
            'by_sample': {key: summarize_counts([row]) for key, row in counts.items()},
            'by_class': {key: summarize_counts(rows) for key, rows in sorted(classes.items())},
            'by_source': {key: summarize_counts(rows) for key, rows in sorted(sources.items())},
            'without_source': {source: summarize_counts(row for other, rows in sources.items() if other != source
                                                         for row in rows) for source in sorted(sources)},
        }

    overlap_report = {}
    for name, parts in overlaps.items():
        union = sum(counter.total() for counter in parts.values())
        intersection = parts['intersection'].total()
        overlap_report[name] = {part: dict(counts) for part, counts in parts.items()} | {
            'intersection_total': intersection, 'union_total': union,
            'jaccard': intersection / union if union else None,
        }
    return {
        'cases': {name: aggregate(counts) for name, counts in cases.items()},
        'budget_sensitivity': {name: {rate: summarize_counts(rows) for rate, rows in budgets.items()}
                               for name, budgets in sensitivity.items()},
        'overlaps': overlap_report,
    }


def mean_metric(rows, key):
    values = [row[key] for row in rows]
    return mean(values) if values and None not in values else None


def means_for_case(seed_runs, name):
    rows = [run['cases'][name] for run in seed_runs.values()]
    return {
        'overall': {key: mean_metric([row['overall'] for row in rows], key) for key in METRICS},
        'by_class': {group: {key: mean_metric([row['by_class'][group] for row in rows], key) for key in METRICS}
                     for group in rows[0]['by_class']},
        'by_source': {source: {key: mean_metric([row['by_source'][source] for row in rows], key) for key in METRICS}
                      for source in rows[0]['by_source']},
    }


def delta_for(seed_runs, candidate, reference):
    def difference(left, right, key):
        return left[key] - right[key] if left[key] is not None and right[key] is not None else None

    seeds = list(seed_runs)
    cases = [(run['cases'][candidate], run['cases'][reference]) for run in seed_runs.values()]
    per_seed = {seed: {key: difference(left['overall'], right['overall'], key) for key in METRICS}
                for seed, (left, right) in zip(seeds, cases, strict=True)}
    without_source = {}
    for source in cases[0][0]['without_source']:
        values = [difference(left['without_source'][source], right['without_source'][source], 'recall')
                  for left, right in cases]
        without_source[source] = mean(values) if None not in values else None
    return {
        'candidate': candidate, 'reference': reference, 'per_seed': per_seed,
        'average': {key: mean_metric(list(per_seed.values()), key) for key in METRICS},
        'recall_without_each_source': without_source,
    }


def acceptance(delta, *, selector):
    eps = 1e-12
    average = delta['average']
    recall_seed = [row['recall'] for row in delta['per_seed'].values()]
    recall_loo = list(delta['recall_without_each_source'].values())

    def at_least(value, boundary):
        return value is not None and value >= boundary - eps

    def at_most(value, boundary):
        return value is not None and value <= boundary + eps

    guards = {
        'precision': at_least(average['precision'], -0.02),
        'unknown_share': at_most(average['unknown_share'], 0.02),
        'without_prior_recall': at_least(average['without_prior_recall'], 0.0),
    }
    if selector:
        guards.update(hub_share=at_most(average['hub_share'], 0.0),
                      top_node_share=at_most(average['top_node_share'], 0.0))
    stable_recall = (at_least(average['recall'], 0.02)
                     and all(value is not None and value > eps for value in recall_seed + recall_loo))
    stable_coverage = (selector and at_least(average['node_coverage'], 0.03)
                       and all(row['node_coverage'] is not None and row['node_coverage'] > eps
                               for row in delta['per_seed'].values())
                       and all(at_least(value, -0.01) for value in recall_seed + recall_loo + [average['recall']]))
    return {'guardrails': guards, 'recall_path': stable_recall, 'coverage_path': stable_coverage,
            'accepted': all(guards.values()) and (stable_recall or stable_coverage)}


def protocol_report(seed_runs):
    names = next(iter(seed_runs.values()))['cases']
    means = {name: means_for_case(seed_runs, name) for name in names}
    fusion = {}
    for quarters in FUSION_QUARTERS:
        percent = quarters * 25
        gcn, mlp = f'F{percent}+GCN', f'F{percent}+MLP'
        delta = delta_for(seed_runs, gcn, 'GCN')
        fusion[gcn] = {'against_independent_gcn': delta, 'decision': acceptance(delta, selector=False),
                       'against_matched_mlp': delta_for(seed_runs, gcn, mlp)}
    eligible = [name for name, row in fusion.items() if row['decision']['accepted']]
    chosen = max(eligible, key=lambda name: means[name]['overall']['recall'], default='GCN')
    selectors = {}
    for name in SELECTOR_MODELS:
        for mode in ('node', 'mixed'):
            label = f'{name}/{mode}'
            delta = delta_for(seed_runs, label, name)
            selectors[label] = {'against_same_global_ranking': delta, 'decision': acceptance(delta, selector=True)}
    passes = [f'{chosen}/{mode}' for mode in ('mixed', 'node')
              if f'{chosen}/{mode}' in selectors and selectors[f'{chosen}/{mode}']['decision']['accepted']]
    recommendation = max(passes, key=lambda name: means[name]['overall']['recall'], default=chosen)
    return {'means': means, 'fusion': fusion, 'selectors': selectors,
            'recommended_scoring': chosen, 'recommendation': recommendation}
