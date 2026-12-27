"""Optional local inference for a normalized pre-design room list. No production registration."""
from collections import defaultdict
import argparse
import hashlib
import json
import sys

import numpy as np
import torch

from inputs import C, S, X, SEEDS, SOFT, ROOT, HERE, read, sha, write, check_manifest, score_candidate_chunks
from pair_model import PairNet, attach
from topology import A, STATUS, source_metadata, validate_graph
from training.data import ResearchPlan

FIELDS = ("type", "level", "scope", "known", "functional_zone")
RUN = HERE/"run01"


def parse(request, version):
    if set(request) != {"taxonomy_version", "spaces"} or request["taxonomy_version"] != version:
        raise ValueError("Expected matching taxonomy_version and spaces only")
    rows, mapping = [], {}
    if not 2 <= len(request["spaces"]) <= 1024:
        raise ValueError("Expected 2 to 1024 physical room instances")
    for item in request["spaces"]:
        if set(item) - {"id", "name", "semantics", "group_id", "room_id", "node_id"}:
            raise ValueError("Unexpected instance field")
        if set(item["semantics"]) != set(FIELDS):
            raise ValueError("Expected the five normalized semantic fields")
        ident = item["id"]
        if not isinstance(ident, str) or not ident or ident.startswith("virtual:") or ident in mapping:
            raise ValueError("Invalid or duplicate instance ID")
        if not isinstance(item["name"], str) or any(not isinstance(v, str) for v in item["semantics"].values()):
            raise ValueError("Use strings for design name and semantic codes")
        refs = {k: item[k] for k in ("group_id", "room_id", "node_id") if k in item}
        if any(v is not None and not isinstance(v, str) for v in refs.values()):
            raise ValueError("Expected optional ID strings")
        mapping[ident] = refs
        rows.append(dict(space_id=ident, name=item["name"], **item["semantics"]))
    return sorted(rows, key=lambda x: x["space_id"]), mapping


def load_state():
    if not __debug__:
        raise RuntimeError("Use the interpreter with assertions enabled")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    manifest = read(RUN/"manifest.json")
    for p, digest in manifest["sha256"].items():
        if sha(ROOT/p) != digest:
            raise ValueError("Training asset changed: " + p)
    base = check_manifest()
    ds, index, meta, folds, _, _ = C.load_all()
    assert base["input_hashes"] == {i: v["hashes"] for i, v in meta.items()}
    assert folds == manifest["outer_folds"]
    fold = RUN/"fold0"
    train = sorted(sum(folds[2:], []))
    assert train == read(fold/"data.json")["sets"]["train"]
    stage = SOFT/"fold0/stage1"
    assert sha(stage/"crossfit.json") == read(fold/"data.json")["stage_sha"]
    assert train == read(stage/"crossfit.json")["models"]["outer_train"]["train_samples"]
    metadata = source_metadata(0, folds[0])
    metadata["stage1"].pop("prediction_npz_sha256")  # new request has no archived predictions
    first = np.load(stage/"outer_train.npy", allow_pickle=False)
    name = f"PairGCN_{SEEDS[0]}"
    pt = fold/(name+".pt")
    assert sha(pt) == read(fold/"results.json")[name]["checkpoint_sha"]
    net = PairNet("PairGCN")
    net.load_state_dict(torch.load(pt, map_location="cpu", weights_only=True))
    metadata.update(checkpoint_sha256=sha(pt), mode="offline_design_only", status="scored",
                    candidate_status=STATUS, selection="covered_quota_pre_registered_v1",
                    score_meaning="Uncalibrated access logit. Review required; no door is authorized.",
                    group_meaning="Brief IDs are metadata only. Prior group IDs are design hypotheses.")
    def history(field):
        return [(meta[i]["p"], ds.source_group(i), meta[i][field]) for i in train]
    hist = C.OLD.hist_fit(history("geo"))
    org = C.ORG.profile_fit(history("org"))
    st = C.fitted(C.hist_by_source(train, {i: meta[i]["nodes"] for i in train},
                                   {i: meta[i]["original"] for i in train}, ds))
    return (metadata, first, net.eval(), index, hist, org, st), meta, folds[0]


