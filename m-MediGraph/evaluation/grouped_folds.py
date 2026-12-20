"""Propose a balanced five-fold source partition for the development set."""

from collections import defaultdict
import random

import numpy as np


CLASSES = ('A', 'B', 'C')
FOLDS = 5
ASSIGNMENT_DRAWS = 256


def _summary(groups):
    return {
        'source_groups': sorted(groups),
        'sample_ids': sorted(plan.sample_id for plans in groups.values() for plan in plans),
        'classes': {name: {
            'plans': len(rows), 'positive': sum(len(p.positive_pairs) for p in rows),
            'negative': sum(len(p.negative_pairs) for p in rows),
            'sources': len({source for source, plans in groups.items() if any(p.sample_class == name for p in plans)}),
            'sources_with_both_labels': sum(
                any(p.sample_class == name and p.positive_pairs and p.negative_pairs for p in plans)
                for plans in groups.values()),
        } for name in CLASSES
            if (rows := [p for plans in groups.values() for p in plans if p.sample_class == name])},
        'largest_negative_source_share': (
            max((sum(len(p.negative_pairs) for p in plans) for plans in groups.values()), default=0)
            / max(1, sum(len(p.negative_pairs) for plans in groups.values() for p in plans))),
    }


def propose_folds(plans, source_group, seed):
    groups = defaultdict(list)
    for plan in plans:
        groups[source_group(plan.sample_id)].append(plan)
    names = sorted(groups)
    parts = [_summary({source: groups[source]})['classes'] for source in names]
    columns = ('plans', 'positive', 'negative', 'sources_with_both_labels')
    vectors = np.array([[1] + [part.get(label, {}).get(key, 0) for label in CLASSES for key in columns]
                        for part in parts], dtype=float)
    eligibility = [1 + len(columns) * i + columns.index('sources_with_both_labels') for i in range(len(CLASSES))]
    scale = np.maximum(1, vectors.sum(axis=0) / FOLDS)
    rng = random.Random(seed)
    best = None
    # The assignment only sees aggregate supervision counts by source and class.
    # Each source is atomic, so repeat floors cannot cross an evaluation boundary.
    for _ in range(ASSIGNMENT_DRAWS):
        order = list(range(len(names)))
        priority = np.square(vectors / scale).sum(axis=1)
        order.sort(key=lambda i: -priority[i] * rng.uniform(0.65, 1.35))
        piles = [[] for _ in range(FOLDS)]
        loads = np.zeros((FOLDS, len(scale)))
        for i in order:
            delta = (2 * (loads - scale) / scale) @ (vectors[i] / scale)
            fold = int(np.argmin(delta))
            piles[fold].append(names[i])
            loads[fold] += vectors[i]
        if (loads[:, eligibility] == 0).any():
            continue
        score = float(np.square(loads / scale - 1).sum())
        if best is None or score < best[0]:
            best = score, piles
    if best is None:
        raise ValueError('No five-fold assignment supported all three classes')
    outer = []
    for i, held_sources in enumerate(best[1], start=1):
        val = {source: groups[source] for source in held_sources}
        train = {source: groups[source] for source in names if source not in val}
        if train.keys() & val.keys() or train.keys() | val.keys() != set(names):
            raise ValueError(f'Fold {i}: source groups overlap or do not cover the development set')
        outer.append({'fold': i, 'assessment': _summary(val), 'development': _summary(train)})
    assigned = [source for row in outer for source in row['assessment']['source_groups']]
    if sorted(assigned) != names:
        raise ValueError('Each development source must occur exactly once on the assessment side')
    return {'seed': seed, 'assignment_draws': ASSIGNMENT_DRAWS, 'balance_objective': best[0],
            'pool': _summary(groups), 'folds': outer}
