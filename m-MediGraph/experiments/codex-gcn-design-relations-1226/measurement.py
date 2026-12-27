"""Recompute from full archives, with paired source sampling and no test selection."""
from collections import Counter
import math

from fit_study import PILOT, NEURAL, SHARED, SEEDS, read, sha
import design_graph as dg
from design_graph import BASE, np
from evidence import put
from evaluate import record, pool, paired, rank_weights, mean_dict

RATES = (1, 4, 8)
ARMS = ("Frequency", "GroupDemand", *NEURAL, *SHARED)
COMPARISONS = [("TypedGCN", a) for a in ("MatchedMLP", "Off", "Permuted", "OriginalGCN",
                                         "GroupDemand", "Frequency")]
COMPARISONS.extend([("MatchedMLP", "InventoryMLP"), ("OriginalGCN", "MatchedMLP"),
                    ("GroupDemand", "Frequency")])
SIZES = (("all", 0), ("large", 100))


def positive_endpoints(y, score, ij, n, budget):
    """Analytic expectation under a uniform boundary sample without replacement."""
    _, above, boundary, slots = rank_weights(score, budget)
    hit = np.bincount(ij[above & (y == 1)].ravel(), minlength=n) > 0
    d = np.bincount(ij[boundary & (y == 1)].ravel(), minlength=n)
    tied = int(boundary.sum())
    total = math.comb(tied, slots)
    return float(hit.sum()) + sum(q * (1 - math.comb(tied - int(v), slots)/total)
                                  for v, q in Counter(d[~hit]).items() if v)


def detail(y, score, ij, n, rate):
    assert len(y) == len(score) == n*(n-1)//2 and np.isfinite(score).all()
    rec = record(y, score, ij, n, rate)
    rec["correct_nodes"] = positive_endpoints(y, score, ij, n, rec["budget"])
    return rec


def summary(rows):
    def totals(r, rate):
        m = pool(r, rate)
        m["correct_coverage"] = sum(x[str(rate)]["correct_nodes"] for x in r)/sum(x["endpoints"] for x in r)
        return m

    result = {}
    for scope, size in SIZES:
        rr = [x for x in rows if x["n"] >= size]
        seeds = sorted({x["seed"] for x in rr})
        byseed = {str(s): {str(k): totals([x for x in rr if x["seed"] == s], k)
                           for k in RATES} for s in seeds}
        means = {str(k): mean_dict([v[str(k)] for v in byseed.values()]) for k in RATES}
        byfold = {str(k): totals([x for x in rr if x["fold"] == k], 4)["recall"]
                  for k in sorted({x["fold"] for x in rr})}
        result[scope] = dict(mean=means, seeds=byseed, fold4N=byfold)
    return result


def check_artifact(out, k, arm, seed):
    folder = out/f"fold{k}"
    key = arm if arm == "Frequency" else f"{arm}_{seed}"
    key_fit = f"TypedGCN_{seed}" if arm in SHARED else key
    receipt = read(folder/(key_fit+".json"))
    artifact = receipt["exports"][key]
    assert sha(folder/artifact["weights"]) == artifact["weights_hash"]
    assert artifact["weights"] == key_fit + ".pt"
    assert sha(folder/(key+".npz")) == artifact["scores_hash"]
    if arm != "Frequency":
        values = [v["validation_budget"]["recall"] for v in receipt["history"]]
        assert len(values) == 15 and receipt["epoch"] == 1+int(np.argmax(values))
    return folder/(key+".npz"), artifact