@torch.inference_mode()
def score(request, state):
    metadata, first, net, index, hist, org, st = state
    rows, mapping = parse(request, metadata["taxonomy_version"])
    ids = tuple(r["space_id"] for r in rows)
    p = ResearchPlan("design", "A", ids, C.ORG.encode_rows(rows, index), (), (), ())
    p = C.OLD.pure_proxy(p, {"nodes": rows}, index)
    static = S.static_case(dict(p=p, nodes=rows), index)
    pairs, z = S.predict(static, first)
    b, _ = C.ORG.hierarchical(p, C.OLD.hist_features(p, hist), C.ORG.profile(p, org), rows, st, index)
    graph, enriched = C.graph_v2(rows, rows, st)
    b, _ = X.T.make_typed(b, graph)
    b, _ = X.enrich(b, graph, enriched)
    attach(b, pairs, z, [r["type"] for r in rows], X.T.RT)
    ij, scores = score_candidate_chunks(net, b)
    assert np.array_equal(ij.numpy(), pairs) and torch.isfinite(scores).all()
    return graph, np.array(ids), pairs, scores.numpy(), mapping


def predict(request, state=None):
    if state is None:
        state = load_state()[0]
    graph, ids, ij, scores, mapping = score(request, state)
    orders, cat = A.env["orderings"](scores, ij, ids, SEEDS[0], dict(graph, sample_id="design"))
    n = len(ids)
    pick, stages = A.allocate(orders, cat, ij, n, min(n*4, len(scores)))
    rank = np.empty(len(ij), int)
    rank[orders["global"]] = np.arange(1, len(ij)+1)
    links = defaultdict(list)
    for e in graph["hierarchy_edges"]:
        if e["source"] in mapping:
            links[e["source"]].append(e["target"])
    covered = set(ij[pick].ravel().tolist())
    receipt = dict(state[0], nodes=n, budget=len(pick), scored_pairs=len(scores),
                   input_sha256=hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest(),
                   candidate_node_coverage=len(covered)/n,
                   isolated_node_ids=[s for k, s in enumerate(ids) if k not in covered],
                   organization_virtual_nodes=graph["virtual_nodes"],
                   design_prior_hierarchy_relations=graph["hierarchy_edges"],
                   design_prior_room_relations=graph["room_edges"],
                   hard_constraints=dict(provided=False, rules=[]),
                   rooms=[dict(graph["rooms"][s], id=s, prior_group_ids=sorted(set(links[s])),
                               semantic_provenance=graph["semantic_completion"][s], **mapping[s]) for s in ids],
                   candidates=[dict(from_id=ids[ij[t, 0]], to_id=ids[ij[t, 1]], relation="access",
                                    logit=float(scores[t]), candidate_rank=k, global_score_rank=int(rank[t]),
                                    relation_category=A.CATS[cat[t]], selection_reason=reason, status=STATUS)
                               for k, (t, reason) in enumerate(zip(pick, stages, strict=True), 1)])
    validate_graph(receipt, ids, ij, scores, pick, orders["global"])
    return receipt


def selftest():
    state, meta, test = load_state()
    results = {}
    with np.load(RUN/f"fold0/PairGCN_{SEEDS[0]}.npz", allow_pickle=False) as ref:
        for sid in test:
            req = dict(taxonomy_version=state[0]["taxonomy_version"], spaces=[
                dict(id=q["space_id"], name=q["name"], semantics={k: q[k] for k in FIELDS})
                for q in meta[sid]["nodes"]])
            _, ids, ij, sc, _ = score(req, state)
            assert np.array_equal(ref[sid+"_ids"], ids) and np.array_equal(ref[sid+"_pairs"], ij)
            assert np.array_equal(sc, ref[sid+"_scores"])
            receipt = predict(req, state)
            req["spaces"][0].update(group_id="test_group", room_id="test_room")
            updated = predict(req, state)
            assert receipt["candidates"] == updated["candidates"]
            assert next(r for r in updated["rooms"] if r["id"] == req["spaces"][0]["id"])["group_id"] == "test_group"
            results[sid] = dict(n=len(ids), candidates=len(sc), budget=receipt["budget"], max_delta=0)
    for field in ("actual_edges", "geometry", "observed_region_ids"):
        bad = dict(req, spaces=[dict(req["spaces"][0], **{field: []}), *req["spaces"][1:]])
        try:
            parse(bad, state[0]["taxonomy_version"])
        except ValueError:
            continue
        raise AssertionError(field)
    result = dict(cases=results, group_metadata_invariance=True, forbidden_fields_rejected=True,
                  tie_key="design for new requests, archived case ID for OOF graphs")
    target = HERE/"offline_check.json"
    if target.exists():
        assert read(target) == result
    else:
        write(target, result)
    print("Offline inference matched", len(test), "held-out cases and", sum(v["candidates"] for v in results.values()), "scores")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    if parser.parse_args().selftest:
        selftest()
    else:
        json.dump(predict(json.load(sys.stdin)), sys.stdout, ensure_ascii=False, allow_nan=False)
