"""Training-only estimates. Holdout diagnostics never change the deployed table."""

from collections import Counter, defaultdict
from itertools import combinations
from math import log
from statistics import mean, median

from experiments.layout11.survey import BINS, quantiles

MEASURES = ("area", "front", "depth", "aspect", "fill", "perimeter", "entry_dist",
            "lobby_dist", "entry_hops", "lobby_hops", "patch_dist", "semi_open", "open")


def training(rows, groups):
    split = {row["id"]: row["split"] for row in rows}
    if len(split) != len(rows):
        raise ValueError("duplicate plan")
    if Counter(i for ids in groups.values() for i in ids) != Counter(split.keys()):
        raise ValueError("missing or duplicate source assignment")
    if any(len({split[k] for k in ids}) != 1 for ids in groups.values()):
        raise ValueError("source group crosses partitions")
    return [row for row in rows if row["split"] == "train"]


def groups(row):
    values = defaultdict(list)
    for node in row["objects"]:
        if node["eligible"]:
            for tag in node["tags"]:
                values[tag].append(node)
    return values


def by_kind(rows):
    """One median per plan before pooling. Prevalences use within-plan proportions."""
    pooled = defaultdict(list)
    for row in rows:
        for kind, group in groups(row).items():
            pooled[kind].append((row["id"], group))
    result = {}
    for kind, records in sorted(pooled.items()):
        medians = defaultdict(list)
        n = Counter()
        for _, nodes in records:
            for key in MEASURES:
                data = [node[key] for node in nodes if node.get(key) is not None]
                if data:
                    statistic = mean if key in {"perimeter", "semi_open", "open"} else median
                    medians[key].append(statistic(data))
                    n[key] += len(data)
        values = {key: quantiles(medians[key]) for key in MEASURES}
        result[kind] = {
            "n": n["area"], "plans": len(records),
            "support": {key: [n[key], len(medians[key])] for key in MEASURES},
            **{key: qs[1] if qs else None for key, qs in values.items()},
            "quartiles": values, "ids": [r[0] for r in records],
        }
    return result


def links(rows, edge):
    """Recorded links per co-observed pair of distinct types. No inference of no-link labels."""
    support = Counter()
    marked = Counter()
    for row in rows:
        support.update(combinations(sorted(row["kinds"]), 2))
        marked.update({tuple(sorted((a, b))) for a, b in row["pairs"][edge] if a != b})
    rates, counts = defaultdict(dict), defaultdict(dict)
    for (a, b), count in sorted(support.items()):
        counts[a][b] = counts[b][a] = count
        rates[a][b] = rates[b][a] = round(marked[(a, b)] / count, 6)
    return dict(rates), dict(counts)


def arrivals(rows):
    by_role = defaultdict(list)
    for row in rows:
        for e in row["entrances"]:
            by_role[e["role"]].append((row["id"], e))
    result = {}
    for role, gates in sorted(by_role.items()):
        n = len(gates)
        first = Counter(e["first"] for _, e in gates)
        near = Counter(k for _, e in gates for k in e["within_two"])
        ids = sorted({k for k, _ in gates})
        result[role] = {
            "n": n, "plans": len(ids), "ids": ids,
            "first": {k: round(v/n, 6) for k, v in sorted(first.items())},
            "near": {k: round(v/n, 6) for k, v in sorted(near.items())},
            "gap_gt_0.1u": sum(e["gap_u"] > 0.1 for _, e in gates),
        }
    return result


def structure(rows):
    result = {}
    for band in BINS:
        pool = [r for r in rows if r["size"] == band and r["main_share"] >= 0.9]
        kinds = Counter(kind for row in pool for kind in row["kinds"])
        result[band] = {
            "plans": len(pool), "ids": [r["id"] for r in pool],
            "features": {k: quantiles([r[k] for r in pool]) for k in
                         ("public_area", "lobby", "waiting", "branches", "cycles", "hull_fill", "courts")},
            "presence": {kind: round(n / len(pool), 5) for kind, n in sorted(kinds.items())},
        }
    return result


def fit(rows, source_groups, split_hash):
    train = training(rows, source_groups)
    rates, support = links(train, "access")
    return {
        "version": "12-A.1", "split_sha256": split_hash, "ids": sorted(r["id"] for r in train),
        "rooms": by_kind(train), "links": rates, "link_support": support, "arrival": arrivals(train),
        "sizes": structure(train),
    }


def evaluate(data, rows):
    """Compare the same held-out plan/type observations to one common and one conditional estimate."""
    checks = {}
    for part in ("val", "test"):
        checks[part] = {}
        selected = [r for r in rows if r["split"] == part]
        for key in ("area", "aspect"):
            evidence = []
            for row in selected:
                for kind, group in groups(row).items():
                    if kind in {"waiting", "lobby"}:
                        continue
                    values = [item[key] for item in group if item[key] is not None]
                    if not values:
                        continue
                    estimate = data["rooms"].get(kind)
                    informed = bool(estimate and estimate["support"][key][1] >= 5)
                    pred = estimate[key] if informed else 1.0
                    actual = median(values)
                    evidence.append({
                        "id": row["id"], "kind": kind, "n": len(values), "informed": informed,
                        "actual": actual, "estimate": pred, "baseline": abs(log(actual)),
                        "error": abs(log(actual/pred)),
                    })
            checks[part][key] = {
                "n": len(evidence), "plans": len({e["id"] for e in evidence}),
                "fallback": sum(not e["informed"] for e in evidence),
                "constant_1": round(mean(e["baseline"] for e in evidence), 6),
                "by_kind": round(mean(e["error"] for e in evidence), 6),
                "rows": evidence,
            }
    return checks
