"""Replay archived 4N policies and export unconfirmed out-of-fold candidate receipts."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parent
ROOT = EXPERIMENTS.parent
ARCHIVE = EXPERIMENTS / "topology-candidate-allocation-v1"
QUERY = EXPERIMENTS / "query-path-convolution-v1" / "run01"
SOFT = EXPERIMENTS / "crossfit-soft-prior-v1" / "run01"
RUN = HERE / "run01"
DATA = ROOT / "datasets"
GRAPHS = HERE / "graphs"
OUTPUT = HERE / "topology.json"
SEEDS = (20261207, 20261208, 20261209)
POLICIES = ("global", "typed_RRF", "covered_quota")
STATUS = "unconfirmed_candidate_not_a_door"
SIZES = ("all", "large")


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verified_json(path, obj, verify):
    if not verify:
        with path.open("x", encoding="utf8") as f:
            json.dump(obj, f, ensure_ascii=False, allow_nan=False, indent=2)
    data = read(path)
    check(data == obj, f"Replay or readback mismatch: {path}")
    return data


def policy_module():
    spec = importlib.util.spec_from_file_location("allocation_replay", ARCHIVE / "experiment.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


A = policy_module()


def source_metadata(fold, test_ids):
    stage = SOFT / f"fold{fold}" / "stage1"
    run = read(RUN / "manifest.json")
    meta = read(stage / "crossfit.json")
    ref = meta["models"]["outer_train"]
    check(sha(stage / "outer_train.npy") == ref["weight_sha"], "Stage-one weights changed")
    check(sha(stage / "crossfit_scores.npz") == meta["prediction_sha"], "Stage-one scores changed")
    check(all(meta["case_model"][sid] == "outer_train" for sid in test_ids), "Bad test source")
    check({A.groups[sid] for sid in test_ids}.isdisjoint(ref["train_sources"]), "Overlapping sources")
    split = read(DATA / "splits.json")
    return dict(
        model="GCN", architecture="PairGCN", feature_protocol="independent-pair-gcn-1226/offline-v1",
        node_features=153, source_context_features=165, pair_features=47,
        propagation_channels=run["channels"], model_version=run["model"],
        seed=SEEDS[0], fold=fold, training_plan_count=len(ref["train_samples"]),
        training_source_count=len(ref["train_sources"]), taxonomy_version=read(DATA / "taxonomy.json")["version"],
        prior_version="corrected_hierarchical_v1", dataset_version=split["format"],
        data_manifest_sha256=sha(DATA / "manifest.json"), split_sha256=sha(DATA / "splits.json"),
        freeze_run_sha256=sha(RUN / "manifest.json"),
        stage1=dict(run="crossfit-soft-prior-v1/run01", version=sha(SOFT / "manifest.json"),
                    fit="outer_train", checkpoint_sha256=ref["weight_sha"],
                    prediction_npz_sha256=meta["prediction_sha"]),
    )


def build_graph(doc, ids, pairs, scores, categories, order, selected, reasons, metadata):
    """No access labels, coordinates, review outcomes or completed geometry enter the export."""
    n = len(ids)
    all_ids = ids.tolist()
    groups = defaultdict(list)
    for edge in doc["hierarchy_edges"]:
        if edge["source"] in doc["rooms"]:
            groups[edge["source"]].append(edge["target"])
    rooms = [dict(doc["rooms"][key], id=key, prior_group_ids=sorted(set(groups[key])),
                  semantic_provenance=doc["semantic_completion"].get(key, {})) for key in all_ids]
    inv = np.empty(len(order), dtype=int)
    inv[order] = np.arange(1, len(order) + 1)
    candidates = []
    for rank, (index, why) in enumerate(zip(selected, reasons, strict=True), 1):
        a, b = pairs[index]
        candidates.append(dict(
            from_id=all_ids[a], to_id=all_ids[b], relation="access", logit=float(scores[index]),
            global_score_rank=int(inv[index]), candidate_rank=rank, relation_category=A.CATS[categories[index]],
            selection_reason=why, status=STATUS,
        ))
    covered = set(pairs[selected].ravel().tolist())
    return dict(
        metadata, case_id=doc["sample_id"], source_group=A.groups[doc["sample_id"]],
        mode="out_of_fold_offline_review", candidate_status=STATUS,
        score_meaning="Uncalibrated logit for ranking within this model. No confirmed door or permission.",
        selection="covered_quota_pre_registered_v1", selection_counts=dict(Counter(reasons)),
        budget=len(selected), nodes=n, scored_pairs=len(scores), prior_edges=len(doc["room_edges"]),
        candidate_node_coverage=len(covered)/n,
        isolated_node_ids=[key for i, key in enumerate(all_ids) if i not in covered],
        rooms=rooms, organization_virtual_nodes=doc["virtual_nodes"],
        design_prior_room_relations=doc["room_edges"], design_prior_hierarchy_relations=doc["hierarchy_edges"],
        group_meaning="Inferred design priors only. Bind actual brief instance and group IDs before use.",
        hard_constraints=dict(provided=False, rules=[], source=None),
        unselected_candidate_pairs=dict(count=len(scores)-len(selected), status="unreviewed_not_negative"),
        actual_access_labels_included=False, actual_geometry_included=False, candidates=candidates,
    )


def validate_graph(graph, ids, pairs, scores, selected, order):
    rooms = {r["id"] for r in graph["rooms"]}
    virtual = {v["id"] for v in graph["organization_virtual_nodes"]}
    check(rooms == set(ids) and len(rooms) == graph["nodes"] and not rooms & virtual, "ID mismatch")
    check(all(set(room["prior_group_ids"]) <= virtual for room in graph["rooms"]), "Unknown group")
    for kind in ("design_prior_room_relations", "design_prior_hierarchy_relations"):
        allowed = rooms if kind == "design_prior_room_relations" else rooms | virtual
        check(all({e["source"], e["target"]} <= allowed for e in graph[kind]), "Unknown prior endpoint")
    edges = graph["candidates"]
    check(len(edges) == graph["budget"] == min(4*len(rooms), len(pairs)), "Budget mismatch")
    seen = set()
    for rank, (edge, index) in enumerate(zip(edges, selected, strict=True), 1):
        pair = edge["from_id"], edge["to_id"]
        check(pair == tuple(ids[pairs[index]]) and pair not in seen, "Invalid candidate endpoints")
        check(edge["candidate_rank"] == rank and order[edge["global_score_rank"]-1] == index, "Rank error")
        check(edge["logit"] == float(scores[index]) and edge["status"] == STATUS, "Invalid score or claim")
        seen.add(pair)
    covered = {key for pair in seen for key in pair}
    check(rooms - covered == set(graph["isolated_node_ids"]), "Wrong isolates")
    check(len(covered)/len(rooms) == graph["candidate_node_coverage"], "Wrong coverage")


def selection_row(scores, pairs, y, ids, doc, seed, fold, name):
    """Assign on scores alone, then evaluate all policies on the same labels."""
    n = len(ids)
    budget = min(4*n, len(y))
    orders, cat = A.env["orderings"](scores, pairs, ids, seed, doc)
    chosen, stages = A.allocate(orders, cat, pairs, n, budget)
    choices = {"global": orders["global"][:budget], "typed_RRF": A.env["select"](orders, cat, "typed_RRF", budget),
               "covered_quota": chosen, "page30": chosen[:30], "page80": chosen[:80]}
    positive_nodes = len(np.unique(pairs[y == 1]))
    records = []
    for strategy, pick in choices.items():
        check(len(pick) == len(np.unique(pick)), "Duplicate 4N edge")
        row = A.stat(y, pairs, cat, pick, n)
        records.append(dict(
            model=name, strategy=strategy, seed=seed, fold=fold, sid=doc["sample_id"],
            source=A.groups[doc["sample_id"]], positive_nodes=positive_nodes,
            hit_nodes=len(np.unique(pairs[pick[y[pick] == 1]])), **row,
        ))
    return records, (cat, orders["global"], chosen, stages)


def aggregate(rows):
    counts = {key: sum(r[key] for r in rows) for key in (
        "positive", "tp", "fp", "unknown", "rooms", "budget", "covered", "positive_nodes", "hit_nodes")}
    c = counts
    cats = {}
    for index, name in enumerate(A.CATS):
        q = {key: sum(r["categories"][index][key] for r in rows) for key in ("positive", "tp", "candidates")}
        cats[name] = dict(q, share=q["candidates"]/c["budget"], recall=q["tp"]/q["positive"] if q["positive"] else None)
    return dict(
        counts, recall=c["tp"]/c["positive"], node_coverage=c["covered"]/c["rooms"],
        known_precision=c["tp"]/(c["tp"]+c["fp"]), unknown_share=c["unknown"]/c["budget"],
        hit_node_coverage=c["hit_nodes"]/c["positive_nodes"], categories=cats,
        hub_share=sum(r["budget"]*r["hub_share"] for r in rows)/c["budget"],
    )


def paired(rows_a, rows_b):
    """Source-cluster bootstrap. Each sampled source retains all plans and three seeds."""
    def totals(rows):
        groups = defaultdict(lambda: np.zeros(6))
        for r in rows:
            groups[r["source"]] += [r[k] for k in ("tp", "positive", "covered", "rooms", "hit_nodes", "positive_nodes")]
        return groups

    a, b = totals(rows_a), totals(rows_b)
    check(a.keys() == b.keys(), "Unpaired groups")
    x, y = (np.stack([q[g] for g in sorted(a)]) for q in (a, b))
    check(np.array_equal(x[:, 1::2], y[:, 1::2]), "Unpaired denominators")
    draws = np.random.default_rng(SEEDS[0]).integers(0, len(a), (2000, len(a)))
    def difference(u, v):
        return (u[..., ::2] - v[..., ::2]) / u[..., 1::2]

    delta = difference(x.sum(axis=0), y.sum(axis=0))
    ci = np.quantile(difference(x[draws].sum(axis=1), y[draws].sum(axis=1)), [.025, .975], axis=0)
    return {metric: dict(delta=float(delta[i]), ci95=ci[:, i].tolist(), sources=len(a))
            for i, metric in enumerate(("recall", "node_coverage", "hit_node_coverage"))}



def summarize(records, arms):
    groups = defaultdict(list)
    for row in records:
        for scope in SIZES if row["rooms"] >= 100 else ("all",):
            groups[row["model"], row["strategy"], scope].append(row)
    out = {arm: {strategy: {scope: aggregate(groups[arm, strategy, scope]) for scope in SIZES}
                 for strategy in (*POLICIES, "page30", "page80")} for arm in arms}
    contrasts = {}
    for arm in arms:
        for policy in POLICIES:
            key = f"{arm}/{policy} - {arm}/global"
            if policy != "global":
                contrasts[key] = {s: paired(groups[arm, policy, s], groups[arm, "global", s]) for s in SIZES}
            if arm == "PairGCN":
                key = f"{arm}/{policy} - ContextMLP/{policy}"
                contrasts[key] = {s: paired(groups[arm, policy, s], groups["ContextMLP", policy, s]) for s in SIZES}
    return out, contrasts


def check_reference(row, reference):
    ref = reference[row["sid"], row["seed"], row["strategy"]]
    for key in ("fold", "source", "rooms", "budget", "positive", "tp", "fp", "unknown", "covered", "categories"):
        check(row[key] == ref[key], f"Archive replay mismatch {key} in {row['sid']}")


def run(query_only=False, verify=False):
    arms = {"QueryPath": QUERY}
    folds = read(QUERY / "manifest.json")["outer_folds"]
    check(folds == read(SOFT / "manifest.json")["outer_folds"], "Prior splits differ")
    if not query_only:
        arms.update(ContextMLP=RUN, PairGCN=RUN)
        check(read(RUN / "complete.json")["folds"] == list(range(5)), "Incomplete training")
        manifest = read(RUN / "manifest.json")
        check(manifest["outer_folds"] == folds and manifest["seeds"] == list(SEEDS), "New splits or seeds differ")
        for name, digest in manifest["sha256"].items():
            check(sha(ROOT / name) == digest, f"Training asset differs: {name}")
        if not verify:
            check(not OUTPUT.exists(), "Existing topology.json, use --check to verify")
            GRAPHS.mkdir(exist_ok=False)
    old = read(ARCHIVE / "summary.json")
    reference = {(r["sid"], r["seed"], r["strategy"]): r for r in old["rows"]
                 if r["model"] == "QueryPath" and r["k"] == 4}
    check(len(reference) == 990, "Archived reference size differs")
    records, signatures, exports = [], {}, {}
    for k, test in enumerate(folds):
        if not query_only:
            provenance = source_metadata(k, test)
        docs = {}
        for sid in test:
            path = A.BASE / f"fold{k}" / "graphs" / f"{sid}.json"
            docs[sid] = read(path) | dict(sample_id=sid, graph_sha256=sha(path))
        for arm, folder in arms.items():
            location = folder / f"fold{k}"
            results = read(location / "results.json")
            for seed in SEEDS:
                tag = f"{arm}_{seed}"
                file = location / f"{tag}.npz"
                meta = results[tag]
                check(sha(file) == meta["prediction_sha"] and sha(file.with_suffix(".pt")) == meta["checkpoint_sha"],
                      f"Checkpoint or score file changed: {tag}")
                with np.load(file, allow_pickle=False) as archive:
                    check({key[:-7] for key in archive.files if key.endswith("_scores")} == set(test),
                          f"Unexpected test membership {arm} fold {k}")
                    for sid in test:
                        doc = docs[sid]
                        ids, pairs, y, scores = (archive[f"{sid}_{key}"] for key in ("ids", "pairs", "labels", "scores"))
                        check(np.array_equal(pairs, np.stack(np.triu_indices(len(ids), 1), axis=1)), "Incomplete pairs")
                        check(ids.tolist() == doc["ids"] and len(set(ids)) == len(ids), "Room ID disagreement")
                        check(np.isfinite(scores).all() and np.isin(y, (-1, 0, 1)).all(), "Invalid scores or labels")
                        # Pair and ID order already checked above. Compare labels independent of integer width.
                        sig = hashlib.sha256(y.astype(np.int8).tobytes()).hexdigest()
                        check(signatures.setdefault(sid, sig) == sig, f"Labels or pairs differ: {sid}")
                        part, selection = selection_row(scores, pairs, y, ids, doc, seed, k, arm)
                        if arm == "QueryPath":
                            for row in part:
                                if row["strategy"] in POLICIES:
                                    check_reference(row, reference)
                        records.extend(part)
                        if seed != SEEDS[0] or arm != "PairGCN":
                            continue
                        data = dict(provenance, source_graph_sha256=doc["graph_sha256"],
                                    checkpoint_sha256=meta["checkpoint_sha"], prediction_npz_sha256=meta["prediction_sha"])
                        graph = build_graph(doc, ids, pairs, scores, *selection, data)
                        path = GRAPHS / f"Topology-case-{sid}.json"
                        loaded = verified_json(path, graph, verify)
                        validate_graph(loaded, ids, pairs, scores, selection[2], selection[1])
                        exports[sid] = dict(path=path.relative_to(HERE).as_posix(), sha256=sha(path),
                                            nodes=len(ids), budget=loaded["budget"], fold=k, seed=seed)
        print(f"fold {k} complete: {len(records)} rows", flush=True)
    check(len(signatures) == 110 and len(records) == 110*3*5*len(arms), "Incomplete replay")
    models, comparisons = summarize(records, arms)
    for name, values in models.items():
        print(name, {key: [round(100*v["all"][m], 3) for m in ("recall", "node_coverage", "hit_node_coverage")]
                     for key, v in values.items()})
    if not query_only:
        check(len(exports) == 110 and sum(a["nodes"] for a in exports.values()) == 10356, "Incomplete graphs")
        check(len(list(GRAPHS.glob("*.json"))) == 110, "Unexpected graph file")
        output = dict(
            budget="min(4N, all pairs)", seeds=list(SEEDS), models=models, comparisons=comparisons, graphs=exports,
            graph_model="PairGCN", graph_seed=SEEDS[0], graph_selection="covered_quota",
            hit_node_coverage="Nodes incident to a retrieved positive / nodes incident to any confirmed positive",
            page_note="Simulated prefix of covered_quota before filtering. No online consumption observed.",
            bootstrap="2000 draws of paired source groups, seeded 20261207, pooled counts over all three seeds",
            querypath_reference_rows_verified=len(reference), archive_sha256=sha(ARCHIVE / "summary.json"),
            allocation_sha256=sha(ARCHIVE / "experiment.py"),
            ranking_sha256=sha(EXPERIMENTS / "candidate-retrieval-v1" / "replay.py"),
            code_sha256=sha(Path(__file__)), rows=records,
        )
        verified_json(OUTPUT, output, verify)
        print(f"Verified {len(exports)} graphs and {len(reference)} prior rows", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--query-only", action="store_true", help="In-memory archived QueryPath replay only")
    modes.add_argument("--check", action="store_true", help="Recompute and read back existing exports without writing")
    args = parser.parse_args()
    run(args.query_only, args.check)
