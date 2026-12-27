"""Post-fit diagnostics only. No labels used to form equivalence classes or scores."""
from collections import Counter
from contextlib import ExitStack
import numpy as np
import torch

import baseline_replay as old
from inputs import HERE, SEEDS, read, write, score_candidate_chunks
from pair_model import PairNet, attach
from evaluation.relation_metrics import rank_weights

RUN = HERE/"run01"
NEW = ("BaseMLP", "ContextMLP", "PairGCN", "Off", "NoTraffic")
PATH = ("QueryPath", "PathMLP")
COMPARE = [("PairGCN", "Off"), ("PairGCN", "ContextMLP"), ("PairGCN", "NoTraffic"),
           ("PairGCN", "Stage1"), ("BaseMLP", "Stage1"), ("QueryPath", "PathMLP")]


def row_id(array):
    flat = np.ascontiguousarray(array).reshape(len(array), -1)
    code = flat.view(np.dtype((np.void, flat.shape[1] * flat.dtype.itemsize))).ravel()
    return np.unique(code, return_inverse=True)[1].ravel()


def twins(x, field, bits):
    # Sufficient condition: swapping the two rooms preserves *every* input to the new model.
    n = len(x)
    a = field.links.numpy().transpose(1, 2, 0)
    all_features = np.concatenate([bits, a, a.transpose(1, 0, 2), field.logits.numpy()[:, :, None]], 2)
    edge = row_id(all_features.reshape(n*n, -1)).reshape(n, n)
    classes = row_id(x)
    group = np.arange(n)
    for i in range(n):
        if group[i] != i:
            continue
        for j in np.flatnonzero((classes == classes[i]) & (group > i)):
            if edge[i, j] != edge[j, i]:
                continue
            diff = np.flatnonzero(edge[i] != edge[j])
            if all(k in (i, j) for k in diff):
                group[j] = i
    return group


def signatures(b, ij, S):
    n = len(b.plan.space_ids)
    x = S.node62(b.features[:n]).numpy()
    bits = b.pair_features.bits.numpy()
    i, j = ij.T
    base = np.sort(row_id(x)[ij], axis=1)
    bit = row_id(bits[i, j])
    path = b.pair_features.query_paths.numpy()[i, j]
    query = row_id(np.column_stack([base, bit, row_id(path)]))
    twin = twins(x, b.pair_features.field, bits)
    equivalence = row_id(np.sort(twin[ij], axis=1))
    # These are diagnostics after inference. They cannot influence training or selection.
    return query, equivalence, np.bincount(twin)[twin] > 1, (path.max(1) > 0)


def ambiguous(signature, y, prefix):
    count = np.bincount(signature)
    true = np.bincount(signature[y == 1], minlength=len(count))
    neg = np.bincount(signature[y == 0], minlength=len(count))
    mixed = (true > 0) & (neg > 0)
    return {prefix+"_repeated_pairs": int(count[count > 1].sum()),
            prefix+"_repeated_positive": int(true[count > 1].sum()),
            prefix+"_positive_with_reviewed_opposite": int(true[mixed].sum()),
            prefix+"_positive_in_group_ge10": int(true[count >= 10].sum())}


def score_spread(signature, score):
    hi = np.full(signature.max()+1, -np.inf)
    lo = np.full_like(hi, np.inf)
    np.maximum.at(hi, signature, score)
    np.minimum.at(lo, signature, score)
    return float((hi-lo).max())


def compare(scores, budget, y, reach, repeated):
    w = {arm: rank_weights(s, budget)[0] for arm, s in scores.items()}
    out = {}
    positive = y == 1
    for a, b in COMPARE:
        change = w[a]-w[b]
        shift = np.abs(scores[a]-scores[b])
        assert abs(change.sum()) < 1e-7
        vals = dict(moved=float(np.maximum(change, 0).sum()),
                    gained=float(np.maximum(change[positive], 0).sum()),
                    lost=float(np.maximum(-change[positive], 0).sum()),
                    abs_logit=float(shift.astype(float).sum()),
                    unreachable_delta=float(change[positive & ~reach].sum()),
                    reachable_delta=float(change[positive & reach].sum()),
                    repeated_delta=float(change[positive & repeated].sum()),
                    unknown_delta=float(change[y < 0].sum()))
        out[a+"-"+b] = vals
    return out