def collect(out, arms, folds, seeds):
    cases = read(out/"audit/by_plan.json")
    results = {arm: [] for arm in arms}
    shifts = []
    checks = []
    for k in folds:
        sids = read(out/f"audit/fold{k}.json")["sets"]["test"]
        with np.load(BASE/f"fold{k}/Frequency_{SEEDS[0]}.npz", allow_pickle=False) as frozen:
            ref = {s: tuple(frozen[s+"_"+name] for name in ("pairs", "labels")) for s in sids}
        for seed in seeds:
            # Deterministic arms are not independent seed runs. Replicate only for pairing.
            scores = {}
            for arm in arms:
                if arm == "GroupDemand":
                    path = out/"audit/GroupDemand.npz"
                else:
                    path, proof = check_artifact(out, k, arm, seed)
                    if arm != "Frequency" or seed == seeds[0]:
                        checks.append(proof)
                with np.load(path, allow_pickle=False) as z:
                    scores[arm] = {s: z[s] for s in sids}
            for sid in sids:
                info = cases[sid]
                n, ij, y = info["n"], *ref[sid]
                assert info["fold"] == k and len(y) == info["oracle"]["pairs"]
                row = dict(sid=sid, source=info["source"], n=n, fold=k, seed=seed,
                           pos=int((y == 1).sum()), endpoints=len(np.unique(ij[y == 1])))
                for arm in arms:
                    stats = {str(rate): detail(y, scores[arm][sid], ij, n, rate) for rate in RATES}
                    assert all(stats[str(r)]["tp"] <= info["oracle"][f"hits{r}"] + 1e-6 for r in RATES)
                    results[arm].append(dict(**row, **stats))
                if "TypedGCN" in arms:
                    budget = min(4*n, len(y))
                    a = scores["TypedGCN"][sid]
                    w = rank_weights(a, budget)[0]
                    for other in ("Off", "Permuted", "MatchedMLP"):
                        b = scores[other][sid]
                        diff = w - rank_weights(b, budget)[0]
                        delta = diff[y == 1]
                        shifts.append(dict(**row, against=other, budget=budget,
                            gained=float(delta.clip(min=0).sum()), lost=float(-delta.clip(max=0).sum()),
                            swapped=float(diff.clip(min=0).sum()), abs_logit=float(np.abs(a-b).sum()),
                            pairs=len(y)))
    assert all(len(v) == 22*len(folds)*len(seeds) for v in results.values())
    return results, shifts, dict(max_roundoff=max(c["max_spread"] for c in checks),
                                 reverse_checks=sum(c["reverse_and_unlabeled"] for c in checks))


def decision(models):
    t = models["TypedGCN"]["all"]
    margins = {}
    for arm in ("MatchedMLP", "Off", "Permuted"):
        a = models[arm]["all"]
        margins[arm] = dict(seed=[r["4"]["recall"]-a["seeds"][k]["4"]["recall"] for k, r in t["seeds"].items()],
                            fold=[r-a["fold4N"][k] for k, r in t["fold4N"].items()],
                            pooled=t["mean"]["4"]["recall"]-a["mean"]["4"]["recall"])
    expand = (all(min(margins[a][d]) > 0 for a in ("MatchedMLP", "Off") for d in ("seed", "fold"))
              and margins["Permuted"]["pooled"] > 0)
    return dict(margins=margins, expand=expand)


def exchange(shifts):
    summary = {}
    for scope, size in SIZES:
        summary[scope] = {}
        for a in sorted({r["against"] for r in shifts}):
            rows = [r for r in shifts if r["against"] == a and r["n"] >= size]
            seeds = len({r["seed"] for r in rows})
            counts = {k: sum(r[k] for r in rows)/seeds for k in ("gained", "lost", "swapped", "budget",
                                                                  "abs_logit", "pairs")}
            summary[scope][a] = dict(**counts, swapped_fraction=counts["swapped"]/counts["budget"],
                                     mean_abs_logit=counts["abs_logit"]/counts["pairs"])
    return summary


def measure(out, stage, check=False):
    pilot = stage == "pilot"
    baseline = stage == "baseline"
    assert stage in ("pilot", "full", "baseline")
    folds = PILOT if pilot else tuple(range(5))
    seeds = SEEDS[:2] if pilot else SEEDS[:1] if baseline else SEEDS
    arms = ARMS[:2] if baseline else ARMS
    rows, shifts, checks = collect(out, arms, folds, seeds)
    models = {k: summary(v) for k, v in rows.items()}
    intervals = {a+"-"+b: {scope: {str(k): paired(rows[a], rows[b], k, scope == "large")
                                 for k in RATES} for scope, _ in SIZES}
                 for a, b in COMPARISONS if a in rows and b in rows}
    counts = {}
    for label, size in SIZES:
        subset = [r for r in rows["Frequency"] if r["seed"] == seeds[0] and r["n"] >= size]
        counts[label] = dict(plans=len(subset), sources=len({x["source"] for x in subset}),
            **{j: sum(x[j] for x in subset) for j in ("n", "pos", "endpoints")},
            pairs=sum(r["n"]*(r["n"]-1)//2 for r in subset))
    result = dict(models=models, paired=intervals, swaps=exchange(shifts), counts=counts,
                  folds=list(folds), seeds=list(seeds), checks=checks, stage=stage,
                  deterministic=["Frequency", "GroupDemand"], exploratory=True)
    if pilot:
        result["decision"] = decision(models)
    put(out/f"{stage}-by-plan.json", dict(rows=rows, swaps=shifts), check)
    put(out/f"{stage}-results.json", result, check)
    print(stage, counts, flush=True)
    for a, v in models.items():
        print(a, [round(100*v[scope]["mean"]["4"]["recall"], 4) for scope, _ in SIZES], flush=True)
    if pilot:
        print(result["decision"], flush=True)
    return result
