"""Rebuild every held-out input, replay each weight, and run a secondary type falsification."""
from copy import copy
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256

import design_graph as dg
from design_graph import np, torch, read, SEEDS
from fit_study import PILOT, NEURAL, SHARED, bare, restore, predict, build_fold, manifest
from measurement import SIZES, RATES, detail, summary, paired, check_artifact
from evidence import put


@lru_cache(None)
def rotation(a, b):
    # Seeded, fixed cyclic derangement per unordered pair of uses, never instance-based.
    code = sha256(f"20261207/{a}/{b}".encode("utf8")).digest()
    return 1 + code[0] % 4


def shuffle_by_use(w, types):
    vocab, code = np.unique(types, return_inverse=True)
    offsets = np.array([[rotation(*sorted((a, b))) for b in vocab] for a in vocab])
    shifts = offsets[code[:, None], code]
    result = np.empty_like(w)
    for r in range(len(w)):
        result[r] = np.take_along_axis(w, ((r-shifts) % len(w))[None], axis=0)[0]
    assert np.array_equal(w.sum(0, dtype=float), result.sum(0, dtype=float))
    return result


def local_shuffle(b, types):
    c = copy(b.pair_features)
    dg.attach_edges(c, shuffle_by_use(c.links.numpy(), types))
    return replace(b, pair_features=c)


def replay(out, check=False):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    manifest(out, True)
    decision = read(out/"pilot-results.json")["decision"]
    expanded = decision["expand"]
    saved = read(out/("full-by-plan.json" if expanded else "pilot-by-plan.json"))["rows"]["TypedGCN"]
    lookup = {(r["sid"], r["seed"]): r for r in saved}
    data = dg.load_data()
    cases = data[4]
    rows, gates, by_fold = [], [], {}
    for k in range(5):
        folder = out/f"fold{k}"
        batches, hashes = build_fold(data, out, k)
        assert hashes == read(folder/"feature_hashes.json")
        seeds = SEEDS if expanded else SEEDS[:2] if k in PILOT else ()
        modes = [("Frequency", SEEDS[0])] + [(a, seed) for seed in seeds for a in (*NEURAL, *SHARED)]
        checks, n_scores = 0, 0
        for arm, seed in modes:
            file, receipt = check_artifact(out, k, arm, seed)
            net = restore(folder/receipt["weights"], arm)
            if arm == "TypedGCN":
                gates.append(dict(fold=k, seed=seed, strengths=(.6 * net.type_gate.sigmoid()).tolist()))
            with np.load(file, allow_pickle=False) as archive:
                assert len(archive.files) == 22
                for target in batches["test"]:
                    sid = target.plan.sample_id
                    b = bare(dg.inventory_arm(target) if arm == "InventoryMLP" else target)
                    pred, _ = predict(net, b, reverse=True)
                    assert np.array_equal(pred, archive[sid]), (file, sid)
                    n_scores += len(pred)
                    checks += 1
                    if arm != "TypedGCN":
                        continue
                    # Additional test devised after the pilot. No refit, selection or new budget.
                    shifted = local_shuffle(b, cases[sid]["types"])
                    score, _ = predict(net, shifted)
                    ij = b.candidates().numpy()
                    y = dg.candidate_labels(target, ij)
                    r = dict(lookup[sid, seed])
                    r.update({str(rate): detail(y, score, ij, len(b.features), rate) for rate in RATES})
                    rows.append(r)
        by_fold[str(k)] = dict(graphs=len(hashes), weight_predictions=checks, individual_scores=n_scores)
        print("REPLAY", k, by_fold[str(k)], flush=True)
    pairs = {scope: {str(k): paired(saved, rows, k, scope == "large") for k in RATES}
             for scope, _ in SIZES}
    assert len(saved) == len(rows)
    report = dict(by_fold=by_fold, identical=True, rebuilt_inputs=sum(f["graphs"] for f in by_fold.values()),
        total_predictions=sum(f["weight_predictions"] for f in by_fold.values()),
        total_scores=sum(f["individual_scores"] for f in by_fold.values()), gate_order=list(dg.KINDS),
        gates=gates, local_scramble=dict(exploratory_post_pilot=True, same_weight=True, seed=20261207,
        rule="independent nonzero cyclic channel shift per unordered use pair before normalization",
        models=summary(rows), typed_minus_scrambled=pairs, rows=rows))
    put(out/"verification.json", report, check)
    return report
