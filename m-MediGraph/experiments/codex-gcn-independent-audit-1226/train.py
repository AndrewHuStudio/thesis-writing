"""Deterministic CPU experiment. One writer per fold. Never opens an existing run for output."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
import platform
import sys
import time

for key in ("MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[key] = "1"

import torch
import numpy as np
import scipy

from inputs import (BASE, SOFT, HERE, SEEDS, ROOT, C, build, candidate_labels, check_manifest,
                    read, score_candidate_chunks, sha, write)
from pair_model import ARMS, CHANNELS, PairNet
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking


@torch.inference_mode()
def model_checks(b):
    pairs = b.candidates()
    torch.manual_seed(SEEDS[0])
    net = PairNet("PairGCN")
    graph = b.graph_for(net)
    z = b.pair_features.field.logits[tuple(pairs.T)]
    assert torch.equal(net(b.features, graph, pairs), z)
    # Probe with a nonzero head so equality is not a consequence of zero residual initialization.
    net.decoder[-1].weight.normal_()
    full = net(b.features, graph, pairs)
    assert torch.equal(full, net(b.features, graph, pairs.flip(1)))
    net.arm = "Off"
    no = net(b.features, graph, pairs)
    mlp = PairNet("ContextMLP")
    mlp.load_state_dict(net.state_dict())
    assert torch.equal(no, mlp(b.features, graph, pairs))
    delta = float((full-no).abs().max())
    assert delta > 0
    return dict(sid=b.plan.sample_id, symmetric=True, zero_residual_matches_stage=True,
                off_matches_context=True, nonzero_probe_max_effect=delta)


@torch.inference_mode()
def predict(net, batches, path=None, reverse=False):
    net.eval()
    payload = {}
    for b in batches:
        sid = b.plan.sample_id
        pairs, s = score_candidate_chunks(net, b, reverse=reverse)
        assert torch.isfinite(s).all()
        payload[sid+"_scores"] = s.numpy()
        if path:
            payload[sid+"_pairs"] = pairs.numpy()
            payload[sid+"_ids"] = np.asarray(b.plan.space_ids)
            payload[sid+"_labels"] = candidate_labels(b, pairs.numpy())
    if path:
        with path.open("xb") as out:
            np.savez_compressed(out, **payload)
    return payload


def readback(arm, checkpoint, npz, test):
    model = PairNet(arm)
    model.load_state_dict(torch.load(checkpoint, weights_only=True, map_location="cpu"))
    stripped = [replace(b, plan=replace(b.plan, positive_pairs=(), negative_pairs=()),
                        labels=torch.empty(0), pairs=torch.empty((0, 2), dtype=torch.long)) for b in test]
    scores = predict(model, stripped, reverse=True)
    with np.load(npz, allow_pickle=False) as ref:
        delta = max(float(np.max(np.abs(s-ref[k]))) for k, s in scores.items())
    assert delta <= 1e-6
    return delta


def run_fold(k, out):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    folder = out / f"fold{k}"
    folder.mkdir()
    data, checks = build(k)
    tr, va, te = (data[t] for t in ("train", "val", "test"))
    checks["qa"] = model_checks(va[0])
    write(folder/"data.json", checks)
    print("QA", k, checks["qa"], flush=True)
    rank = ValidationRanking(va)
    results = {}
    for seed in SEEDS:
        initial = None
        for arm in ARMS:
            torch.manual_seed(seed)
            net = PairNet(arm)
            vector = torch.nn.utils.parameters_to_vector(net.parameters()).detach()
            if initial is None:
                initial = vector
            assert torch.equal(initial, vector)
            start = time.monotonic()
            epoch, history = fit(net, tr, va, C.CFG, seed, validation_ranking=rank)
            assert len(history) == 15 and epoch == 1+int(np.argmax(
                [row["validation_budget"]["recall"] for row in history]))
            assert all(row["train_pairs"] == sum(len(b.labels) for b in tr) for row in history)
            name = f"{arm}_{seed}"
            pt = folder / (name+".pt")
            with pt.open("xb") as f:
                torch.save(net.state_dict(), f)
            for mode in ([arm, "Off", "NoTraffic"] if arm == "PairGCN" else [arm]):
                net.arm = mode
                key = f"{mode}_{seed}"
                archive = folder / (key+".npz")
                predict(net, te, archive)
                err = readback(mode, pt, archive, te)
                rec = dict(checkpoint=pt.name, checkpoint_sha=sha(pt), prediction_sha=sha(archive),
                           best_epoch=epoch, parameters=vector.numel(), readback_reverse_unlabeled_max_delta=err,
                           replay_count=len(te), same_initial_parameters=True, trained_arm=arm)
                if mode == arm:
                    rec.update(history=history, seconds=round(time.monotonic()-start, 3))
                results[key] = rec
                write(folder/(key+".json"), rec)
            print("FIT", k, name, "epoch", epoch, "seconds", round(time.monotonic()-start, 2), flush=True)
    assert len(results) == 15
    write(folder/"results.json", results)
    return k


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="run01")
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    out = (HERE / args.out).resolve()
    if out.parent != HERE or out.exists():
        raise ValueError("Use a new subdirectory of this audit")
    base = check_manifest()
    manifest = dict(counts=base["counts"], outer_folds=base["outer_folds"], config=C.CFG, seeds=SEEDS,
                    arms=ARMS, channels=CHANNELS, model="typed_pair_residual/1", sources=105,
                    ablations={"Off": "PairGCN", "NoTraffic": "PairGCN"}, device="cpu",
                    versions=dict(torch=str(torch.__version__), numpy=np.__version__, scipy=scipy.__version__,
                                  python=sys.version, platform=platform.platform()),
                    sha256={str(p.relative_to(ROOT)): sha(p) for p in (
                        HERE/"PROTOCOL.md", HERE/"train.py", HERE/"inputs.py", HERE/"pair_model.py",
                        BASE/"manifest.json", SOFT/"manifest.json", ROOT/"datasets/splits.json",
                        ROOT/"evaluation/relation_metrics.py", ROOT/"evaluation/ranking_diagnostics.py",
                        ROOT/"evaluation/selection_metrics.py", ROOT/"training/engine.py")})
    out.mkdir()
    write(out/"manifest.json", manifest)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        folds = list(pool.map(run_fold, range(5), [out]*5))
    write(out/"complete.json", dict(folds=folds, fits=45, ablations=30))


if __name__ == "__main__":
    main()
