"""Pre-specified pilot and conditional expansion; no tuning utilities."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
import sys
import time

import design_graph as dg
from design_graph import torch, np, C, S, org, read, write, sha, ROOT, HERE, PREV, SEEDS, prev
from evidence import digest
from local_model import make, Validation4N
from inputs import score_candidate_chunks
from training.engine import fit

PILOT = (0, 1)
NEURAL = ("InventoryMLP", "MatchedMLP", "OriginalGCN", "TypedGCN")
SHARED = ("Off", "Permuted")


def manifest(out, check=False):
    from evidence import put
    files = [HERE / name for name in (
        "checkpoint-01.json", "checkpoint-02.json", "checkpoint-03.json", "design_graph.py",
        "evidence.py", "fit_study.py", "local_model.py", "group_control.py")]
    files.extend([PREV/"organization.py", PREV/"run_study.py", ROOT/"datasets/splits.json",
                  ROOT/"datasets/space_semantics.jsonl", ROOT/"datasets/semantic_decisions.json",
                  ROOT/"evaluation/ranking_diagnostics.py", ROOT/"evaluation/relation_metrics.py",
                  ROOT/"training/engine.py", ROOT/"training/data.py", dg.BASE/"manifest.json",
                  Path(S.__file__), Path(C.__file__), Path(org.X.__file__), Path(C.ORG.__file__),
                  Path(C.OLD.__file__), Path(org.mechanism.__file__), Path(prev.ev.__file__)])
    files.extend(PREV/f"run02/fold{k}/stage1/crossfit.json" for k in range(5))
    protocol = read(HERE/"checkpoint-02.json")
    assert list(PILOT) == protocol["pilot"]["folds"]
    assert list(SEEDS[:2]) == protocol["pilot"]["seeds"]
    put(out/"manifest.json", dict(protocol=protocol, seeds=list(SEEDS), config=C.CFG,
        override="validation_budget=4N (overrides legacy budget_per_node=1); earliest maximum",
        device="cpu", threads=1, versions=[sys.version, torch.__version__, np.__version__],
        source_hashes={str(f.relative_to(ROOT)): sha(f) for f in files},
        node_dim=153, pair_dim=55, types=list(dg.KINDS), supervised="reviewed_pairs_only",
        graph_audit=sha(out/"audit/by_plan.json")), check)


def build_fold(data, out, k):
    ds, index, meta, folds, cases, sources = data
    sets, groups, models = dg.partitions(ds, folds, k, sources)
    proof = read(out/f"audit/fold{k}.json")
    assert proof["models"] == models and proof["sets"] == sets and proof["sources"] == groups
    receipts = read(out/"audit/by_plan.json")
    result, hashes = {}, {}
    for model in models.values():
        train, held = model["train"], model["held"]
        assert sorted({sources[s] for s in train}) == model["sources"]
        state = dg.history(meta, cases, sources, train, held)
        for sid in held:
            assert sid not in result and sources[sid] not in model["sources"]
            b = dg.build(cases[sid], index, state)
            hashes[sid] = digest(b)
            if sid in sets["test"]:
                assert receipts[sid]["features_sha256"] == hashes[sid]
            result[sid] = dg.with_labels(b, meta[sid]["p"])
    assert len(result) == 110
    return {p: [result[s] for s in ids] for p, ids in sets.items()}, hashes


def bare(b):
    return replace(b, plan=prev.unlabeled(b.plan), pairs=b.pairs[:0], labels=b.labels[:0])


def restore(path, arm):
    m = make(arm)
    m.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    if isinstance(m, torch.nn.Module):
        m.eval()
    return m


@torch.inference_mode()
def predict(net, b, reverse=False):
    assert not b.plan.positive_pairs and not b.plan.negative_pairs and not len(b.labels)
    scores = score_candidate_chunks(net, b, reverse=reverse)[1]
    assert torch.isfinite(scores).all()
    pooled, delta = org.tie_scores(scores, b)
    return pooled.numpy(), delta


def export(folder, pt, key, arm, net, batches):
    restored = restore(pt, arm)
    payload, spread = {}, 0.
    if isinstance(net, torch.nn.Module):
        net.eval()
    for b in batches:
        s, delta = predict(net, bare(b))
        rev, _ = predict(restored, bare(b), reverse=True)
        assert np.array_equal(s, rev)
        spread = max(spread, delta)
        payload[b.plan.sample_id] = s
    file = folder / f"{key}.npz"
    with file.open("xb") as f:
        np.savez_compressed(f, **payload)
    return dict(weights=pt.name, weights_hash=sha(pt), scores_hash=sha(file),
                max_spread=spread, reverse_and_unlabeled=len(batches), pairs=sum(map(len, payload.values())))


def fit_fold(out, k, seeds, frequency):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    folder = out / f"fold{k}"
    folder.mkdir(exist_ok=True)
    t0 = time.monotonic()
    batches, hashes = build_fold(dg.load_data(), out, k)
    receipt = folder/"feature_hashes.json"
    if receipt.exists():
        assert read(receipt) == hashes
    else:
        write(receipt, hashes)
    print("READY", k, round(time.monotonic()-t0, 1), flush=True)
    masked = {p: [dg.inventory_arm(b) for b in items] for p, items in batches.items()}
    todo = [("Frequency", SEEDS[0])] if frequency else []
    todo += [(arm, seed) for seed in seeds for arm in NEURAL]
    for arm, seed in todo:
        start = time.monotonic()
        train, val, test = (masked if arm == "InventoryMLP" else batches).values()
        torch.manual_seed(seed)
        net = make(arm)
        neural = isinstance(net, torch.nn.Module)
        params = sum(p.numel() for p in net.parameters()) if neural else 0
        if neural:
            torch.manual_seed(seed)
            ref = make("MatchedMLP")
            assert all(torch.equal(v, net.state_dict()[name]) for name, v in ref.state_dict().items())
            assert params == (30078 if arm == "TypedGCN" else 30073)
            if arm == "TypedGCN":
                net.arm = "Off"
                b = val[0]
                with torch.no_grad():
                    assert torch.equal(net(b.features, b.graph_for(net), b.pairs),
                                       ref(b.features, b.graph_for(ref), b.pairs))
                net.arm = arm
        epoch, history = fit(net, train, val, C.CFG, seed, validation_ranking=Validation4N(val))
        assert all(r["train_pairs"] == sum(len(b.labels) for b in train) for r in history)
        if neural:
            assert len(history) == 15
            assert epoch == 1 + int(np.argmax([v["validation_budget"]["recall"] for v in history]))
            budget = sum(min(4*len(b.features), len(b.candidates())) for b in val)
            assert all(row["validation_budget"]["budget"] == budget for row in history)
        key = arm if not neural else f"{arm}_{seed}"
        pt = folder / f"{key}.pt"
        with pt.open("xb") as f:
            torch.save(net.state_dict(), f)
        modes = (arm, *SHARED) if arm == "TypedGCN" else (arm,)
        receipt = dict(seed=seed, epoch=epoch, history=history, parameters=params, exports={})
        if arm == "TypedGCN":
            receipt["gate"] = (.6 * net.type_gate.sigmoid()).tolist()
        for mode in modes:
            if arm == "TypedGCN":
                net.arm = mode
            name = mode if not neural else f"{mode}_{seed}"
            receipt["exports"][name] = export(folder, pt, name, mode, net, test)
        receipt["seconds"] = round(time.monotonic()-start, 2)
        write(folder / f"{key}.json", receipt)
        print("FIT", k, key, epoch, receipt["seconds"], flush=True)
    return k


def stage(out, initial, expand=False):
    if initial:
        manifest(out)
        tasks = [(k, SEEDS[:2], True) for k in PILOT]
    else:
        manifest(out, check=True)
        tasks = [(k, (SEEDS[2:] if k in PILOT else SEEDS) if expand else (), k not in PILOT)
                 for k in range(5) if k not in PILOT or expand]
    with ProcessPoolExecutor(max_workers=len(tasks)) as pool:
        futures = [pool.submit(fit_fold, out, *task) for task in tasks]
        assert [f.result() for f in futures] == [task[0] for task in tasks]
    return [list(x) for x in tasks]
