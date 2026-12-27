"""Counterfactual availability probe, not an as-built evaluation or a new access policy."""
import brief_graph
import design_graph as dg
from design_graph import torch, np, HERE, KINDS, SEEDS, read, sha
from fit_study import predict, restore
from measurement import check_artifact, rank_weights
from evidence import put

# Exclude every actual work-door requirement, transfer window, explicit entry order,
# path veto, or interface that cannot be represented as dyadic business context.
DIRECT = {"triage_scope", "waiting_scope", "prefer_near", "staff_team", "pediatric_branches",
          "pediatric_consult", "separate_intake", "separate_wait", "stretcher_route",
          "dispensing_supply", "separate_handoffs", "same_clinic_return"}


def overlay(graph, mode):
    """Each group project contributes at most one unit of incident mass per member."""
    if mode not in ("anonymous", "department", "brief", "proposal"):
        raise ValueError(mode)
    rooms = brief_graph.validate(graph)
    pos = {key: i for i, key in enumerate(rooms)}
    w = np.zeros((len(KINDS), len(rooms), len(rooms)), np.float32)
    used = []
    for r in graph["relations"]:
        op = r["action"]
        if mode == "anonymous" or (mode == "department" and op != "membership"):
            continue
        if r["status"] == "proposal" and mode != "proposal":
            continue
        left, right = r["from_ids"], r["to_ids"]
        if op == "membership":
            right = left
        elif op == "shared_service":
            # Use the service sets. Never train on the representative room indices.
            left = [i for i, v in rooms.items() if v["group_id"] in r["client_groups"]]
            right = [i for i, v in rooms.items() if v["group_id"] == r["to_group"]]
        elif op not in DIRECT or not right or r.get("pedestrian") is False:
            continue
        a, b = [np.asarray([pos[k] for k in ids]) for ids in (left, right)]
        size = max(1, max(len(a), len(b)) - int(op == "membership"))
        value = (1. if r["status"] == "brief" else .5) / size
        m = w[KINDS.index(r["relation"])]
        for src, dst in ((a, b), (b, a)):
            ix = np.ix_(src, dst)
            m[ix] = np.maximum(m[ix], value)
        used.append(r["id"])
    w[:, np.arange(len(rooms)), np.arange(len(rooms))] = 0
    return w, used


def design(graph, index, state, mode):
    rows = dg.anonymous([dict(space_id=r["id"], type=r["semantics"]["type"]) for r in graph["rooms"]])
    case = dict(nodes=rows, types=[r["type"] for r in rows], p=dg.make_plan("brief", rows, index))
    w, used = overlay(graph, mode)
    b = dg.build(case, index, state, w)
    twins = np.bincount(b.pair_features.twin)
    classes = np.bincount(b.pair_features.classes)
    return b, dict(used=used, channel_pairs=((w > 0).sum((1, 2)) // 2).tolist(),
                   exchangeable=int(twins[twins > 1].sum()), singleton_pairs=int((classes == 1).sum()),
                   pair_classes=len(classes))


def probe(out, check=False):
    from evaluation.relation_metrics import expected_node_coverage
    torch.set_num_threads(1)
    brief_graph.main(check=True)
    path = HERE/"briefs/Topology-brief-116.json"
    graph = read(path)
    ds, index, meta, folds, cases, sources = dg.load_data()
    sets = dg.split(folds, 0)
    state = dg.history(meta, cases, sources, sets["train"], sets["test"] + sets["val"])
    variants = ("anonymous", "department", "brief", "proposal")
    batches, structure, predictions, results = {}, {}, {}, {}
    for mode in variants:
        batches[mode], structure[mode] = design(graph, index, state, mode)
    assert not set(structure["proposal"]["used"]) & {"R012", "R013", "R021", "R022", "R024"}
    ids = batches["anonymous"].plan.space_ids
    ij = batches["anonymous"].candidates().numpy()
    assert len(ids) == 116 and ij.shape == (6670, 2)
    n, budget = len(ids), 4*len(ids)
    # A reordering stress test never changes the choice set of any actual instruction.
    reversed_graph = dict(graph, rooms=graph["rooms"][::-1], relations=graph["relations"][::-1])
    reversed_batch, _ = design(reversed_graph, index, state, "proposal")
    for arm in ("MatchedMLP", "TypedGCN", "Off", "Permuted"):
        nets = []
        for seed in SEEDS[:2]:
            _, artifact = check_artifact(out, 0, arm, seed)
            nets.append(restore(out/"fold0"/artifact["weights"], arm))
        metrics, allocations = {}, {}
        for mode, b in batches.items():
            assert b.plan.space_ids == ids and np.array_equal(b.candidates().numpy(), ij)
            scores = np.mean([predict(net, b)[0] for net in nets], axis=0, dtype=float)
            predictions[arm+"_"+mode] = scores
            if mode == "proposal":
                flipped = np.mean([predict(net, reversed_batch)[0] for net in nets], axis=0, dtype=float)
                matrix = np.zeros((n, n))
                matrix[tuple(ij.T)] = flipped
                rev = matrix[n-1-ij[:, 1], n-1-ij[:, 0]]
                assert np.allclose(scores, rev, rtol=0, atol=1e-5)
            weights, above, ties, slots = rank_weights(scores, budget)
            assert abs(weights.sum() - budget) < 1e-7
            allocations[mode] = weights
            metrics[mode] = dict(change_vs_anonymous=float((weights-allocations["anonymous"]).clip(min=0).sum()),
                covered=expected_node_coverage(ij, n, above, ties, slots)/n,
                boundary_count=int(ties.sum()), boundary_slots=slots, distinct=len(np.unique(scores)))
        results[arm] = metrics
    file = out/"brief-probe.npz"
    if check:
        with np.load(file, allow_pickle=False) as archive:
            assert set(archive.files) == set(predictions)
            assert all(np.array_equal(archive[k], v) for k, v in predictions.items())
    else:
        with file.open("xb") as f:
            np.savez_compressed(f, **predictions)
    result = dict(status="controlled_sensitivity_only", fold=0, seeds=list(SEEDS[:2]),
        source_hash=sha(path), prediction_hash=sha(file), n=n, pairs=len(ij), budget=budget,
        golden_pairs=None, accuracy=None, order="upper triangle in graph.rooms order",
        withheld="Work doors, windows, access conditions, route exclusions, abstract external interfaces",
        projection="All pairwise projections are proposals. Use written actions for constraints.",
        channels=list(KINDS), structures=structure, metrics=results, reversed_room_order=True)
    put(out/"brief-probe.json", result, check)
    return result
