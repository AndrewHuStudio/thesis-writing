"""Anonymous inventory and non-access relation proposals for the frozen floor reader."""
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import os
import sys

for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[var] = "1"

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "codex-gcn-organization-1226"
sys.path.insert(0, str(PREV))
import run_study as prev
import organization as org
from inputs import C, S, ROOT, BASE, SEEDS, sha, read, write, split, candidate_labels
from build import CLINICAL, SUPPORT, CIRC

KINDS = ("服务归属", "同业务", "需要联系", "可共享", "限制")


def anonymous(rows):
    """Pass only a use and an opaque join key. Do not clean or tokenize historical names."""
    return org.inventory([dict(space_id=r["space_id"], type=r["type"], name="用途") for r in rows])


def regions(types, observed):
    """A donor. Condition on both ends having original region records; never impute a negative."""
    counts = defaultdict(Counter)
    members = [(t, set(o)) for t, o in zip(types, observed, strict=True) if o and t != "unknown"]
    for j, (b, right) in enumerate(members):
        for a, left in members[:j]:
            counts[tuple(sorted((a, b)))][bool(left & right)] += 1
    # Remove the background probability that any two recorded spaces share a region.
    # A floor with a single all-encompassing region supplies no pair-specific signal.
    base = sum(v[True] for v in counts.values()) / max(1, sum(v.total() for v in counts.values()))
    return {k: (v[True] / v.total(), base) for k, v in counts.items()}


def fit_links(donors, sources, train, held):
    if set(map(sources.get, train)) & set(map(sources.get, held)):
        raise ValueError("Same source appears on both sides")
    table = defaultdict(lambda: defaultdict(list))
    for sid in train:
        for k, v in donors[sid].items():
            table[k][sources[sid]].append(v)
    result = {}
    for key, by_source in table.items():
        a = np.array([np.mean(x, axis=0) for x in by_source.values()])
        if len(a) >= 3:
            diff = a[:, 0] - a[:, 1]
            result[key] = dict(mean=float(a[:, 0].mean()), background=float(a[:, 1].mean()),
                               lift=float(diff.mean()), sources=len(a),
                               together=int((diff > 0).sum()), separate=int((diff < 0).sum()))
    return result


CLINIC = CLINICAL - {"isolation"}
FRONT = {"triage", "registration", "hall", "pharmacy_counter", "patient_preparation"}
TEAM = {"nurse_station", "staff_support", "medication_preparation"}
SHARED = {"examination", "imaging", "laboratory", "pharmacy", "pharmacy_counter"}
REVIEW = {"isolation", "waste_handling", "sterile_supply", "operating_room"}


def hypotheses(a, b, evidence):
    """Role cues route observed regional associations, not room-level assignments."""
    def between(left, right):
        return (a in left and b in right) or (b in left and a in right)

    if "unknown" in (a, b) or not evidence:
        return np.zeros(5)
    local = max(0., evidence["lift"]) if evidence["together"] >= 3 else 0.
    apart = max(0., -evidence["lift"]) if evidence["separate"] >= 3 else 0.
    # Hall includes lobbies. Neither an actual waiting area nor a team is assigned.
    service = between(FRONT | TEAM, CLINIC)
    contact = between(CIRC | TEAM | {"triage", "patient_preparation"}, CLINIC | SUPPORT | FRONT)
    sharing = between(SHARED, {"consultation", "resuscitation", "triage", "treatment", "observation"})
    restricted = between(REVIEW, FRONT | {"entrance", "retail_service"}) or between(
        {"waste_handling"}, {"sterile_supply", "medication_preparation"})
    # Restrictions trigger review only. No inferred exclusion in ranking.
    return np.array([local * service, local, local * contact, apart * sharing, apart * restricted])


def propose(types, prior):
    vocab, code = np.unique(types, return_inverse=True)
    table = np.zeros((5, len(vocab), len(vocab)), np.float32)
    for i, a in enumerate(vocab):
        for j, b in enumerate(vocab[i:], i):
            table[:, i, j] = table[:, j, i] = hypotheses(a, b, prior.get((a, b)))
    w = table[:, code[:, None], code]
    w[:, np.arange(len(types)), np.arange(len(types))] = 0
    return w


