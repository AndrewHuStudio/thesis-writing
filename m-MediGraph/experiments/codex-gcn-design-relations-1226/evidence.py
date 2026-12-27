"""Label-free graph reconstruction followed by an explicit evaluation boundary."""
from collections import Counter
from hashlib import sha256

import design_graph as dg
from design_graph import BASE, SEEDS, torch, np, KINDS, read, write
import group_control as group


def digest(b):
    ctx = b.pair_features
    h = sha256()
    for field in (b.features, ctx.bits, ctx.softbits, ctx.links):
        h.update(field.numpy().tobytes())
    return h.hexdigest()


def reverse_inventory(case, index, state, b):
    # Replace identities, actual order and every irrelevant field at once.
    alt = [dict(type=t, space_id=f"fake{j}", name=f"药房东翼儿科医护{j}", functional_zone="Z06",
                level="room", scope="emergency", door=True, observed_region_ids=["x"])
           for j, t in enumerate(reversed(case["types"]))]
    rows = dg.anonymous(alt)
    other = dg.build(dict(nodes=rows, types=case["types"][::-1],
                          p=dg.make_plan("blind", rows, index)), index, state)
    assert torch.equal(b.features, other.features.flip(0))
    c, d = b.pair_features, other.pair_features
    assert torch.equal(c.bits, d.bits.flip((0, 1)))
    assert torch.equal(c.links, d.links.flip((1, 2)))
    assert torch.allclose(c.softbits, d.softbits.flip((0, 1)), rtol=0., atol=1e-7)


def intersections(w, ij, y):
    def count(matrix):
        found = matrix[tuple(ij.T)]
        return dict(edges=int(found.sum()), covered=int(matrix.any(1).sum()),
                    positive=int((found & (y == 1)).sum()), negative=int((found & (y == 0)).sum()),
                    unknown=int((found & (y < 0)).sum()))

    union = w.any(0)
    walk = union | ((union.astype(float) @ union) > 0)
    maps = dict(zip(KINDS, w > 0)) | {"union": union, "one_or_two": walk}
    return {k: count(m) for k, m in maps.items()}


def frozen_rows(folds, sources, cases):
    out = {}
    for k, ids in enumerate(folds):
        with np.load(BASE / f"fold{k}/Frequency_{SEEDS[0]}.npz", allow_pickle=False) as z:
            for sid in ids:
                p = cases[sid]["p"]
                ij = z[sid+"_pairs"]
                assert np.array_equal(ij, np.stack(np.triu_indices(len(p.space_ids), 1), axis=1))
                assert np.array_equal(z[sid+"_ids"], p.space_ids)
                out[sid] = dict(sid=sid, source=sources[sid], types=cases[sid]["types"],
                                n=len(p.space_ids), ij=ij, y=z[sid+"_labels"])
    return out


def totals(cases, size):
    rows = [v for v in cases.values() if v["n"] >= size]

    def combine(parts):
        result = Counter()
        for values in parts:
            result.update(values)
        return dict(result)

    ub = combine([r["oracle"] for r in rows])
    g = combine([r["group"] for r in rows])
    upper = {str(k): ub[f"hits{k}"]/ub["positive"] for k in (1, 4, 8)}
    stats = dict(group_recall=g["group_hits"]/g["observed_groups"],
                 mass_recall=g["mass_hits"]/g["positive"],
                 complete_count_mae=g["abs_error_complete"]/g["complete_groups"])
    reach = {k: combine([r["reach"][k] for r in rows]) for k in rows[0]["reach"]}
    return dict(plans=len(rows), sources=len({v["source"] for v in rows}), oracle=ub, upper=upper,
                demand=g, group_metrics=stats, reach=reach)


def outer(data, k, check=True):
    ds, index, meta, folds, cases, sources = data
    sets, groups, models = dg.partitions(ds, folds, k, sources)
    assert set(models["outer_train"]["held"]) == set(sets["val"] + sets["test"])
    state = dg.history(meta, cases, sources, sets["train"], sets["val"]+sets["test"])
    batches = {}
    for sid in sets["test"]:
        b = dg.build(cases[sid], index, state)
        if check:
            reverse_inventory(cases[sid], index, state, b)
        batches[sid] = b
    return batches, state, dict(sets=sets, sources=groups, models=models)


def put(path, obj, check):
    if check:
        assert read(path) == obj, path
    else:
        write(path, obj)


def audit(destination, check=False):
    data = dg.load_data()
    ds, index, meta, folds, cases, sources = data
    path = destination/"audit"
    if not check:
        path.mkdir()
    frozen = frozen_rows(folds, sources, cases)
    details = {}
    payload = {}
    for k in range(5):
        batches, state, proof = outer(data, k)
        prior = state[2]
        table = [dict(types=[a, b], **value, weights=dg.hypotheses(a, b, value).tolist())
                 for (a, b), value in sorted(prior.items())]
        put(path/f"fold{k}.json", dict(**proof, evidence="proposal_only", channels=list(KINDS),
            history=table, inventory={s: cases[s]["types"] for s in batches}), check)
        model = group.fit(frozen[i] for i in proof["sets"]["train"])
        predicted = {}
        for sid, b in batches.items():
            row = dg.role_record(b, cases[sid], sources[sid])
            scores, demand = group.predict(model, row)
            predicted[sid] = demand
            payload[sid] = scores
            # Join supervision only here, after all input construction and prediction.
            y = dg.candidate_labels(dg.with_labels(b, meta[sid]["p"]), row["ij"])
            assert np.array_equal(y, frozen[sid]["y"])
            assert np.array_equal(row["ij"], frozen[sid]["ij"])
            w = b.pair_features.links.numpy()
            row.update(y=y)
            details[sid] = dict(fold=k, n=row["n"], source=sources[sid], features_sha256=digest(b),
                oracle=group.oracle(row), group=group.evaluate(row, demand),
                reach=intersections(w, row["ij"], y))
        put(path/f"group{k}.json", predicted, check)
        print("GRAPH_REPLAY" if check else "GRAPH", k, len(table), len(batches), flush=True)
    if check:
        with np.load(path/"GroupDemand.npz", allow_pickle=False) as stored:
            assert set(payload) == set(stored.files)
            assert all(np.array_equal(value, stored[s]) for s, value in payload.items())
    else:
        np.savez_compressed(path/"GroupDemand.npz", **payload)
    pooled = {name: totals(details, size) for name, size in (("all", 0), ("large", 100))}
    assert pooled["all"]["oracle"]["positive"] == 10475
    assert pooled["all"]["oracle"]["pairs"] == 914943
    assert pooled["all"]["oracle"]["n"] == 10356 and len(details) == 110
    put(path/"by_plan.json", details, check)
    put(path/"summary.json", dict(**pooled, reversed_inventory_checks=len(details),
        stored_fields="per-fold train-source evidence, type list in frozen order, no target positions",
        access_inputs=False, observed_rooms=int(sum(bool(o) for m in meta.values() for o in m["observed"]))),
        check)
    return pooled
