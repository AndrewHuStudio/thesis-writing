"""A post-hoc exchangeability bound and a separate, train-only demand comparator.

Demand means *recorded* positive counts for an unordered pair of inventory uses.
It need not equal actual demand. No unreviewed pair is a negative example.
"""
from collections import defaultdict

import numpy as np


def _partition(row, field):
    """Construct orbits of unordered pairs under within-class permutations."""
    n = int(row["n"])
    ij = np.asarray(row["ij"])
    if ij.shape != (n * (n - 1) // 2, 2) or ij.dtype.kind not in "iu":
        raise ValueError("All unordered pairs required")
    i, j = np.sort(ij.astype(np.int64, copy=False), axis=1).T
    if np.any((i < 0) | (j >= n) | (i == j)) or len(np.unique(i*n+j)) != len(i):
        raise ValueError("Invalid or duplicate pair")
    keys, code = np.unique(row[field], return_inverse=True)
    if code.shape != (n,):
        raise ValueError("One class required per node")
    a, b = code[i], code[j]
    k = len(keys)
    pairs, cls, sizes = np.unique(np.minimum(a, b)*k + np.maximum(a, b),
                                 return_inverse=True, return_counts=True)
    names = list(zip(keys[pairs//k].tolist(), keys[pairs % k].tolist()))
    return names, cls, sizes


def _counts(row, cls, sizes):
    y = np.asarray(row["y"])
    if y.shape != cls.shape or not np.isin(y, [-1, 0, 1]).all():
        raise ValueError("Expected the frozen label domain")
    pos = np.bincount(cls[y == 1], minlength=len(sizes))
    neg = np.bincount(cls[y == 0], minlength=len(sizes))
    return pos, neg, sizes - pos - neg


def _weights(scores, budget):
    # NumPy-only counterpart of evaluation.relation_metrics.rank_weights.
    if budget == 0:
        return np.zeros_like(scores, dtype=float)
    cutoff = np.partition(scores, -budget)[-budget]
    high, tied = scores > cutoff, scores == cutoff
    return high.astype(float) + tied * ((budget - high.sum()) / tied.sum())


def oracle(row):
    """Counts for summation, evaluated only after an unlabeled partition is fixed.

    An invariant scorer must assign one marginal selection probability per orbit.
    With p positives in c candidates this earns p/c expected hits per slot.
    Taking the highest densities first maximizes expected hits at fixed budget.
    This uses evaluation truth and must never become a model or a ranking input.
    """
    n = int(row["n"])
    _, cls, sizes = _partition(row, "twin")
    pos, neg, unknown = _counts(row, cls, sizes)
    node_sizes = np.unique(row["twin"], return_counts=True)[1]
    result = dict(n=n, twins=int(node_sizes[node_sizes > 1].sum()), pairs=len(cls),
                  classes=len(sizes), positive=int(pos.sum()),
                  singleton_positive=int(pos[sizes == 1].sum()),
                  repeated_positive=int(pos[sizes > 1].sum()),
                  mixed_negative_positive=int(pos[neg > 0].sum()),
                  mixed_unknown_positive=int(pos[unknown > 0].sum()),
                  all_positive_class_hits=int(pos[pos == sizes].sum()),
                  positive_classes=int((pos > 0).sum()))
    density = (pos / sizes)[cls]
    for rate in (1, 4, 8):
        budget = min(rate*n, len(cls))
        w = _weights(density, budget)
        result[f"budget{rate}"] = budget
        result[f"hits{rate}"] = float(w[np.asarray(row["y"]) == 1].sum())
    return result


def fit(train_rows):
    """Estimate observed incidence per sqrt(stock opportunities), as in organization.observe.

    Each source receives one vote per available use pair after averaging its plans.
    The numerator is the number documented on that plan, possibly zero, and the
    exposure comes from inventory alone. No binary supervision or imputation.
    """
    by = defaultdict(lambda: defaultdict(list))
    sources, plans = set(), set()
    for row in train_rows:
        if row["sid"] in plans:
            raise ValueError("Duplicate training plan")
        plans.add(row["sid"])
        sources.add(row["source"])
        keys, cls, sizes = _partition(row, "types")
        pos, _, _ = _counts(row, cls, sizes)
        for key, rate in zip(keys, pos / np.sqrt(sizes), strict=True):
            by[key][row["source"]].append(rate)
    if not sources:
        raise ValueError("No training sources")
    estimates = {}
    for key, per in by.items():
        values = np.array([np.mean(per[s]) for s in sorted(per)])
        estimates[key] = (float(values.mean()), len(values), int((values > 0).sum()))
    return dict(sources=sources, plans=plans, estimates=estimates)


def predict(model, row):
    """Return per-candidate ranking scores and serializable use-pair proposals.

    Zero for an unsupported use pair means no positive support, never exclusion.
    The score is the proposed count spread equally over all alternatives.
    """
    if "y" in row:
        raise ValueError("Demand prediction requires an unlabeled inventory")
    if row["source"] in model["sources"] or row["sid"] in model["plans"]:
        raise ValueError("Recipient overlaps training sources or plans")
    keys, cls, sizes = _partition(row, "types")
    scores, groups = np.zeros(len(keys)), []
    for i, (key, size) in enumerate(zip(keys, sizes, strict=True)):
        rate, sources, support = model["estimates"].get(key, (0., 0, 0))
        scores[i] = min(1., rate / np.sqrt(size))
        groups.append(dict(types=list(key), opportunities=int(size), count=float(scores[i]*size),
                           sources=sources, positive_sources=support))
    return scores[cls], dict(sid=row["sid"], groups=groups)


def evaluate(row, demand):
    """Group-level counts only. K equals the number of uses, capped by available groups.

    group_hits / observed_groups is recall of groups with >=1 documented positive.
    mass_hits / positive is their covered recorded volume. Neither is instance recall.
    A group with no recorded positive is unresolved unless all pairs are reviewed.
    abs_error_resolved compares the recorded count where presence/absence is known,
    while abs_error_complete restricts count error to completely reviewed groups.
    """
    keys, cls, sizes = _partition(row, "types")
    groups = demand["groups"]
    if (row["sid"] != demand["sid"] or [tuple(g["types"]) for g in groups] != keys
            or not np.array_equal([g["opportunities"] for g in groups], sizes)):
        raise ValueError("Demand did not match inventory")
    count = np.array([g["count"] for g in groups], float)
    if not np.isfinite(count).all() or np.any((count < 0) | (count > sizes)):
        raise ValueError("Invalid proposed counts")
    budget = min(len(keys), len(set(row["types"])))
    w = _weights(count, budget)
    supported = np.array([g["positive_sources"] > 0 for g in groups], bool)
    pos, _, unknown = _counts(row, cls, sizes)
    observed = pos > 0
    complete = unknown == 0
    resolved = observed | complete
    error = abs(count - pos)
    return dict(groups=len(keys), observed_groups=int(observed.sum()),
                reviewed_zero_groups=int((complete & ~observed).sum()),
                unresolved_groups=int((~resolved).sum()), positive=int(pos.sum()),
                predicted_count=float(count.sum()), resolved_groups=int(resolved.sum()),
                abs_error_resolved=float(error[resolved].sum()),
                complete_groups=int(complete.sum()), abs_error_complete=float(error[complete].sum()),
                group_budget=budget, group_hits=float(w[observed].sum()), mass_hits=float(w @ pos),
                supported_groups=int(supported.sum()), supported_positive=int(pos[supported].sum()))
