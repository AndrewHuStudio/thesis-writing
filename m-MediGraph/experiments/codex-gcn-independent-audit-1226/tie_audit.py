"""Read back the frozen crossfit scores and perturb only their internal tie order."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import sys

for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[name] = "1"
sys.dont_write_bytecode = True

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOFT = HERE.parent / "crossfit-soft-prior-v1"
RUN = SOFT / "run01"
BASE = HERE.parent / "courtyard-corrected-v1" / "run01"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def array_sha(a):
    return hashlib.sha256(np.asarray(a, dtype="<i8").tobytes()).hexdigest()


def load_frozen():
    protocol = read(RUN / "manifest.json")
    original = read(BASE / "manifest.json")
    assert sha(BASE / "manifest.json") == protocol["base_manifest_sha"]
    assert sha(SOFT / "experiment.py") == protocol["code_sha"]
    for dependencies in (original["dependencies"], protocol["dependency_sha"]):
        for key, digest in dependencies.items():
            assert sha(ROOT / key.replace(chr(92), "/")) == digest
    spec = importlib.util.spec_from_file_location("frozen_soft_prior", SOFT / "experiment.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    ds, idx, meta, folds, frozen, counts = mod.C.load_all()
    assert ds.split_sha256 == original["source"]
    assert counts == original["counts"] == protocol["counts"]
    assert folds == original["outer_folds"] == protocol["outer_folds"]
    assert original["input_hashes"] == {s: r["hashes"] for s, r in meta.items()}
    assert len(set(sum(folds, []))) == len(sum(folds, [])) == len(meta) == 110
    assert len({ds.source_group(s) for s in meta}) == 105
    # Build exactly the pre-completion proposal inputs, including corrected 30/S071.
    static = {s: mod.static_case(r, idx) for s, r in meta.items()}
    assert frozen["candidate_semantics"]["type"] == "service"
    assert static["30"]["types"][static["30"]["ids"].index("S071")] == "service"
    return mod, ds, folds, static, counts


def verify_sources(k, folder, sets, ds, folds, static):
    assert sets["test"] == folds[k] and sets["val"] == folds[(k + 1) % 5]
    assert sorted(sum(sets.values(), [])) == sorted(static)
    groups = {name: {ds.source_group(s) for s in ids} for name, ids in sets.items()}
    assert sum(map(len, groups.values())) == len(set.union(*groups.values())) == 105
    proof = read(folder / "crossfit.json")
    assert sha(folder / "crossfit_scores.npz") == proof["prediction_sha"]
    assert set(proof["case_model"]) == set(static)
    order = sorted(groups["train"], key=lambda g: hashlib.sha256(
        ("softprior20261207:" + g).encode()).hexdigest())
    assert set(proof["models"]) == {"inner0", "inner1", "inner2", "outer_train"}
    weights, models = {}, {}
    for name, record in proof["models"].items():
        if name == "outer_train":
            held = sets["val"] + sets["test"]
        else:
            excluded = set(order[int(name[-1])::3])
            held = [s for s in sets["train"] if ds.source_group(s) in excluded]
        train = [s for s in sets["train"] if s not in held]
        assert record["train_samples"] == train
        assert sorted(record["held_samples"]) == sorted(held)
        assert sorted(s for s, m in proof["case_model"].items() if m == name) == sorted(held)
        sources = {ds.source_group(s) for s in train}
        assert sources == set(record["train_sources"])
        assert sources.isdisjoint({ds.source_group(s) for s in held})
        y = np.concatenate([static[s]["labels"] for s in train])
        assert set(np.unique(y)) == {0, 1}
        assert len(y) == record["n_labeled"] and y.sum() == record["n_positive"]
        weight = folder / (name + ".npy")
        assert record["converged"] and sha(weight) == record["weight_sha"]
        weights[name] = np.load(weight, allow_pickle=False)
        models[name] = dict(weight_sha=sha(weight), train_sources=len(sources),
                            held_plans=len(held), labeled=len(y), source_overlap=0)
    return proof, weights, models


def perturb(mod, sid, frozen, ij, scores, archive, expected):
    n = len(frozen["ids"])
    assert np.array_equal(archive[sid + "_ids"], frozen["ids"])
    assert np.array_equal(archive[sid + "_pairs"], ij)
    forward, degree = mod.proposal(scores, ij, frozen["types"], n)
    # Reversing both arrays preserves pair -> score and reverses only the tie breaker.
    rev, rev_degree = mod.proposal(scores[::-1], ij[::-1], frozen["types"], n)
    backward = len(ij) - 1 - rev
    assert np.array_equal(scores[backward], scores[::-1][rev])
    assert len(forward) == len(backward) == min(2 * n, len(scores))
    assert len(set(forward)) == len(forward) and len(set(backward)) == len(backward)
    levels, freq = np.unique(scores, return_counts=True)
    tied = freq[np.searchsorted(levels, scores[forward])] > 1
    # Supervision enters only after both graph constructions.
    y = archive[sid + "_labels"]
    truth = np.full((n, n), -1, dtype=np.int8)
    truth[tuple(frozen["pairs"].T)] = frozen["labels"]
    assert np.array_equal(y, truth[tuple(ij.T)])
    actual = dict(rooms=n, edge_budget=len(forward), covered=int((degree > 0).sum()),
                  max_degree=int(degree.max()), positive=int((y == 1).sum()),
                  proposal_positive=int((y[forward] == 1).sum()),
                  proposal_negative=int((y[forward] == 0).sum()),
                  proposal_unknown=int((y[forward] < 0).sum()))
    assert all(expected[key] == value for key, value in actual.items())
    replaced = len(set(forward) - set(backward))
    return dict(sample=sid, **actual, tied_selected=int(tied.sum()), replaced=replaced,
                changed=int(replaced > 0), reverse_positive=int((y[backward] == 1).sum()),
                reverse_covered=int((rev_degree > 0).sum()), distinct_scores=len(levels),
                forward_indices_sha=array_sha(forward), reverse_indices_sha=array_sha(backward))


def totals(rows):
    keys = ("rooms", "covered", "edge_budget", "positive", "proposal_positive",
            "proposal_negative", "proposal_unknown", "tied_selected", "replaced",
            "changed", "reverse_positive", "reverse_covered", "distinct_scores")
    t = {key: sum(row[key] for row in rows) for key in keys}
    return dict(plans=len(rows), **t, replaced_fraction=t["replaced"] / t["edge_budget"],
                forward_recall=t["proposal_positive"] / t["positive"],
                reverse_recall=t["reverse_positive"] / t["positive"])


def main():
    if not __debug__:
        raise RuntimeError("Assertions are mandatory for this audit")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    mod, ds, folds, static, counts = load_frozen()
    sources, rows = [], []
    for k in range(5):
        folder = RUN / f"fold{k}"
        data = read(folder / "data.json")
        proof, weights, models = verify_sources(k, folder / "stage1", data["sets"], ds, folds, static)
        key = f"SoftMLP_{mod.SEEDS[0]}"
        archive = folder / (key + ".npz")
        assert sha(archive) == read(folder / "results.json")[key]["prediction_sha"]
        expected = {r["sample"]: r for r in data["qa"]["proposal_coverage"]["test"]}
        with np.load(folder / "stage1/crossfit_scores.npz", allow_pickle=False) as sc, \
                np.load(archive, allow_pickle=False) as arc:
            for sid, frozen in static.items():
                model = proof["case_model"][sid]
                # No training, no validation selection, recompute every logit from saved weights.
                ij, scores = mod.predict(frozen, weights[model])
                assert np.array_equal(ij, sc[sid + "_pairs"])
                assert np.array_equal(scores, sc[sid + "_logits"])
                if sid in folds[k]:
                    row = perturb(mod, sid, frozen, ij, scores, arc, expected[sid])
                    rows.append(dict(fold=k, source=ds.source_group(sid), **row))
        sources.append(dict(fold=k, models=models, score_sha=proof["prediction_sha"],
                            proof_sha=sha(folder / "stage1/crossfit.json"),
                            reference_sha=sha(archive), exact_replays=len(static)))
        print("verified fold", k, flush=True)
    assert len(rows) == len({r["sample"] for r in rows}) == 110
    result = dict(script_sha=sha(Path(__file__)), manifest_sha=sha(RUN / "manifest.json"),
                  counts=counts, source_groups=105, trained_here=False, saved_weights_replayed=20,
                  method="Frozen 2N proposal with unchanged score mapping and reversed tie order",
                  types="static_case from corrected design proxy before learned completion",
                  note="Tied means equal logit anywhere in the same plan. This is proposal sensitivity only.",
                  all=totals(rows), ge100=totals([r for r in rows if r["rooms"] >= 100]),
                  sources=sources, rows=rows)
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path = HERE / "tie_audit.json"
    if path.exists():
        assert read(path) == result, "Existing audit differs. Refusing to overwrite."
    else:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(text)
    print(result["all"], result["ge100"])


if __name__ == "__main__":
    main()