@torch.inference_mode()
def one_fold(k, mods, ds, index, meta, fs):
    batches = old.make_fold(k, mods, ds, index, meta, fs)
    d = RUN/f"fold{k}"
    stage = old.EXPERIMENTS/old.SOFT/f"run01/fold{k}/stage1/crossfit_scores.npz"
    rows = []
    with ExitStack() as stack:
        def load(file):
            return stack.enter_context(np.load(file, allow_pickle=False))
        prior = load(stage)
        checkpoints, files = {}, {}
        for arm in NEW+PATH:
            for seed in SEEDS:
                folder = d if arm in NEW else old.EXPERIMENTS/old.QUERY/f"run01/fold{k}"
                key = f"{arm}_{seed}"
                files[arm, seed] = load(folder/(key+".npz"))
                if arm in NEW:
                    weights = d/read(d/(key+".json"))["checkpoint"]
                    model = PairNet(arm)
                    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
                    checkpoints[arm, seed] = model.eval()
        for sid, (b, _) in batches.items():
            assert b.labels.numel() == 0 and b.plan.positive_pairs == b.plan.negative_pairs == ()
            ij, z = prior[sid+"_pairs"], prior[sid+"_logits"]
            types = [q["type"] for q in meta[sid]["nodes"]]
            n = len(types)
            attach(b, ij, z, types, mods[old.COURTYARD].X.T.RT)
            query, classes, repeated, reach = signatures(b, ij, mods[old.SOFT])
            # Test reconstruction from inputs with supervision removed before building H.
            for key, net in checkpoints.items():
                pairs, score = score_candidate_chunks(net, b)
                assert np.array_equal(ij, pairs.numpy())
                assert np.array_equal(score.numpy(), files[key][sid+"_scores"]), (key, sid)
            y = files["PairGCN", SEEDS[0]][sid+"_labels"]
            budget = min(4*n, len(y))
            counts = dict(n=n, twins=int(repeated.sum()), pairs=len(y), budget=budget,
                          positives=int((y==1).sum()), unreachable=int((~reach & (y==1)).sum()))
            counts.update(ambiguous(query, y, "path"))
            counts.update(ambiguous(classes, y, "pair"))
            trials = []
            for seed in SEEDS:
                scores = {a: files[a, seed][sid+"_scores"] for a in NEW+PATH}
                scores["Stage1"] = z
                deltas = compare(scores, budget, y, reach, np.bincount(classes)[classes] > 1)
                trials.append(dict(seed=seed, changes=deltas, pair_spread=score_spread(classes, scores["PairGCN"]),
                                   path_spread=score_spread(query, scores["QueryPath"])))
            rows.append(dict(sid=sid, fold=k, counts=counts, trials=trials))
    return rows


def summarize(rows):
    total = Counter()
    for r in rows:
        total.update(r["counts"])
    cases = [t for r in rows for t in r["trials"]]
    changes = {}
    for key in cases[0]["changes"]:
        sums = Counter()
        for t in cases:
            sums.update(t["changes"][key])
        stats = {k: v/len(SEEDS) for k, v in sums.items()}
        changes[key] = dict(stats, turnover=stats["moved"]/total["budget"],
                            mean_abs_logit=stats["abs_logit"]/total["pairs"])
    return dict(counts=dict(total), changes=changes, pair_spread_max=max(t["pair_spread"] for t in cases),
                path_spread_max=max(t["path_spread"] for t in cases))


def main():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    mods, _, _ = old.load_experiments()
    ds, idx, meta, fs, _, _ = mods[old.COURTYARD].load_all()
    rows = []
    for k in range(5):
        rows.extend(one_fold(k, mods, ds, idx, meta, fs))
        print("Independent label-free scores verified", k, flush=True)
    full = summarize(rows)
    assert full["counts"]["unreachable"] == 7104 and full["counts"]["pairs"] == 914943
    result = dict(all=full, large=summarize([r for r in rows if r["counts"]["n"] >= 100]),
                  exact_unlabeled_replays=len(rows)*len(NEW)*len(SEEDS), rows=rows)
    path = HERE/"mechanism.json"
    if path.exists():
        assert read(path) == result
    else:
        write(path, result)
    print(full)


if __name__ == "__main__":
    main()
