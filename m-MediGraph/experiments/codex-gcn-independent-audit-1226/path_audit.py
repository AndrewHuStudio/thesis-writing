"""Read-only replay of H path coverage and functional role membership on five outer tests."""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

import numpy as np
from scipy import sparse

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
TYPED = EXP / "functional-typed-residual-v1/run01"
QUERY = EXP / "query-path-convolution-v1/run01"
BASE = EXP / "courtyard-corrected-v1/run01"
CHANNELS = ("room", "specific_dept_role", "zone_board", "all")
CONFIDENCE = {"high": 1., "medium": .75, "low": .4, "existing_rule": .7}
CIRC = "virtual:intent:circ"
LABELS = {"positive": 1, "reviewed_negative": 0, "unknown": -1}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def corrected_inputs():
    # Use the same corrected room inventory and the existing training-source history estimator.
    spec = importlib.util.spec_from_file_location("audit_courtyard", BASE.parent / "experiment.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    ds, _, meta, folds, _, counts = module.load_all()
    base = read(BASE / "manifest.json")
    assert counts == base["counts"] and folds == base["outer_folds"]
    assert base["input_hashes"] == {s: row["hashes"] for s, row in meta.items()}
    for folder in (TYPED, QUERY):
        m = read(folder / "manifest.json")
        assert m["code_sha"] == digest(folder.parent / "experiment.py")
        assert counts == m["counts"] and folds == m["outer_folds"]
        assert m["base_manifest_sha"] == digest(BASE / "manifest.json")
        assert m["seeds"] == [20261207, 20261208, 20261209]
        assert m["source_groups"] == len({ds.source_group(i) for i in meta}) == 105
    assert tuple(read(QUERY / "manifest.json")["path_channels"]) == CHANNELS
    return module.OLD, ds, meta, folds


def edge_maps(doc, ids, history):
    """Build independent undirected channels from the archived semantic edges."""
    virtual = sorted(v["id"] for v in doc["virtual_nodes"])
    n = len(ids)
    index = {s: j for j, s in enumerate(ids + virtual)}
    codes = history.reshape(n, 6, 4)[:, [0, 1, 2, 3, 5]].argmax(2)
    room, dept, role, generic = {}, {}, {}, {}
    for edge in doc["room_edges"]:
        i, j = sorted((index[edge["source"]], index[edge["target"]]))
        valid = (codes[i] != 3) & (codes[j] != 3)
        sim = (codes[i, valid] == codes[j, valid]).mean() if valid.any() else 1.
        # Match enrich(): same typed key is assigned in record order BEFORE max over types.
        typed = {r["type"].removeprefix("legacy_"): CONFIDENCE[r["confidence"]]
                 for r in edge["relations"]}
        conf = max(typed.values())
        room[i, j] = np.float32(conf) * np.float32(.75 + .25 * sim)
    for edge in doc["hierarchy_edges"]:
        source, target = edge["source"], edge["target"]
        i, j = sorted((index[source], index[target]))
        channel = generic
        if source in doc["rooms"]:
            if target.startswith("virtual:department:"):
                channel = dept
            elif target.startswith("virtual:intent:"):
                channel = role
            else:
                assert target.startswith("virtual:zone:")
        channel[i, j] = max(channel.get((i, j), 0.), CONFIDENCE[edge["confidence"]])
    no_circ = {ij: v for ij, v in role.items() if ij[1] != index.get(CIRC)}
    specific = room | dept | role
    return len(index), {
        "room": room, "specific_dept_role": specific, "zone_board": generic,
        "all": specific | generic, "room_dept": room | dept,
        "specific_without_circ": room | dept | no_circ,
    }


def walk_max(edge_map, size, pairs):
    """Maximum log1p(8 * mass) of 1, 2 or 3 walks for each candidate."""
    if not edge_map:
        return np.zeros(len(pairs), np.float32), np.zeros(size, int)
    i, j = np.array(list(edge_map)).T
    v = np.array(list(edge_map.values()), np.float32)
    upper = sparse.csr_matrix((v, (i, j)), shape=(size, size))
    adj = upper + upper.T
    degree = np.diff(adj.indptr)
    d = sparse.diags(1 / np.sqrt(1 + degree).astype(np.float32))
    adj = (d @ adj @ d).tocsr()
    walk = adj
    a, b = pairs.T
    peak = np.zeros(len(pairs), np.float32)
    for hop in range(3):
        if hop:
            walk = walk @ adj
        matrix = walk.toarray()
        peak = np.maximum(peak, (matrix[a, b] + matrix[b, a]) * .5)
    return np.log1p(8 * peak), degree


def structure(doc, ids, pairs, degree, mass):
    rooms = doc["rooms"]
    groups = doc["functional_group_nodes"]
    links = doc["functional_group_links"]
    role_sets = {}
    for edge in doc["hierarchy_edges"]:
        if edge["source"] in rooms:
            role_sets.setdefault(edge["target"], set()).add(edge["source"])
    traffic = role_sets.get(CIRC, set())
    assert traffic == {s for s in ids if rooms[s]["type"] in {
        "corridor", "entrance", "vestibule", "vertical_core"}}
    public = {s for g in groups if g["role"] == "public_traffic" for s in g["members"]}
    corridors = {s for s in ids if rooms[s]["type"] == "corridor"}
    room_edges = doc["room_edges"]
    n = len(ids)
    counts = {
        "plans": 1, "rooms": n, "H_connected_rooms": int((degree[:n] > 0).sum()),
        "room_edges": len(room_edges), "plans_no_room_edges": int(not room_edges),
        "room_endpoints": len({e[k] for e in room_edges for k in ("source", "target")}),
        "parallel_semantic_edges": sum(len(e["relations"]) > 1 for e in room_edges),
        "repeated_type_edges": sum(
            len({r["type"].removeprefix("legacy_") for r in e["relations"]}) < len(e["relations"])
            for e in room_edges),
        "new_edges_retained": doc["new_room_edges_after_filter"],
        "new_edges_withheld": doc["ambiguous_new_rule_edges_withheld"],
        "named_department_rooms": sum(bool(r["department_literal"]) for r in rooms.values()),
        "traffic_members": len(traffic), "corridors": len(corridors),
        "corridors_without_zone": sum(rooms[s]["functional_zone"] == "unknown" for s in corridors),
        "staff_intent_also_public_traffic": len(public & role_sets.get("virtual:intent:staff", set())),
        "logistics_intent_also_public_traffic": len(public & role_sets.get("virtual:intent:logistics", set())),
        "functional_groups": len(groups), "functional_links": len(links),
        "grouped_rooms": sum(len(g["members"]) for g in groups),
    }
    for kind in ("department", "zone", "shared"):
        counts[kind + "_grouped_rooms"] = sum(len(g["members"]) for g in groups if g["kind"] == kind)
    group_index = {g["id"]: j for j, g in enumerate(groups)}
    memberships = {s: j for j, g in enumerate(groups) for s in g["members"]}
    assert len(memberships) == counts["grouped_rooms"]
    group = np.array([memberships.get(s, -1) for s in ids])
    grouped = group >= 0
    a, b = pairs.T
    circ = np.array([s in traffic for s in ids])
    corridor = np.array([s in corridors for s in ids])
    dep = np.array([rooms[s]["department_literal"] or "" for s in ids])
    missing = mass["all"] == 0
    one_circ = circ[a] ^ circ[b]
    isolated = degree[:n] == 0
    direct = np.zeros((n, n), bool)
    order = {s: j for j, s in enumerate(ids)}
    for e in room_edges:
        i, j = order[e["source"]], order[e["target"]]
        direct[i, j] = direct[j, i] = True
    masks = {
        "direct_semantic_edge": direct[a, b],
        "same_literal_department": (dep[a] != "") & (dep[a] == dep[b]),
        "specific_only_via_circ": (mass["specific_dept_role"] > 0) & (mass["specific_without_circ"] == 0),
        "isolated_either": isolated[a] | isolated[b], "isolated_both": isolated[a] & isolated[b],
        "no_path": missing, "no_path_one_circ": missing & one_circ,
        "one_circ": one_circ, "both_circ": circ[a] & circ[b], "any_corridor": corridor[a] | corridor[b],
        "both_grouped": grouped[a] & grouped[b], "same_group": grouped[a] & (group[a] == group[b]),
    }
    for category in ("all", "public_interface", "department_internal", "shared_department"):
        table = np.zeros((len(groups) + 1, len(groups) + 1), bool)
        for link in links:
            i, j = group_index[link["source"]], group_index[link["target"]]
            kinds = {groups[i]["kind"], groups[j]["kind"]}
            if category == "public_interface" and link["relation"] != category:
                continue
            if category == "department_internal" and kinds != {"department"}:
                continue
            if category == "shared_department" and kinds != {"department", "shared"}:
                continue
            table[i, j] = table[j, i] = True
        masks["linked_" + category] = table[group[a], group[b]]
    return counts, masks


def audit_case(doc, pairs, labels, history, ref):
    ids = doc["ids"]
    size, edges = edge_maps(doc, ids, history)
    mass = {}
    for name, edge_map in edges.items():
        mass[name], degree = walk_max(edge_map, size, pairs)
        if name == "all":
            full_degree = degree
    mass["any"] = np.maximum.reduce([mass[name] for name in CHANNELS])
    assert np.array_equal(mass["any"] > 0, mass["all"] > 0)
    totals, masks = structure(doc, ids, pairs, full_degree, mass)
    assert totals["rooms"] == ref["rooms"] and full_degree.max() == ref["max_degree"]
    # Only now intersect the previously built graph diagnostics with reviewed outcomes.
    domains = {k: labels == v for k, v in LABELS.items()} | {"all": np.ones(len(pairs), bool)}
    strata = {k: {t: int((m & y).sum()) for t, y in domains.items()} for k, m in masks.items()}
    assert strata["direct_semantic_edge"]["positive"] == ref["direct_positive"]
    channels = {}
    for name, values in mass.items():
        channels[name] = {}
        for label, mask in domains.items():
            subset = values[mask]
            row = dict(count=len(subset), reachable=int((subset > 0).sum()),
                       strong=int((subset > .1).sum()), mass_sum=float(subset.sum(dtype=np.float64)))
            if name in ref["paths"]:
                target = ref["paths"][name][label]
                for key in ("count", "reachable", "strong"):
                    assert row[key] == target[key], (doc["sample_id"], name, label, key, row, target)
                assert np.isclose(row["mass_sum"], target["mass_sum"], rtol=2e-6, atol=2e-6), (
                    doc["sample_id"], name, label, row, target)
            channels[name][label] = row
    return dict(sample=doc["sample_id"], counts=totals, channels=channels, strata=strata,
                max_H_degree=int(full_degree.max()))


def summarize(cases):
    counts = Counter()
    for case in cases:
        counts.update(case["counts"])
    channels, strata = {}, {}
    for channel, data in cases[0]["channels"].items():
        channels[channel] = {}
        for label, row in data.items():
            combined = {k: sum(c["channels"][channel][label][k] for c in cases) for k in row}
            for k in ("reachable", "strong", "mass_sum"):
                combined[k + "_per_pair"] = combined[k] / combined["count"]
            channels[channel][label] = combined
    for tag, row in cases[0]["strata"].items():
        strata[tag] = {k: sum(c["strata"][tag][k] for c in cases) for k in row}
    return dict(counts=dict(counts), channels=channels, strata=strata,
                max_H_degree=max(c["max_H_degree"] for c in cases),
                max_traffic_members=max(c["counts"]["traffic_members"] for c in cases))


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so the model and coverage assertions remain active.")
    old, ds, meta, folds = corrected_inputs()
    cases = []
    hashes = {}
    for k, test in enumerate(folds):
        tdir, qdir = TYPED / f"fold{k}", QUERY / f"fold{k}"
        sets = read(tdir / "data.json")["sets"]
        assert sets == read(qdir / "data.json")["sets"]
        assert sets["test"] == test and sets["val"] == folds[(k + 1) % 5]
        train = sorted(set(meta) - set(test) - set(sets["val"]))
        assert sets["train"] == train and len(train) == 66
        sources = [{ds.source_group(i) for i in sets[s]} for s in ("train", "val", "test")]
        assert sum(map(len, sources)) == len(set.union(*sources)) == 105
        profile = old.hist_fit([(meta[i]["p"], ds.source_group(i), meta[i]["geo"]) for i in train])
        refs = read(qdir / "data.json")["qa"]["path_coverage"]["test"]
        assert [row["sample"] for row in refs] == test
        # Graph inputs do not depend on seed. Use the first archive only to check ID and label alignment.
        with ExitStack() as stack:
            archives = []
            for folder, model in ((qdir, "QueryPath"), (tdir, "TypedGCN")):
                key = model + "_20261207"
                path = folder / (key + ".npz")
                assert digest(path) == read(folder / "results.json")[key]["prediction_sha"]
                archives.append(stack.enter_context(np.load(path, allow_pickle=False)))
                for asset in (path, folder / "data.json", folder.parent / "manifest.json"):
                    hashes[asset.relative_to(EXP).as_posix()] = digest(asset)
            for ref in refs:
                sid = ref["sample"]
                graph = tdir / "graphs" / (sid + ".json")
                hashes[graph.relative_to(EXP).as_posix()] = digest(graph)
                doc = read(graph)
                plan = meta[sid]["p"]
                assert doc["ids"] == list(plan.space_ids) and doc["sample_id"] == sid
                ids, pairs, labels = [archives[0][sid + "_" + key] for key in ("ids", "pairs", "labels")]
                assert np.array_equal(ids, doc["ids"])
                assert np.array_equal(pairs, np.stack(np.triu_indices(len(ids), 1), axis=1))
                for name, arr in (("ids", ids), ("pairs", pairs), ("labels", labels)):
                    assert np.array_equal(archives[1][sid + "_" + name], arr)
                for tag, code in (("positive", 1), ("negative", 0)):
                    assert set(map(tuple, pairs[labels == code])) == set(getattr(plan, tag + "_pairs"))
                row = audit_case(doc, pairs, labels, old.hist_features(plan, profile), ref)
                cases.append(dict(fold=k, source_group=ds.source_group(sid), **row))
    assert len(cases) == len({r["sample"] for r in cases}) == 110
    full = summarize(cases)
    large = summarize([r for r in cases if r["counts"]["rooms"] >= 100])
    assert full["counts"]["rooms"] == 10356 and large["counts"]["plans"] == 39
    assert [full["channels"]["all"][s]["count"] for s in LABELS] == [10475, 10843, 893625]
    result = {
        "method": "Independent path replay on archived H graphs using training-only historical bins. "
                  "No new model fit. Graph reach precedes label intersection. Strata can overlap.",
        "channels": "room = H room edges. room_dept also includes literal department membership. "
                    "specific_dept_role includes all room, department and role membership edges. "
                    "specific_without_circ removes only membership in virtual:intent:circ. "
                    "zone_board includes zone membership and all virtual-virtual links. "
                    "all = union before normalization. any = maximum across the four original channels.",
        "strength": "Maximum log1p(8 * walk weight) over 1-3 steps using confidence, historical "
                    "geometry attenuation and symmetric degree normalization. Strong > 0.1.",
        "checks": "All five archived channels (including any) matched for every sample and label domain "
                  "on count, reachable, strong and mass_sum (rtol=atol=2e-6 on sums). "
                  "Two prediction archives per fold cross-checked for full ID, pair and label order.",
        "full": full, "large_ge100": large, "cases": cases, "input_sha256": hashes,
    }
    target = HERE / "path_audit.json"
    if target.exists():
        assert read(target) == result, "Existing path audit differs, no files overwritten."
    else:
        with target.open("x", encoding="utf8") as out:
            json.dump(result, out, ensure_ascii=False, indent=2, allow_nan=False)
    for name, subset in (("full", full), ("large", large)):
        print(name, subset["counts"])
        print({tag: row["positive"]["reachable"] for tag, row in subset["channels"].items()})
        print({tag: row["positive"] for tag, row in subset["strata"].items()})


if __name__ == "__main__":
    main()

