"""Recalculate all metrics from ordered out-of-fold arrays. No training imports or output edits."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import argparse
import hashlib
import json
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
E, ROOT = HERE.parent, HERE.parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.relation_metrics import rank_weights, expected_node_coverage
from evaluation.selection_metrics import threshold_metrics

SEEDS = (20261207, 20261208, 20261209)
BUDGETS = (1, 4, 8)
ARCHIVED = {
    "courtyard-corrected-v1": ("Frequency", "LocalMLP", "LocalGCN"),
    "functional-typed-residual-v1": ("MatchedMLP", "TypedGCN"),
    "semantic-encoding-62-28-v1": ("Onehot62MLP", "Onehot62GCN"),
    "query-path-convolution-v1": ("NoPathMLP", "PathMLP", "QueryPath"),
    "crossfit-soft-prior-v1": ("SoftMLP", "SoftGCN"),
}
CONTROLS = ("BaseMLP", "ContextMLP", "PairGCN", "Off", "NoTraffic")
DIFFS = [("PairGCN", m) for m in ("ContextMLP", "BaseMLP", "Off", "NoTraffic",
         "Frequency", "PathMLP", "QueryPath", "SoftMLP", "SoftGCN", "Onehot62GCN")]
DIFFS += [("ContextMLP", "BaseMLP"), ("BaseMLP", "Stage1"), ("QueryPath", "PathMLP"),
          ("PathMLP", "NoPathMLP"), ("SoftGCN", "SoftMLP"), ("TypedGCN", "MatchedMLP")]
BASE = E / "courtyard-corrected-v1/run01"
SOFT = E / "crossfit-soft-prior-v1/run01"


@lru_cache(None)
def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(path, obj, check):
    if check:
        assert read(path) == obj, path
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)


def record(y, s, ij, n, rate):
    budget = min(n*rate, len(s))
    w, above, boundary, slots = rank_weights(s, budget)
    tp, fp, unknown = [float(w[y == label].sum()) for label in (1, 0, -1)]
    covered = expected_node_coverage(ij, n, above, boundary, slots)
    assert abs(tp+fp+unknown-budget) < 1e-6
    return dict(tp=tp, fp=fp, unknown=unknown, covered=covered, budget=budget)


def pool(rows, rate):
    r = [x[str(rate)] for x in rows]
    tp, fp, unknown, n, budget = [sum(x[k] for x in r) for k in ("tp", "fp", "unknown", "covered", "budget")]
    return dict(recall=tp/sum(x["pos"] for x in rows), node_coverage=n/sum(x["n"] for x in rows),
                known_precision=tp/(tp+fp), unknown_share=unknown/budget, hits=tp, budget=budget)


def mean_dict(rows):
    return {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}


def summarize(rows, known, seeds):
    answer = {}
    for group in ("all", "large"):
        subset = [r for r in rows if group == "all" or r["n"] >= 100]
        by_seed = {}
        for seed in seeds:
            batch = [r for r in subset if r["seed"] == seed]
            assert len(batch) == (110 if group == "all" else 39)
            labels, scores = zip(*[known[seed, r["sid"]] for r in batch])
            by_seed[str(seed)] = {str(k): pool(batch, k) for k in BUDGETS}
            by_seed[str(seed)]["known"] = threshold_metrics(np.concatenate(labels), np.concatenate(scores))
        means = {k: mean_dict([r[k] for r in by_seed.values()]) for k in ("1", "4", "8", "known")}
        folds = {str(k): pool([r for r in subset if r["fold"] == k], 4)["recall"] for k in range(5)}
        answer[group] = dict(mean=means, seeds=by_seed, fold4N=folds)
    return answer


def paired(rows_a, rows_b, rate, large):
    def sources(rows):
        sums = defaultdict(lambda: np.zeros(4, dtype=np.float64))
        seeds = len({x["seed"] for x in rows})
        for r in rows:
            if large and r["n"] < 100:
                continue
            s = r[str(rate)]
            sums[r["source"]] += np.array([s["tp"], r["pos"], s["covered"], r["n"]])/seeds
        return sums
    a, b = sources(rows_a), sources(rows_b)
    assert a.keys() == b.keys()
    keys = sorted(a)
    x, y = [np.stack([v[g] for g in keys]) for v in (a, b)]
    assert np.allclose(x[:, 1::2], y[:, 1::2])
    indices = np.random.default_rng(20261207).integers(len(x), size=(2000, len(x)))
    answer = {"n_sources": len(x)}
    for col, key in [(0, "recall"), (2, "node_coverage")]:
        delta, denom = x[:, col]-y[:, col], x[:, col+1]
        sampled = delta[indices].sum(1) / denom[indices].sum(1)
        ci = np.quantile(sampled, [.025, .975]).tolist()
        answer[key] = dict(delta=float(delta.sum()/denom.sum()), ci95=ci,
                           groups_up=int((delta>1e-8).sum()), groups_down=int((delta < -1e-8).sum()))
    return answer


def replay(run, arm, groups, folds, reference):
    seeds = SEEDS[:1] if arm == "Stage1" else SEEDS
    rows, known, hashes = [], {}, {}
    for seed in seeds:
        for fold, sids in enumerate(folds):
            d = run/f"fold{fold}"
            if arm == "Stage1":
                file = d/"stage1/crossfit_scores.npz"
                assert sha(file) == read(d/"stage1/crossfit.json")["prediction_sha"]
            else:
                key = f"{arm}_{seed}"
                rec = read(d/"results.json")[key]
                file = d/(key+".npz")
                pt = d/rec.get("checkpoint", key+".pt")
                assert sha(file) == rec["prediction_sha"] and sha(pt) == rec["checkpoint_sha"], key
                hashes[f"{fold}/{key}"] = [rec["checkpoint_sha"], rec["prediction_sha"]]
                if rec["best_epoch"] is not None and arm not in ("Off", "NoTraffic"):
                    history = rec["history"]
                    assert len(history) == 15 and rec["best_epoch"] == 1+int(np.argmax(
                        [e["validation_budget"]["recall"] for e in history]))
            with np.load(file, allow_pickle=False) as data:
                if arm != "Stage1":
                    assert {k.rsplit("_", 1)[0] for k in data.files} == set(sids)
                for sid in sids:
                    ij = data[sid+"_pairs"]
                    if arm == "Stage1":
                        s = data[sid+"_logits"]
                        ref_ij, ids, y = reference[sid]
                        assert np.array_equal(ref_ij, ij)
                    else:
                        s, ids, y = [data[sid+"_"+k] for k in ("scores", "ids", "labels")]
                        if sid not in reference:
                            assert arm == "Frequency"
                            assert np.array_equal(ij, np.stack(np.triu_indices(len(ids), 1), axis=1))
                            assert set(np.unique(y)) <= {-1, 0, 1}
                            reference[sid] = ij, ids, y
                        assert all(np.array_equal(x, z) for x, z in zip(reference[sid], (ij, ids, y)))
                    assert len(s) == len(ij) == len(y) and np.isfinite(s).all()
                    known[seed, sid] = y[y >= 0], s[y >= 0]
                    row = dict(seed=seed, fold=fold, sid=sid, source=groups[sid],
                               n=len(ids), pos=int((y==1).sum()))
                    row.update({str(k): record(y, s, ij, len(ids), k) for k in BUDGETS})
                    rows.append(row)
    return summarize(rows, known, seeds), rows, hashes


def compare_old(d, arm, m):
    published = read(d/"summary.json")["models"][arm]
    diffs = []
    for k in BUDGETS:
        original = published[f"global_{k}N"]
        for group in ("all", "large"):
            ref = original if group == "all" else original["large_ge100"]
            for key in ("recall", "node_coverage", "known_precision", "unknown_share"):
                if d.name == "courtyard-corrected-v1" and group == "large" and key in ("known_precision", "unknown_share"):
                    # This archive only tabulated large-plan recall and coverage. Rebuild the
                    # other two reference values from its own by-plan allocation receipts.
                    values = []
                    for seed in SEEDS:
                        subset = [r for r in read(d/"summary.json")["rows"] if r["model"] == arm
                                  and r["seed"] == seed and r["n"] >= 100 and r["k"] == k
                                  and r["strategy"] == "global"]
                        assert len(subset) == 39
                        tp, fp, u, budget = [sum(r[q] for r in subset) for q in ("hits", "fp", "unknown", "budget")]
                        values.append(tp/(tp+fp) if key == "known_precision" else u/budget)
                    expected = np.mean(values)
                else:
                    expected = ref["micro" if key == "recall" else key]["mean"]
                diffs.append(abs(m[group]["mean"][str(k)][key]-expected))
    for key, value in m["all"]["mean"]["known"].items():
        diffs.append(abs(value-published["known_threshold"][key]["mean"]))
    assert max(diffs) < 1e-10, (arm, max(diffs))
    return max(diffs)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--old-only", action="store_true")
    p.add_argument("--run", default="run01")
    args = p.parse_args()
    run = (HERE / args.run).resolve()
    assert run.parent == HERE
    folds = read(BASE/"manifest.json")["outer_folds"]
    groups = {i: g for g, ids in read(ROOT/"datasets/splits.json")["source_groups"].items() for i in ids}
    ref, models, rows, hashes, diffs = {}, {}, {}, {}, {}
    files = [(E/d/"run01", arm) for d, arms in ARCHIVED.items() for arm in arms]
    files.append((SOFT, "Stage1"))
    if not args.old_only:
        assert read(run/"complete.json")["fits"] == 45
        files.extend((run, arm) for arm in CONTROLS)
    for d, arm in files:
        m, r, h = replay(d, arm, groups, folds, ref)
        models[arm], rows[arm], hashes[arm] = m, r, h
        if d != run and arm != "Stage1":
            diffs[arm] = compare_old(d.parent, arm, m)
        print(arm, [round(m["all"]["mean"][str(k)]["recall"]*100, 4) for k in BUDGETS], flush=True)
    assert len(ref) == 110 and len({groups[i] for i in ref}) == 105
    counts = {}
    for group in ("all", "large"):
        subset = [v for v in ref.values() if group == "all" or len(v[1]) >= 100]
        y = np.concatenate([v[2] for v in subset])
        counts[group] = dict(rooms=sum(len(v[1]) for v in subset), candidates=len(y),
                             positive=int((y==1).sum()), negative=int((y==0).sum()), unknown=int((y<0).sum()))
    assert counts["all"] == read(BASE/"manifest.json")["counts"]
    if args.old_only:
        return
    paired_results = {a+"-"+b: {g: {str(k): paired(rows[a], rows[b], k, g=="large") for k in BUDGETS}
                                for g in ("all", "large")} for a, b in DIFFS}
    save(run/"metrics.json", dict(models=models, counts=counts, paired=paired_results,
                                  old_max_errors=diffs, hashes=hashes), args.check)
    save(run/"by_plan.json", rows, args.check)


if __name__ == "__main__":
    main()