def attach_edges(ctx, w):
    """Expose exactly the same relation mass to original and typed propagation."""
    links = torch.as_tensor(w, dtype=torch.float32)
    assert torch.equal(links, links.transpose(1, 2)) and links.shape[0] == len(KINDS)
    assert not links.diagonal(dim1=1, dim2=2).any() and (links >= 0).all()
    ctx.links = links
    degree = links.sum(2, keepdim=True)
    ctx.norm = links / (1 + degree)
    ctx.active = (degree > 0).sum(0).clamp_min(1)
    ctx.mass = ctx.norm.sum(2, keepdim=True)

    def channel(matrix):
        src, dst = torch.where(matrix > 0)
        return src, dst, matrix[src, dst], torch.bincount(dst, minlength=len(matrix)).float()

    # Match the two original .1 and .2 branches. No extra gold-derived proposals.
    a, b, weight, deg = channel(links[:2].sum(0))
    ctx.typed = a, b, torch.zeros_like(a), weight, deg > 0
    ctx.confidence, ctx.degree = torch.ones_like(weight), deg
    ctx.proposal = channel(links[2:].sum(0))


def make_plan(sid, nodes, index):
    """Fresh immutable inventory. Never carry an original adjacency, label, or sample class."""
    p = prev.ResearchPlan(sid, "", tuple(r["space_id"] for r in nodes),
                          C.ORG.encode_rows(nodes, index), (), (), ())
    return C.OLD.pure_proxy(p, {"nodes": nodes}, index)


def observed_profile(types, observed):
    """Adapt previous four organization slots to original, not imputed, membership."""
    result = []
    by = defaultdict(set)
    for i, labels in enumerate(observed):
        for g in labels:
            by[g].add(i)
    for i, labels in enumerate(observed):
        members = set().union(*(by[g] for g in labels))
        same = sum(types[j] == types[i] for j in members)
        result.append([len(members) / len(types), len(members), same / max(1, len(members)), bool(labels)])
    return np.asarray(result, float)


def load_data():
    import json
    base = prev.check_manifest()
    ds, index, meta, folds, _, counts = C.load_all()
    assert base["outer_folds"] == folds and counts == base["counts"]
    assert ds.split_sha256 == base["source"]
    assert {k: r["hashes"] for k, r in meta.items()} == base["input_hashes"]
    with (ROOT / "datasets/space_semantics.jsonl").open(encoding="utf8") as f:
        raw = {(v["sample_id"], v["space_id"]): v["raw"]["type"] for v in map(json.loads, f)}
    assert len(raw) == 10523
    cases, sources = {}, {}
    for sid, item in meta.items():
        rows = anonymous(item["nodes"])
        types = [r["type"] for r in rows]
        for r in rows:
            key = (sid, r["space_id"])
            assert r["type"] == ("service" if key == ("30", "S071") else raw[key])
        p = make_plan(sid, rows, index)
        assert p.space_ids == item["p"].space_ids
        sources[sid] = ds.source_group(sid)
        # Only this stripped part is ever supplied to the feature builder.
        cases[sid] = dict(p=p, nodes=rows, types=types)
    assert len(set(sources.values())) == 105
    return ds, index, meta, folds, cases, sources


def history(meta, cases, sources, train, held):
    """Use the original area/shape bins, but no inferred organization and no door outcomes."""
    if set(map(sources.get, train)) & set(map(sources.get, held)):
        raise ValueError("Donor includes recipient source")
    geo, group, stats = [], [], {}
    for sid in train:
        types, observed = cases[sid]["types"], meta[sid]["observed"]
        key = cases[sid]["p"], sources[sid]
        geo.append((*key, meta[sid]["geo"]))
        group.append((*key, observed_profile(types, observed)))
        stats[sid] = regions(types, observed)
    return (C.OLD.hist_fit(geo), C.ORG.profile_fit(group),
            fit_links(stats, sources, train, held))


