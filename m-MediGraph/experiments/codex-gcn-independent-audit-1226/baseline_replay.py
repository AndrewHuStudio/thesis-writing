"""Replay archived outer-fold models with labels removed before feature assembly."""
from dataclasses import replace
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import sys

for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[key] = "1"
sys.dont_write_bytecode = True

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXPERIMENTS = HERE.parent
ARMS = {
    "courtyard-corrected-v1": ("Frequency", "LocalMLP", "LocalGCN"),
    "functional-typed-residual-v1": ("MatchedMLP", "TypedGCN"),
    "semantic-encoding-62-28-v1": ("Onehot62MLP", "Onehot62GCN"),
    "query-path-convolution-v1": ("NoPathMLP", "PathMLP", "QueryPath"),
    "crossfit-soft-prior-v1": ("SoftMLP", "SoftGCN"),
}
COURTYARD, FUNCTIONAL, SEMANTIC, QUERY, SOFT = ARMS
SEEDS = (20261207, 20261208, 20261209)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_experiments():
    baseline = EXPERIMENTS / COURTYARD / "run01/manifest.json"
    frozen = read(baseline)
    modules, hashes = {}, {}
    for name in ARMS:
        path = EXPERIMENTS / name
        manifest = path / "run01/manifest.json"
        info = read(manifest)
        hashes[name] = sha(manifest)
        assert tuple(info["seeds"]) == SEEDS
        assert info["config"] == frozen["config"] and info["counts"] == frozen["counts"]
        assert info["outer_folds"] == frozen["outer_folds"]
        assert info.get("base_manifest_sha", sha(baseline)) == sha(baseline)
        assert info["code_sha"] == sha(path / "experiment.py")
        for dep, digest in info.get("dependency_sha", info.get("dependencies", {})).items():
            assert sha(ROOT / dep.replace(chr(92), "/")) == digest
        spec = importlib.util.spec_from_file_location("audit_" + name, path / "experiment.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        modules[name] = mod
    return modules, hashes, frozen


def historical_state(mod, ds, meta, train):
    # Match local-pair-propagation-v1.data_for for the outer test split only.
    def records(field):
        return [(meta[s]["p"], ds.source_group(s), meta[s][field]) for s in train]

    history = mod.hist_by_source(train, {s: meta[s]["nodes"] for s in train},
                                 {s: meta[s]["original"] for s in train}, ds)
    return mod.OLD.hist_fit(records("geo")), mod.ORG.profile_fit(records("org")), mod.fitted(history)


def test_inputs(mods, state, idx, row, raw):
    c = mods[COURTYARD]
    geometry, organization, rules = state
    p = replace(row["p"], positive_pairs=(), negative_pairs=())
    nodes = row["nodes"]
    base, _ = c.ORG.hierarchical(p, c.OLD.hist_features(p, geometry),
                                 c.ORG.profile(p, organization), nodes, rules, idx)
    graph, enriched = c.graph_v2(nodes, nodes, rules)
    typed, _ = c.X.T.make_typed(base, graph)
    functional, _, _ = mods[FUNCTIONAL].augmented(typed, graph, enriched)
    shared, _ = c.X.enrich(typed, graph, enriched)
    mods[QUERY].build_paths(shared)
    # Frozen 2N proposal, no new edge order. add_soft reads labels for QA only.
    mods[SOFT].add_soft(shared, raw, {"types": [r["type"] for r in nodes]})
    for b in (shared, functional):
        assert b.pairs.numel() == b.labels.numel() == 0
    return shared, functional


def make_fold(k, mods, ds, idx, meta, folds):
    train = sorted(s for j in range(5) if j not in (k, (k + 1) % 5) for s in folds[j])
    test = folds[k]
    assert len(train) == 66 and len(test) == 22
    train_groups = {ds.source_group(s) for s in train}
    assert train_groups.isdisjoint({ds.source_group(s) for s in test})
    state = historical_state(mods[COURTYARD], ds, meta, train)
    folder = EXPERIMENTS / SOFT / "run01" / f"fold{k}" / "stage1"
    proof = read(folder / "crossfit.json")
    assert sha(folder / "crossfit_scores.npz") == proof["prediction_sha"]
    assert set(proof["models"]["outer_train"]["train_sources"]) == train_groups
    batches = {}
    with np.load(folder / "crossfit_scores.npz", allow_pickle=False) as sc:
        for sid in test:
            assert proof["case_model"][sid] == "outer_train"
            raw = sc[sid + "_pairs"], sc[sid + "_logits"]
            batches[sid] = test_inputs(mods, state, idx, meta[sid], raw)
    return batches


def check_labels(plan, ij, arc):
    sid = plan.sample_id
    ids = plan.space_ids
    assert np.array_equal(arc[sid + "_ids"], ids)
    assert np.array_equal(ij, np.stack(np.triu_indices(len(ids), 1), axis=1))
    assert np.array_equal(arc[sid + "_pairs"], ij)
    labels = np.full((len(ids), len(ids)), -1, dtype=np.int8)
    for relation, value in ((plan.positive_pairs, 1), (plan.negative_pairs, 0)):
        if relation:
            i, j = np.asarray(relation).T
            assert (labels[i, j] == -1).all()
            labels[i, j] = value
    assert np.array_equal(arc[sid + "_labels"], labels[tuple(ij.T)])


@torch.inference_mode()
def replay(mod, name, arm, seed, folder, record, batches, meta):
    key = f"{arm}_{seed}"
    weight = folder / (key + ".pt")
    file = folder / (key + ".npz")
    assert sha(weight) == record["checkpoint_sha"] and sha(file) == record["prediction_sha"]
    model = mod.mk(arm)
    model.load_state_dict(torch.load(weight, map_location="cpu", weights_only=True))
    if isinstance(model, torch.nn.Module):
        model.eval()
    delta, candidates, nonexact = {}, 0, 0
    with np.load(file, allow_pickle=False) as arc:
        assert set(batches) == {field.rsplit("_", 1)[0] for field in arc.files}
        for sid, (shared, functional) in batches.items():
            batch = functional if name == FUNCTIONAL else shared
            pairs, scores = mod.score_candidate_chunks(model, batch)
            check_labels(meta[sid]["p"], pairs.numpy(), arc)
            reference = arc[sid + "_scores"]
            assert scores.shape == reference.shape
            diff = np.abs(scores.numpy() - reference)
            delta[sid] = float(diff.max())
            assert np.isfinite(diff).all() and delta[sid] <= 1e-6, (key, sid, delta[sid])
            candidates += len(scores)
            nonexact += int(np.count_nonzero(diff))
    return dict(model=arm, seed=seed, plans=len(delta), candidates=candidates,
                max_abs_delta=max(delta.values()), nonexact_scores=nonexact,
                checkpoint_sha=record["checkpoint_sha"], prediction_sha=record["prediction_sha"],
                per_plan_max_abs_delta=delta)


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    mods, hashes, frozen = load_experiments()
    ds, idx, meta, folds, _, counts = mods[COURTYARD].load_all()
    assert ds.split_sha256 == frozen["source"]
    assert frozen["input_hashes"] == {i: r["hashes"] for i, r in meta.items()}
    assert frozen["counts"] == counts and frozen["outer_folds"] == folds
    assert len(set(sum(folds, []))) == len(sum(folds, [])) == len(meta) == 110
    assert len({ds.source_group(s) for s in meta}) == 105
    runs = []
    for k in range(5):
        batches = make_fold(k, mods, ds, idx, meta, folds)
        for name, arms in ARMS.items():
            folder = EXPERIMENTS / name / "run01" / f"fold{k}"
            records = read(folder / "results.json")
            for arm in arms:
                for seed in SEEDS:
                    result = replay(mods[name], name, arm, seed, folder,
                                    records[f"{arm}_{seed}"], batches, meta)
                    runs.append(dict(fold=k, experiment=name, **result))
            print("replayed", k, name, len(runs), flush=True)
    for arm in sum(ARMS.values(), ()):
        for seed in SEEDS:
            samples = [r for r in runs if r["model"] == arm and r["seed"] == seed]
            assert sum(r["plans"] for r in samples) == 110
            assert sum(r["candidates"] for r in samples) == counts["candidates"]
    totals = dict(weights=len(runs), plan_replays=sum(r["plans"] for r in runs),
                  scores=sum(r["candidates"] for r in runs), max_abs_delta=max(r["max_abs_delta"] for r in runs),
                  nonexact_scores=sum(r["nonexact_scores"] for r in runs))
    result = dict(script_sha=sha(Path(__file__)), manifest_sha=hashes, counts=counts,
                  target_supervision_removed_before_features=True, ids_pairs_labels_checked=True,
                  device="cpu", threads=1, trained_here=False, tolerance=1e-6, totals=totals, runs=runs)
    output = HERE / "baseline_replay.json"
    if output.exists():
        assert read(output) == result, "Existing evidence differs. Refusing to overwrite."
    else:
        with output.open("x", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
    print(totals)


if __name__ == "__main__":
    main()
