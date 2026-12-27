"""Offline grouped organization experiment. The existing scripts own training and evaluation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
import sys
import time

for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[var] = "1"

import numpy as np
import torch

import organization as org
import baseline_replay as replay
import evaluate as ev
from inputs import (BASE, SOFT, C, S, ROOT, SEEDS, check_manifest, split, verify_sources,
                    write, read, sha, candidate_labels, score_candidate_chunks)
from evaluation.ranking_diagnostics import ValidationRanking
from training.engine import fit
from training.data import ResearchPlan, prepare_plan

HERE = Path(__file__).resolve().parent
ARMS = ("OrgFrequency", "BaseMLP", "TextMLP", "OrgMLP", "BaseGCN", "OrgGCN")
NAMES = (*ARMS, "Off")
OLD = {"Frequency": BASE, "SoftMLP": SOFT, "SoftGCN": SOFT}


def load(k):
    base = check_manifest()
    ds, index, meta, folds, _, counts = C.load_all()
    assert counts == base["counts"] and folds == base["outer_folds"]
    assert {s: r["hashes"] for s, r in meta.items()} == base["input_hashes"]
    assert ds.split_sha256 == base["source"]
    sets = split(folds, k)
    sources = {s: ds.source_group(s) for s in meta}
    groups = {a: sorted({sources[i] for i in ids}) for a, ids in sets.items()}
    assert sum(map(len, groups.values())) == len(set(sources.values())) == 105
    for sid, r in meta.items():
        rows = org.inventory(r["nodes"])
        p = C.OLD.pure_proxy(r["p"], {"nodes": rows}, index)
        assert list(p.space_ids) == [x["space_id"] for x in rows]
        if sid not in sets["train"]:
            r.clear()
        r.update(p=p, nodes=rows)
    return ds, index, meta, sets, sources, groups


def unlabeled(p):
    return replace(p, positive_pairs=(), negative_pairs=())


def features(k, folder):
    ds, index, meta, sets, sources, groups = load(k)
    tr = sets["train"]
    static = {}
    for sid, r in meta.items():
        p = r["p"]
        bare = unlabeled(p)
        v = S.static_case(dict(p=bare, nodes=r["nodes"]), index)
        if sid in tr:
            b = prepare_plan(p, torch.device("cpu"))
            v.update(pairs=b.pairs.numpy(), labels=b.labels.numpy())
        static[sid] = v
    stage = folder/"stage1"
    raw = S.crossfit(static, ds, sets, stage)
    proof = verify_sources(ds, sets, stage)
    del static
    observed = {sid: org.observe(meta[sid]) for sid in tr}
    evidence = {}
    batches = {}
    for name, model in proof["models"].items():
        train, held = model["train_samples"], model["held_samples"]
        prior = org.fit_prior(observed, sources, train, held)
        assert prior["sources"] == sorted(model["train_sources"])
        state = replay.historical_state(C, ds, meta, train)
        evidence[name] = dict(sources=prior["sources"], hold=held, support_pairs=len(prior["pairs"]),
                              supported_profiles=len(prior["nodes"]))
        if name == "outer_train":
            write(folder/"prior.json", dict(sources=prior["sources"],
                  pairs=[[*key, *v] for key, v in sorted(prior["pairs"].items())],
                  nodes=[[key, v] for key, v in prior["nodes"].items()],
                  observations={s: dict(r["audit"], spine_share=r["spine"]) for s, r in observed.items()}))
        for sid in held:
            p = meta[sid]["p"]
            b = org.batch_for(unlabeled(p), meta[sid]["nodes"], index, state, prior, raw[sid])
            assert not len(b.labels)
            targets = prepare_plan(p, torch.device("cpu"))
            batches[sid] = replace(b, plan=p, pairs=targets.pairs, labels=targets.labels)
    assert set(batches) == set(meta)
    with np.load(BASE/f"fold{k}/Frequency_{SEEDS[0]}.npz", allow_pickle=False) as ref:
        for sid in sets["test"]:
            b = batches[sid]
            ij = b.candidates().numpy()
            for field, val in (("pairs", ij), ("ids", b.plan.space_ids), ("labels", candidate_labels(b, ij))):
                assert np.array_equal(ref[sid+"_"+field], val)
    write(folder/"checkpoint-inputs.json", dict(sets=sets, sources=groups, crossfit=evidence,
          stage_sha=sha(stage/"crossfit.json"), prior_sha=sha(folder/"prior.json"),
          unlabeled_feature_build=True, frozen_candidate_match=True))
    return {a: [batches[i] for i in ids] for a, ids in sets.items()}


class Ranking(ValidationRanking):
    def predictions(self, model):
        scores = super().predictions(model)
        return {b.plan.sample_id: org.tie_scores(scores[b.plan.sample_id], b)[0] for b, *_ in self.plans}


def make(arm):
    return org.InventoryFrequency() if arm == "OrgFrequency" else S.mk(
        "SoftGCN" if arm.endswith("GCN") else "SoftMLP")


@torch.inference_mode()
def export(model, arm, pt, batches, path):
    restored = make(arm)
    restored.load_state_dict(torch.load(pt, map_location="cpu", weights_only=True))
    if isinstance(model, torch.nn.Module):
        model.eval()
        restored.eval()
    payload = {}
    spread = err = 0.
    for b in batches:
        sid = b.plan.sample_id
        ij, s = score_candidate_chunks(model, b)
        bare = replace(b, plan=unlabeled(b.plan), pairs=b.pairs[:0], labels=b.labels[:0])
        check, rev = score_candidate_chunks(restored, bare, reverse=True)
        assert torch.equal(ij, check) and torch.isfinite(s).all()
        err = max(err, float((s-rev).abs().max()))
        tied, delta = org.tie_scores(s, b)
        spread = max(spread, delta)
        payload[sid+"_ids"] = np.array(b.plan.space_ids)
        payload[sid+"_pairs"] = ij.numpy()
        payload[sid+"_scores"] = tied.numpy()
        payload[sid+"_labels"] = candidate_labels(b, ij.numpy())
    assert err <= 1e-6
    with path.open("xb") as f:
        np.savez_compressed(f, **payload)
    return dict(max_twin_roundoff=spread, readback_reverse_unlabeled_max_delta=err)


def run_fold(k, out):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    folder = out/f"fold{k}"
    folder.mkdir()
    batches = features(k, folder)
    modes = {}
    for mode in ("base", "text", "full"):
        data = {part: [org.condition(b, mode) for b in rows] for part, rows in batches.items()}
        modes[mode] = data
    audit = {key: {b.plan.sample_id: org.diagnostics(b) for b in val["test"]} for key, val in modes.items()}
    write(folder/"checkpoint-paths.json", audit)
    print("PREPARED", k, flush=True)
    results = {}
    for seed in SEEDS:
        init = None
        for arm in ARMS:
            start = time.monotonic()
            mode = "base" if arm.startswith("Base") else "text" if arm == "TextMLP" else "full"
            tr, va, te = (modes[mode][part] for part in ("train", "val", "test"))
            torch.manual_seed(seed)
            net = make(arm)
            params = 0
            if isinstance(net, torch.nn.Module):
                vector = torch.nn.utils.parameters_to_vector(net.parameters()).detach()
                if init is None:
                    init = vector
                assert torch.equal(init, vector)
                params = vector.numel()
            epoch, history = fit(net, tr, va, C.CFG, seed, validation_ranking=Ranking(va))
            assert all(r["train_pairs"] == sum(len(b.labels) for b in tr) for r in history)
            if params:
                assert len(history) == 15 and epoch == 1+int(np.argmax(
                    [r["validation_budget"]["recall"] for r in history]))
            pt = folder/f"{arm}_{seed}.pt"
            with pt.open("xb") as f:
                torch.save(net.state_dict(), f)
            for use in ([arm, "Off"] if arm == "OrgGCN" else [arm]):
                if use == "Off":
                    net.arm = "SoftMLP"
                key = f"{use}_{seed}"
                path = folder/(key+".npz")
                checks = export(net, use, pt, te, path)
                results[key] = dict(checkpoint=pt.name, checkpoint_sha=sha(pt), prediction_sha=sha(path),
                                    best_epoch=epoch, history=history, parameters=params, fitted_as=arm,
                                    seconds=round(time.monotonic()-start, 2), **checks)
                write(folder/f"checkpoint-{key}.json", results[key])
            print("FIT", k, seed, arm, epoch, round(time.monotonic()-start, 1), flush=True)
    write(folder/"results.json", results)
    return k


def train(out):
    base = check_manifest()
    out.mkdir()
    files = [HERE/"organization.py", Path(__file__).resolve(), HERE/"checkpoint-03.json",
             BASE/"manifest.json", SOFT/"manifest.json", SOFT.parent/"experiment.py",
             ROOT/"datasets/splits.json", ROOT/"evaluation/relation_metrics.py",
             ROOT/"training/engine.py", ROOT/"evaluation/ranking_diagnostics.py",
             *(org.HERE.parent/"codex-gcn-independent-audit-1226"/s for s in
               ("evaluate.py", "mechanism.py", "inputs.py", "baseline_replay.py"))]
    write(out/"manifest.json", dict(outer_folds=base["outer_folds"], counts=base["counts"],
          config=C.CFG, seeds=SEEDS, arms=NAMES, node_extra=[*org.ROLES, "log_count", "share", *org.HISTORY],
          pair_extra=org.PAIR, versions=[sys.version, torch.__version__, np.__version__],
          sha256={str(f.relative_to(ROOT)): sha(f) for f in files}))
    with ProcessPoolExecutor(max_workers=5) as pool:
        done = list(pool.map(run_fold, range(5), [out]*5))
    write(out/"checkpoint-trained.json", dict(folds=done, neural_fits=75, frequencies=15, off=15))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--train", metavar="NEW_RUN")
    args = parser.parse_args()
    if args.train:
        target = (HERE/args.train).resolve()
        if target.parent != HERE or not __debug__:
            raise ValueError("Require new child directory and assertions")
        train(target)

# Offline evaluation and design export. The training entry above is also a standalone script.
from collections import Counter
import hashlib
import math


def checked(path, obj):
    ev.save(path, obj, path.exists())


def hit_endpoints(run, arm, rows, ref):
    """Only a selected positive counts. Retain the full boundary population in tie sampling."""
    n = 0
    for seed in SEEDS:
        for k in range(5):
            with np.load(run/f"fold{k}"/f"{arm}_{seed}.npz", allow_pickle=False) as data:
                for r in rows:
                    if r["seed"] != seed or r["fold"] != k:
                        continue
                    sid = r["sid"]
                    ij, ids, y = ref[sid]
                    true = y == 1
                    r["positive_endpoints"] = len(np.unique(ij[true]))
                    n += r["positive_endpoints"]
                    scores = data[sid+"_scores"]
                    for rate in ev.BUDGETS:
                        item = r[str(rate)]
                        _, above, boundary, slots = ev.rank_weights(scores, item["budget"])
                        touched = np.bincount(ij[above & true].ravel(), minlength=len(ids)) > 0
                        degrees = np.bincount(ij[boundary & true].ravel(), minlength=len(ids))
                        total = int(boundary.sum())
                        denom = math.comb(total, slots)
                        item["hit_nodes"] = float(touched.sum()) + sum(
                            count*(1-math.comb(total-int(d), slots)/denom)
                            for d, count in Counter(degrees[~touched]).items() if d)
    assert n == 28800


def audit_totals(run):
    parts = [read(run/f"fold{k}/checkpoint-paths.json") for k in range(5)]
    def pool(items):
        if isinstance(items[0], dict):
            return {k: pool([v[k] for v in items]) for k in items[0]}
        return sum(items)
    return {mode: {scope: pool([v for d in parts for v in d[mode].values() if v["n"] >= size])
                   for scope, size in (("all", 0), ("large", 100))} for mode in parts[0]}


def verify_run(run):
    assert read(run/"checkpoint-trained.json")["folds"] == list(range(5))
    manifest = read(run/"manifest.json")
    for key, digest in manifest["sha256"].items():
        p = ROOT/key
        if p.name == "run_study.py" and sha(p) != digest:
            prefix = p.read_bytes().split(b"\n# Offline evaluation and design export.")[0]
            assert hashlib.sha256(prefix).hexdigest() == digest
        elif run.name == "run01" and p == HERE/"organization.py":
            assert digest == "2cdf980d28295fddceecf00def4c797aa0570f92734aff0451e8b81cdf4ad61b"
        else:
            assert sha(p) == digest, key
    ds = C.ResearchDataset()
    checks = []
    for k in range(5):
        folder = run/f"fold{k}"
        receipt = read(folder/"checkpoint-inputs.json")
        sets = split(manifest["outer_folds"], k)
        assert receipt["sets"] == sets and receipt["prior_sha"] == sha(folder/"prior.json")
        assert receipt["stage_sha"] == sha(folder/"stage1/crossfit.json")
        proof = verify_sources(ds, sets, folder/"stage1")
        for name, model in proof["models"].items():
            assert receipt["crossfit"][name]["sources"] == sorted(model["train_sources"])
            assert receipt["crossfit"][name]["hold"] == model["held_samples"]
        checks.extend(read(folder/"results.json").values())
    return dict(max_prepool_spread=max(r["max_twin_roundoff"] for r in checks),
                reverse_max_delta=max(r["readback_reverse_unlabeled_max_delta"] for r in checks),
                params=sorted({r["parameters"] for r in checks}), runs=len(checks), inner_holdouts=15)


def evaluate(run):
    verification = verify_run(run)
    folds = check_manifest()["outer_folds"]
    groups = {i: g for g, ids in read(ROOT/"datasets/splits.json")["source_groups"].items() for i in ids}
    ref, metrics, rows, errors = {}, {}, {}, {}
    for arm, directory in (OLD | dict.fromkeys(NAMES, run)).items():
        m, r, _ = ev.replay(directory, arm, groups, folds, ref)
        if arm in OLD:
            errors[arm] = ev.compare_old(directory.parent, arm, m)
        hit_endpoints(directory, arm, r, ref)
        for label, size in (("all", 0), ("large", 100)):
            subset = [v for v in r if v["n"] >= size]
            for k in ("1", "4", "8"):
                m[label]["mean"][k]["hit_coverage"] = (
                    sum(x[k]["hit_nodes"] for x in subset)/sum(x["positive_endpoints"] for x in subset))
        metrics[arm], rows[arm] = m, r
        print(run.name, arm, [round(100*m["all"]["mean"][k]["recall"], 3)
                            for k in ("1", "4", "8")], flush=True)
    diffs = [("OrgMLP", b) for b in ("BaseMLP", "TextMLP", "SoftMLP", "OrgFrequency", "Frequency")]
    diffs.extend(("OrgGCN", b) for b in ("OrgMLP", "Off", "BaseGCN", "SoftGCN", "SoftMLP"))
    diffs.extend([("TextMLP", "BaseMLP"), ("BaseGCN", "BaseMLP"), ("SoftGCN", "SoftMLP")])
    paired = {a+"-"+b: {g: {str(k): ev.paired(rows[a], rows[b], k, g == "large")
                             for k in ev.BUDGETS} for g in ("all", "large")} for a, b in diffs}
    checked(run/"by_plan.json", rows)
    checked(run/"results.json", dict(models=metrics, paired=paired, checks=verification,
            reference_errors=errors, diagnostic=audit_totals(run), counts=C.EXPECTED,
            exploratory=True, selection="earliest max validation 1N; fractional ties"))
    checked(run/"checkpoint-evaluation.json", dict(metrics=sha(run/"results.json"),
            by_plan=sha(run/"by_plan.json"), reviewed_arms=list(metrics)))

def design_batch(run, request, evidence, fold=0):
    from offline import parse
    from training.predict_access import predict
    from encode_nodes_p1 import active_columns, feature_layout
    tax = read(ROOT/"datasets/taxonomy.json")
    _, lookup = feature_layout(tax)
    rows, refs = parse(request, tax["version"])
    for r in rows:
        active_columns(r, lookup, r["space_id"])
        group = evidence["departments"][refs[r["space_id"]]["group_id"]]["name"]
        # Only dedicated scopes qualify the name. No synthetic traffic or shared-service edges.
        for word in ("儿科", "急诊"):
            if group.startswith(word) and word not in r["name"]:
                r["name"] = word + r["name"]
    # Keep the brief's explicit business/zone estimates, unlike historical unknowns.
    nodes = [v | dict(scope=r["scope"], functional_zone=r["functional_zone"])
             for v, r in zip(org.inventory(rows), rows, strict=True)]
    ids = tuple(r["space_id"] for r in nodes)
    ds, idx, meta, sets, sources, _ = load(fold)
    folder = run/f"fold{fold}"
    state = replay.historical_state(C, ds, meta, sets["train"])
    pri = read(folder/"prior.json")
    assert sorted({sources[s] for s in sets["train"]}) == pri["sources"]
    prior = dict(nodes={(k if isinstance(k, str) else (k[0], tuple(k[1]))): v for k, v in pri["nodes"]},
                 pairs={(a, b): v for a, b, *v in pri["pairs"]})
    p = ResearchPlan("design", "", ids, C.ORG.encode_rows(nodes, idx), (), (), ())
    p = C.OLD.pure_proxy(p, {"nodes": nodes}, idx)
    static = S.static_case(dict(p=p, nodes=nodes), idx)
    first = np.load(folder/"stage1/outer_train.npy", allow_pickle=False)
    b = org.condition(org.batch_for(p, nodes, idx, state, prior, S.predict(static, first)))
    # Test compatibility with the actual frozen entry. Do not reuse its stable-ID tie policy.
    ref = predict(ROOT/"experiments/phase09-independent/frozen/20261207", request,
                  model_name="Frequency", budget=4*len(ids))
    assert (ref["nodes"], ref["scored_pairs"], ref["budget"]) == (116, 6670, 464)
    return b, nodes, refs, ref["checkpoint_sha256"]


def example(run):
    request, evidence = (read(HERE/file) for file in ("brief.json", "brief-evidence.json"))
    assert sha(HERE/"brief.json") == evidence["input_sha256"]
    assert sha(ROOT/evidence["source_document"]) == evidence["source_sha256"]
    b, nodes, refs, formal = design_batch(run, request, evidence)
    ids, folder = b.plan.space_ids, run/"fold0"
    receipts = read(folder/"results.json")
    scores, hashes = [], []
    for seed in SEEDS:
        name = f"OrgMLP_{seed}"
        weight = folder/(name+".pt")
        assert sha(weight) == receipts[name]["checkpoint_sha"]
        hashes.append(sha(weight))
        model = make("OrgMLP")
        model.load_state_dict(torch.load(weight, map_location="cpu", weights_only=True))
        ij, s = score_candidate_chunks(model.eval(), b)
        scores.append(org.tie_scores(s, b)[0].numpy())
    z = np.mean(scores, axis=0, dtype=np.float64)
    budget = 4*len(ids)
    w, above, boundary, slots = ev.rank_weights(z, budget)
    assert abs(w.sum()-budget) < 1e-7
    categories = (("logistics", {"dirty", "logistics", "clean"}), ("medical_technical", {"tech"}),
                  ("pharmacy", {"pharmacy"}), ("waiting", {"wait"}), ("staff", {"staff"}),
                  ("public", {"traffic", "public"}))
    intent = [org.roles(r) for r in nodes]
    cand = []
    for k in np.flatnonzero(w > 0):
        i, j = ij[k].tolist()
        tags = [cat for cat, rs in categories if (intent[i] | intent[j]) & rs]
        cand.append(dict(from_id=ids[i], to_id=ids[j], relation="access", logit=float(z[k]),
                         role_context=tags, relation_category=tags[0] if tags else "other",
                         candidate_rank=1+int((z > z[k]).sum()), cutoff_selection_weight=float(w[k]),
                         status="unconfirmed_candidate_not_a_door"))
    cand.sort(key=lambda x: x["candidate_rank"])
    assert len({frozenset((v["from_id"], v["to_id"])) for v in cand}) == len(cand)
    coverage = ev.expected_node_coverage(ij.numpy(), len(ids), above, boundary, slots)/len(ids)
    graph = dict(model="MLP", architecture="OrgMLP", feature_protocol="organization-inventory/1",
                 status="scored", offline_only=True, fold=0, seeds=list(SEEDS), checkpoint_sha256=hashes,
                 taxonomy_version=request["taxonomy_version"], input_sha256=evidence["input_sha256"],
                 source_sha256=evidence["source_sha256"], design_intent=evidence["design_intent"],
                 use="Uncalibrated mean logit. Tied alternatives share rank and budget. No confirmed doors.",
                 input="Purpose, use, stated zone/scope and dedicated pediatric/emergency business context. "
                       "Brief intent retained separately, no constraint solving or inferred corridor instances.",
                 rooms=[dict(id=i, name=r["name"], roles=sorted(rs), **refs[i])
                        for i, r, rs in zip(ids, nodes, intent)],
                 nodes=len(ids), scored_pairs=len(z), budget=budget, expected_coverage=coverage,
                 cutoff_slots=slots, cutoff_pool=int(boundary.sum()), candidates=cand)
    checked(run/"Topology-brief-116.json", graph)
    checked(run/"checkpoint-design.json", dict(model="OrgMLP", fold=0, formal_input_check=formal,
            graph_sha256=sha(run/"Topology-brief-116.json"), candidates=len(cand), budget=budget,
            unconfirmed=True, live_registration=False))


def instance_check(run):
    """Rebuild every outer prediction from unlabeled inputs, then intersect with truth."""
    from contextlib import ExitStack
    from pair_model import attach
    mods, _, _ = replay.load_experiments()
    ds, idx, meta, folds, _, _ = C.load_all()
    current = {}
    for sid, r in meta.items():
        nodes = org.inventory(r["nodes"])
        p = C.OLD.pure_proxy(unlabeled(r["p"]), {"nodes": nodes}, idx)
        current[sid] = dict(r, nodes=nodes, p=p)
    cases = {}
    for k, tests in enumerate(folds):
        sets = split(folds, k)
        folder = run/f"fold{k}"
        old = replay.make_fold(k, mods, ds, idx, meta, folds)
        state = replay.historical_state(C, ds, current, sets["train"])
        donors = {i: org.observe(meta[i] | {"nodes": current[i]["nodes"]}) for i in sets["train"]}
        prior = org.fit_prior(donors, {s: ds.source_group(s) for s in meta}, sets["train"], tests)
        saved = read(folder/"prior.json")
        assert saved["pairs"] == [[*key, *v] for key, v in sorted(prior["pairs"].items())]
        first = np.load(folder/"stage1/outer_train.npy", allow_pickle=False)
        with ExitStack() as stack:
            def archive(f):
                return stack.enter_context(np.load(f, allow_pickle=False))
            z0 = archive(SOFT/f"fold{k}/stage1/crossfit_scores.npz")
            z1 = archive(folder/"stage1/crossfit_scores.npz")
            models = {}
            for arm in ("OrgMLP", "OrgGCN"):
                for seed in SEEDS:
                    m = make(arm)
                    m.load_state_dict(torch.load(folder/f"{arm}_{seed}.pt", weights_only=True, map_location="cpu"))
                    models[arm, seed] = m.eval(), archive(folder/f"{arm}_{seed}.npz")
            for sid in tests:
                row = current[sid]
                static = S.static_case({"p": row["p"], "nodes": row["nodes"]}, idx)
                ij, z = S.predict(static, first)
                assert np.array_equal(ij, z1[sid+"_pairs"]) and np.array_equal(z, z1[sid+"_logits"])
                bare = org.batch_for(row["p"], row["nodes"], idx, state, prior, (ij, z))
                full, text = org.condition(bare), org.condition(bare, "text")
                for m, file in models.values():
                    _, scores = score_candidate_chunks(m, full)
                    actual = org.tie_scores(scores, full)[0].numpy()
                    assert np.array_equal(actual, file[sid+"_scores"])
                b, _ = old[sid]
                attach(b, ij, z0[sid+"_logits"], [q["type"] for q in meta[sid]["nodes"]], org.X.T.RT)
                _, old_cls, before, _ = org.mechanism.signatures(b, ij, S)
                c = full.pair_features
                now = np.bincount(c.twin)[c.twin] > 1
                adj = (c.rule.numpy() > 0) | (c.softbits[:, :, 6].numpy() > 0)
                walk2 = adj | (adj.astype(float) @ adj > 0)
                reach = walk2[tuple(ij.T)]
                old_repeat = np.bincount(old_cls)[old_cls] > 1
                new_repeat = np.bincount(c.classes)[c.classes] > 1
                assert np.array_equal(c.twin, text.pair_features.twin)
                # No historical labels have been read for inference. Begin diagnostic intersection.
                y = file[sid+"_labels"]
                cases[sid] = dict(n=len(now), old_twins=int(before.sum()), current_twins=int(now.sum()),
                    old_to_unique=int((before & ~now).sum()), unique_to_repeated=int((now & ~before).sum()),
                    newly_unique_positives=int(((y == 1) & old_repeat & ~new_repeat).sum()),
                    newly_repeated_positives=int(((y == 1) & ~old_repeat & new_repeat).sum()),
                    one_two_steps=int(reach.sum()), reachable_pos=int((reach & (y == 1)).sum()),
                    reachable_neg=int((reach & (y == 0)).sum()), reachable_unknown=int((reach & (y < 0)).sum()))
        print("UNLABELED REPLAY", k, flush=True)
    sums = {scope: dict(sum((Counter(v) for v in cases.values() if v["n"] >= size), Counter()))
            for scope, size in (("all", 0), ("large", 100))}
    assert sums["all"]["old_twins"] == 8716 and sums["large"]["old_twins"] == 6669
    checked(run/"checkpoint-instances.json", dict(cases=cases, totals=sums, predictions=660,
            all_identical=True, stage1_recomputed=True, text_full_same_partition=True))


if __name__ == "__main__" and not args.train:
    torch.set_num_threads(1)
    for directory in ("run01", "run02"):
        evaluate(HERE/directory)
    example(HERE/"run02")
    instance_check(HERE/"run02")
