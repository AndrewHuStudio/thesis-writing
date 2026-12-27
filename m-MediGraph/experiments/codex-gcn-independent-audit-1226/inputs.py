"""Frozen corrected plans and verified reuse of the first-stage cross-fitted logits."""
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np
import torch

from pair_model import attach

HERE = Path(__file__).resolve().parent
E = HERE.parent
ROOT = E.parent
sys.path.insert(0, str(ROOT))
BASE = E / "courtyard-corrected-v1/run01"
SOFT = E / "crossfit-soft-prior-v1/run01"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    sys.modules[name] = obj
    spec.loader.exec_module(obj)
    return obj


S = load_module("existing_crossfit", SOFT.parent / "experiment.py")
C, X = S.C, S.X
SEEDS = (20261207, 20261208, 20261209)
from evaluation.relation_metrics import candidate_labels, score_candidate_chunks


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, obj):
    with path.open("x", encoding="utf8") as out:
        json.dump(obj, out, ensure_ascii=False, allow_nan=False, indent=2)


def check_manifest():
    base, soft = (read(d / "manifest.json") for d in (BASE, SOFT))
    assert soft["base_manifest_sha"] == sha(BASE / "manifest.json")
    for manifest, folder in [(base, BASE), (soft, SOFT)]:
        assert manifest["code_sha"] == sha(folder.parent / "experiment.py")
        assert manifest["counts"] == C.EXPECTED
        assert list(manifest["seeds"]) == list(SEEDS)
        assert manifest["config"] == C.CFG and manifest["outer_folds"] == base["outer_folds"]
    for p, h in base["dependencies"].items():
        assert sha(ROOT / p) == h, p
    assert C.CFG == dict(hidden=64, epochs=15, learning_rate=.001, frequency_strength=4., budget_per_node=1.)
    return base


def split(fs, k):
    sets = dict(train=sorted(sum([f for j, f in enumerate(fs) if j not in (k, (k+1)%5)], [])),
                val=fs[(k+1)%5], test=fs[k])
    assert [len(q) for q in sets.values()] == [66, 22, 22]
    assert sets == read(SOFT / f"fold{k}/data.json")["sets"]
    return sets


def verify_sources(ds, sets, folder):
    proof = read(folder / "crossfit.json")
    assert sha(folder / "crossfit_scores.npz") == proof["prediction_sha"]
    assert set(proof["models"]) == {"inner0", "inner1", "inner2", "outer_train"}
    assigned = {}
    for name, m in proof["models"].items():
        assert m["converged"] and sha(folder / (name + ".npy")) == m["weight_sha"]
        held = set(m["held_samples"])
        excluded = {ds.source_group(i) for i in held}
        train = [i for i in sets["train"] if ds.source_group(i) not in excluded]
        assert train == m["train_samples"]
        assert set(m["train_sources"]) == {ds.source_group(i) for i in train}
        if name == "outer_train":
            assert held == set(sets["test"] + sets["val"])
        else:
            assert held == set(sets["train"]) - set(train)
        assert not held.intersection(assigned)
        assigned.update(dict.fromkeys(held, name))
    assert assigned == proof["case_model"] and len(assigned) == 110
    return proof


def build(k):
    base = check_manifest()
    ds, index, meta, fs, _, counts = C.load_all()
    assert counts == C.EXPECTED and fs == base["outer_folds"]
    assert ds.split_sha256 == base["source"]
    assert {i: r["hashes"] for i, r in meta.items()} == base["input_hashes"]
    sets = split(fs, k)
    groups = {s: sorted({ds.source_group(i) for i in ids}) for s, ids in sets.items()}
    assert len(set(sum(groups.values(), []))) == sum(map(len, groups.values())) == 105
    stage = SOFT / f"fold{k}/stage1"
    proof = verify_sources(ds, sets, stage)
    print("verified split, inputs and first-stage hashes", k, flush=True)
    # Redact all held-out non-design fields before history fitting or graph construction.
    for sid in sets["test"] + sets["val"]:
        meta[sid] = {key: meta[sid][key] for key in ("p", "nodes")}
    data, _, _ = X.data_for(ds, sets, meta, index)
    checks = dict(sets=sets, sources=groups, stage_sha=sha(stage/"crossfit.json"),
                  scores_sha=proof["prediction_sha"], cases={})
    with np.load(stage/"crossfit_scores.npz", allow_pickle=False) as scores:
        for part, plans in data.items():
            for b in plans:
                sid = b.plan.sample_id
                ij, z = scores[sid+"_pairs"], scores[sid+"_logits"]
                nodes = meta[sid]["nodes"]
                assert [r["space_id"] for r in nodes] == list(b.plan.space_ids)
                assert b.features.shape[1] == 165 and b.pair_features.bits.shape[2] == 47
                assert b.pair_features.bits[:, :, 16].sum() == 0  # no observed regions
                assert set(b.labels.tolist()) <= {0., 1.}
                assert len(b.labels) == len(b.plan.positive_pairs) + len(b.plan.negative_pairs)
                assert len(ij) == len(nodes)*(len(nodes)-1)//2
                attach(b, ij, z, [q["type"] for q in nodes], X.T.RT)
                name = proof["case_model"][sid]
                checks["cases"][sid] = dict(stage=name, split=part, n=len(nodes), pairs=len(ij))
                # Recompute a real case per first-stage model with its weights and no labels.
                if sid == proof["models"][name]["held_samples"][0]:
                    static = S.static_case(meta[sid], index)
                    del static["labels"], static["pairs"]
                    w = np.load(stage/(name+".npy"), allow_pickle=False)
                    pairs, replay = S.predict(static, w)
                    assert np.array_equal(pairs, ij) and np.array_equal(z, replay)
                    checks["cases"][sid]["stage_replay_max_error"] = 0
    assert sum("stage_replay_max_error" in v for v in checks["cases"].values()) == 4
    # Match all test labels, pair order and room IDs to the independently frozen candidate set.
    with np.load(BASE/f"fold{k}/Frequency_{SEEDS[0]}.npz", allow_pickle=False) as old:
        for b in data["test"]:
            sid = b.plan.sample_id
            ij = b.candidates().numpy()
            assert np.array_equal(old[sid+"_pairs"], ij)
            assert np.array_equal(old[sid+"_ids"], b.plan.space_ids)
            assert np.array_equal(old[sid+"_labels"], candidate_labels(b, ij))
    return data, checks