def build(case, index, state, overlay=None):
    """Use previous 153/55 dimensions. No access-fitted scalar or measured target features."""
    p, rows, types = case["p"], case["nodes"], case["types"]
    assert not p.positive_pairs and not p.negative_pairs
    assert all(r["name"] == "用途" for r in rows)
    geo, organization, prior = state
    n = len(types)
    b, _ = C.ORG.hierarchical(p, C.OLD.hist_features(p, geo), C.ORG.profile(p, organization),
                              rows, {}, index)
    graph, enriched = C.graph_v2(rows, rows, {})
    b, _ = org.X.T.make_typed(b, graph)
    b, _ = org.X.enrich(b, graph, enriched)
    ctx = b.pair_features
    assert not len(b.labels) and not ctx.bits[:, :, 16].any()
    w = propose(types, prior)
    if overlay is not None:
        w = np.maximum(w, overlay)
    attach_edges(ctx, w)
    # The shared descriptor includes the neighbor use distribution even for an MLP.
    # Legacy hierarchy flags are retained, but its edges never enter either propagator.
    x = b.features[:n].clone()
    m = w.max(0).astype(float)
    norm = m / (1 + m.sum(1, keepdims=True))
    x[:, -42:] = torch.from_numpy(norm @ x[:, :42].numpy())
    stock = Counter(types)
    quantity = np.log1p([stock[t] for t in types]) / 6
    pair = np.stack([*w, norm @ norm.T, np.minimum.outer(quantity, quantity),
                     np.maximum.outer(quantity, quantity)], axis=-1).astype(np.float32)
    assert np.isfinite(pair).all() and np.array_equal(pair, pair.transpose(1, 0, 2))
    ctx.softbits = torch.from_numpy(pair)
    field = SimpleNamespace(links=ctx.links, logits=ctx.mass.new_zeros((n, n)))
    bits = np.concatenate([ctx.bits.numpy(), pair], axis=2)
    ctx.twin = org.mechanism.twins(S.node62(x).numpy(), field, bits)
    same = ctx.twin[:, None] == ctx.twin
    by_type = np.equal.outer(types, types)
    assert (same == by_type).all() if overlay is None else not (same & ~by_type).any()
    ij = np.stack(np.triu_indices(n, 1), axis=1)
    ctx.classes = org.mechanism.row_id(np.sort(ctx.twin[ij], axis=1))
    return replace(b, plan=p, features=x, adjacency=torch.eye(n))


def inventory_arm(b):
    """Remove just the new proposal descriptors. No messaging is used by this control."""
    from copy import copy
    c = copy(b.pair_features)
    c.softbits = c.softbits.clone()
    c.softbits[:, :, :6] = 0
    x = b.features.clone()
    x[:, -42:] = 0
    return replace(b, features=x, pair_features=c)


def with_labels(b, gold):
    assert b.plan.space_ids == gold.space_ids and b.plan.sample_id == gold.sample_id
    assert not b.plan.positive_pairs and not b.plan.negative_pairs and not len(b.labels)
    plan = replace(b.plan, positive_pairs=gold.positive_pairs, negative_pairs=gold.negative_pairs)
    target = prev.prepare_plan(plan, torch.device("cpu"))
    return replace(b, plan=plan, pairs=target.pairs, labels=target.labels)


def role_record(b, case, source):
    ij = b.candidates().numpy()
    return dict(sid=b.plan.sample_id, source=source, n=len(b.features), ij=ij,
                twin=b.pair_features.twin, types=case["types"],
                roles=[tuple(sorted(org.roles(r))) for r in case["nodes"]])


def partitions(ds, folds, k, sources):
    """Reuse exactly the previous inner folds. Verify membership; no scores are loaded."""
    sets = split(folds, k)
    models = prev.verify_sources(ds, sets, PREV/f"run02/fold{k}/stage1")["models"]
    groups = {a: sorted({sources[s] for s in ids}) for a, ids in sets.items()}
    assert sum(map(len, groups.values())) == len(set(sources.values())) == 105
    return sets, groups, {name: dict(train=m["train_samples"], held=m["held_samples"],
                                    sources=sorted(m["train_sources"])) for name, m in models.items()}
