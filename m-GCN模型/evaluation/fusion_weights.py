"""Fit the three preregistered 08-B weighting rules on inner predictions."""

from dataclasses import dataclass
from itertools import product

import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax

from evaluation.candidate_selection import midrank_priority
from evaluation.relation_metrics import rank_weights


STATES = ('missing', 'same_zone', 'cross_zone')
SCALE = 1000
STRENGTH = 0.01
EPS = 1e-6


@dataclass(frozen=True)
class RankedPlan:
    ranks: np.ndarray
    states: np.ndarray
    labels: np.ndarray
    budget: int


def make_ranked(scores, states, labels, nodes):
    ranks = np.column_stack([midrank_priority(logits) for logits in scores])
    if len(labels) == 1:
        ranks.fill(1)
    return RankedPlan(ranks, states, labels, min(nodes, len(labels)))


def quantize(weights):
    scaled = np.asarray(weights, dtype=float) * SCALE
    integers = np.floor(scaled).astype(np.int64)
    missing = SCALE - int(integers.sum())
    order = np.argsort(-(scaled - integers), kind='stable')
    integers[order[:missing]] += 1
    return integers


def fuse(plan, weights):
    if weights.ndim == 1:
        return plan.ranks @ weights
    return np.einsum('ij,ij->i', plan.ranks, weights[plan.states])


def _counts(labels, selected):
    return np.bincount(labels + 1, weights=selected, minlength=3)


def _objective(counts):
    unknown, negative, positive = counts
    precision = positive / (positive + negative) if positive + negative else 0.0
    return positive, precision, -unknown


def budget_objective(plans, weights):
    total = np.zeros(3)
    for plan in plans:
        selected, *_ = rank_weights(fuse(plan, weights), plan.budget)
        total += _counts(plan.labels, selected)
    return _objective(total)


def fit_constant(plans):
    grid = [np.array([f, m, 4 - f - m]) * 250 for f in range(4, -1, -1) for m in range(4 - f, -1, -1)]
    return max(grid, key=lambda weights: budget_objective(plans, weights))


def fit_rule(plans, constant):
    # The dominant expert is judged on exactly its original per-graph budget.
    masses = np.zeros((3, 3, 3))
    for plan in plans:
        for expert in range(3):
            selected, *_ = rank_weights(plan.ranks[:, expert], plan.budget)
            for state in (1, 2):
                mask = plan.states == state
                masses[state, expert] += _counts(plan.labels[mask], selected[mask])
    dominant = [max(range(3), key=lambda expert: _objective(masses[state, expert])[:2]) for state in (1, 2)]
    isolated = np.eye(3)[dominant]
    best = None
    # Prefer the smaller same-zone, then cross-zone boost if the protocol objectives tie.
    for same, cross in product(range(5), repeat=2):
        mixing = np.array([same, cross])[:, None] / 4
        conditional = constant[None] / SCALE * (1 - mixing) + isolated * mixing
        weights = np.vstack([constant, *(quantize(row) for row in conditional)])
        objective = budget_objective(plans, weights)
        if best is None or objective > best[0]:
            best = objective, weights, [same / 4, cross / 4]
    return best[1], {'dominant_indices': dominant, 'boost': best[2]}


def _state_gate(features, labels, bias):
    def loss(delta):
        weights = softmax(bias + delta)
        predicted = EPS + (1 - 2 * EPS) * (features @ weights)
        objective = -np.mean(labels * np.log(predicted) + (1 - labels) * np.log1p(-predicted))
        slope = (1 - 2 * EPS) * (predicted - labels) / (predicted * (1 - predicted))
        w_grad = (slope @ features) / len(labels)
        grad = weights * (w_grad - weights @ w_grad)
        return objective + STRENGTH * np.mean(delta ** 2), grad + (2 * STRENGTH / len(delta)) * delta

    result = minimize(loss, np.zeros(3), method='L-BFGS-B', jac=True, options={'ftol': 1e-12, 'maxiter': 500})
    if not result.success or not np.isfinite(result.fun):
        raise ValueError(f'Conditional gate optimization failed: {result.message}')
    return quantize(softmax(bias + result.x)), {'objective': float(result.fun), 'iterations': int(result.nit),
                                                'delta': result.x.tolist()}


def fit_gate(plans, constant):
    bias = np.log(constant / SCALE + 0.001)
    weights = [constant]
    states = {}
    for state in (1, 2):
        features, labels = [], []
        for plan in plans:
            valid = (plan.states == state) & (plan.labels >= 0)
            denominator = max(2, 2 * (len(plan.labels) - 1))
            features.append(plan.ranks[valid] / denominator)
            labels.append(plan.labels[valid])
        x, y = np.concatenate(features), np.concatenate(labels)
        known = {'negative': int((y == 0).sum()), 'positive': int((y == 1).sum())}
        if not all(known.values()):
            weights.append(constant)
            states[STATES[state]] = known | {'fallback': True}
            continue
        learned, record = _state_gate(x, y, bias)
        weights.append(learned)
        states[STATES[state]] = known | record
    return np.stack(weights), states
