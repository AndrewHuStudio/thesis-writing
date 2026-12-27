"""Build the immutable retrospective evidence table offline. No target data."""
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median

import networkx as nx
from shapely import Polygon, make_valid, union_all

from tools.medigraph import MODEL_DIR, REPO

HERE = Path(__file__).resolve().parent
RUN = MODEL_DIR / "experiments/organization-v1-training/run01"
SPLITS = MODEL_DIR / "datasets/splits.json"
RAW = REPO / "p-平面标注与数据处理"
REVIEW = RAW / "courtyard-audit-v1-20261226/review-ledger.csv"
MASK = "expanded_complete_candidate"
FIT = HERE.parent / "layout-geometry-prior-v1/fit.py"
FROZEN = "12138a98dfe8837a2f2c557c3bb32e55ff14327afb12297c226e8f74338b39c3"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Source hash mismatch {path.name}")
    return json.loads(raw)


def require(test, message):
    if not test:
        raise ValueError(message)


def training():
    manifest = verified(RUN / "manifest.json", FROZEN)
    split = verified(SPLITS, manifest["source_split"])
    folds = manifest["outer_folds"]
    runs = json.loads((RUN / "fold0/data.json").read_bytes())["sets"]
    owners = {sid: group for group, ids in split["source_groups"].items() for sid in ids}
    require(len(owners) == sum(map(len, split["source_groups"].values())), "repeated source")
    for parts in [folds, list(split["partitions"].values())]:
        require(set(owners) == set().union(*parts) and len(owners) == sum(map(len, parts)), "split")
        require(sum(len({owners[i] for i in part}) for part in parts) == len(set(owners.values())),
                "source leakage")
    for key, ids in dict(train=set().union(*folds[2:]), val=set(folds[1]), test=set(folds[0])).items():
        require(ids == set(runs[key]), f"fold0 {key}")
    ids = set(runs["train"]).intersection(split["partitions"]["train"])
    return {sid: dict(source=owners[sid], fold=next(i for i, part in enumerate(folds) if sid in part),
                      hashes=manifest["input_hashes"][sid]) for sid in sorted(ids)}


def files(sid):
    return dict(training_view=RAW / f"organization-eligibility-v1-20261225/full/{sid}/training-view.json",
                integrated=RAW / f"annotation-qa-v1-20261225/integrated/{sid}/integrated.json",
                proxy=RAW / f"hierarchy-v1-20261225/full/design_proxy/{sid}.json",
                clean=RAW / f"geometry-clean-v2-20261225/full-final/{sid}/display_geometry.json")


def polygon(points):
    p = Polygon(points)
    if not p.is_valid:
        p = make_valid(p)
    require(not p.is_empty and p.area > 0 and p.length > 0, "degenerate historical polygon")
    return p


def shape(p):
    box = p.minimum_rotated_rectangle
    a, b, c = list(box.exterior.coords)[:3]
    short, long = sorted([math.dist(a, b), math.dist(b, c)])
    compactness = 4 * math.pi * p.area / (p.length ** 2)
    fill = p.area / box.area
    require(0 < compactness <= 1.000001 and 0 < fill <= 1.000001, "invalid shape")
    return dict(aspect=long/short, rectangularity=fill, compactness=compactness,
                convex_fill=p.area/p.convex_hull.area)


def relative(p, bounds, total):
    x, y, u, v = bounds
    return dict(share=p.area/total, x_fraction=(p.centroid.x-x)/(u-x),
                y_fraction=(p.centroid.y-y)/(v-y), **shape(p))


VOCAB = MODEL_DIR / "experiments/design-hierarchical-prior-v1/build.py"
ROLES = MODEL_DIR / "experiments/codex-gcn-organization-1226/organization.py"


def vocabulary():
    # Read frozen vocabulary literals without importing training code, torch or its dataset loader.
    import ast
    import re

    def constant(path, name):
        for item in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            if isinstance(item, ast.Assign) and getattr(item.targets[0], "id", "") == name:
                return ast.literal_eval(item.value)
        raise ValueError("Missing historical vocabulary " + name)

    spec = spec_from_file_location("prior_fit", FIT)
    fit = module_from_spec(spec)
    spec.loader.exec_module(fit)
    words = constant(ROLES, "WORDS")
    return fit.key, constant(VOCAB, "SUPPORT"), re.compile(words["wait"], re.I)


def load_case(sid, meta):
    data = {k: verified(q, meta["hashes"][k]) for k, q in files(sid).items()}
    require(all(d["sample_id"] == sid for d in data.values()), "case mismatch")
    view = data["training_view"]
    require(view["source_group"] == meta["source"] and view["outer_fold"] == meta["fold"], "fold")
    clean = data["clean"]
    mask = view["views"][MASK]
    ids = set(mask["space_ids"])
    require(len(ids) == len(mask["space_ids"]), "duplicate ID")
    raw = {r["space_id"]: r["geometry"] for r in data["integrated"]["rooms"]}
    typ = {r["space_id"]: r["type"] for r in data["proxy"]["nodes"] if r["space_id"] in ids}
    members = {r["space_id"]: r for r in view["records"] if r["space_id"] in ids}
    require(typ.keys() == ids == members.keys() and all(raw[i]["type"] == typ[i] for i in ids),
            "unmatched or reclassified source")
    relation_sets = []
    for label in ("positive_pairs", "negative_pairs"):
        pairs = {tuple(sorted(pair)) for pair in mask[label]}
        require(len(pairs) == len(mask[label]) and all(a != b and {a, b} <= ids for a, b in pairs),
                "bad pair")
        relation_sets.append(pairs)
    pos, neg = relation_sets
    require(not pos & neg and pos == {tuple(sorted(pair)) for pair in clean["display_reviewed_access_edges"]
                                    if set(pair) <= ids}, "supervision")
    return clean, raw, typ, members, pos, neg


def observe(sid, meta, review, vocab, tables, audit):
    key, support, wait = vocab
    clean, raw, typ, members, pos, neg = load_case(sid, meta)
    ids = sorted(typ)
    group = {i: members[i]["primary_organization_id"] for i in ids}
    require(all(group.values()), "missing membership")
    geo = {i: polygon(raw[i]["polygon_px"]) for i in ids}
    total = sum(p.area for p in geo.values())
    norm = median(p.area for p in geo.values())
    coverage = union_all(list(geo.values()))
    bounds = coverage.bounds
    dx, dy = bounds[2] - bounds[0], bounds[3] - bounds[1]
    graph = nx.Graph()
    graph.add_nodes_from(ids)
    graph.add_edges_from(sorted(pos))
    hall = {i for i in ids if typ[i] == "hall"}
    transit = hall | {i for i in ids if typ[i] == "corridor"}
    waiting = {i for i in hall if wait.search(raw[i]["name"])}
    arrival = {i for i in hall if key(typ[i], raw[i]["name"]) == "hall/arrival"}
    consult = {i for i in ids if typ[i] == "consultation"}
    anchor = median(geo[i].area for i in consult) if consult else None
    entries = [r for r in clean["original_raw_typed_relations"] if r["type"] == "entrance"
               and r["target"] in typ]
    opens = Counter(tuple(sorted((r["source"], r["target"]))) for r in clean["located_openings"]
                    if r["source"] in typ and r["target"] in typ)
    require(opens.keys() <= pos, "unreviewed opening")
    audit.update(rooms=len(ids), unknown_type=sum(typ[i] == "unknown" for i in ids),
                 legacy_invalid=sum(raw[i].get("compactness_4pi_area_perimeter2", 0) > 1 for i in ids),
                 observed_members=sum(bool(members[i]["original_observed_region_ids"]) for i in ids),
                 positive=len(pos), negative=len(neg), unknown=math.comb(len(ids), 2)-len(pos)-len(neg),
                 entrances=len(entries), located_pairs=len(opens), opening_count=sum(opens.values()))
    meta.update(rooms=len(ids), sample_class=clean["sample_class"],
                annotation=clean["source"]["annotation"]["sha256"],
                membership_status=dict(Counter(members[i]["historical_status"] for i in ids)))

    def emit(table, ref, label, values, **fields):
        # Preserve precision through both aggregation levels. Round only the final reported quantiles.
        values = {k: v for k, v in values.items() if v is not None}
        tables[table].append(dict(sid=sid, ref=ref, label=label, values=values, **fields))

    def area(items):
        return sum(geo[i].area for i in sorted(items))

    def hops(start, targets):
        distances = nx.single_source_shortest_path_length(graph, start)
        return min((distances[k] for k in targets if k in distances), default=None)

    for i in ids:
        t = typ[i]
        neighbors = set(graph[i])
        if t == "unknown":
            continue
        labels = {t}
        if i in arrival:
            labels.add("hall/arrival")
        if i in waiting:
            labels.add("hall/wait")
        for label in sorted(labels):
            emit("space", i, label, dict(**relative(geo[i], bounds, total),
                 to_median=geo[i].area/norm, to_consult=geo[i].area/anchor if anchor else None,
                 centroid_offset=coverage.centroid.distance(geo[i].centroid)/math.hypot(dx, dy)))
        kinds = Counter(typ[j] for j in neighbors)
        emit("interface", i, t, dict(degree=len(neighbors), hall_neighbors=len(neighbors & hall),
             traffic_neighbors=len(neighbors & transit), wait_neighbors=len(neighbors & waiting),
             adjacent_staff_support=kinds["staff_support"], adjacent_supply=kinds["sterile_supply"],
             adjacent_waste=kinds["waste_handling"], adjacent_logistics=kinds["hospital_logistics"],
             other_units=len({group[j] for j in neighbors}-{group[i]}),
             outside_links=sum(group[j] != group[i] for j in neighbors),
             same_unit_links=sum(group[j] == group[i] for j in neighbors)),
             status=members[i]["historical_status"])
        if i in waiting:
            via = set().union(*(set(graph[j]) for j in neighbors & transit))
            emit("waiting", i, "all", dict(direct_consults=len(neighbors & consult),
                 via_one_traffic_only=len((via - neighbors) & consult),
                 linked_units=len({group[j] for j in neighbors - transit}),
                 adjacent_support=sum(typ[j] in support for j in neighbors)))

    for a, b in sorted(pos | neg):
        pair = "|".join(sorted([typ[a], typ[b]]))
        if "unknown" not in {typ[a], typ[b]}:
            emit("access", [a, b], pair, dict(reviewed_positive=int((a,b) in pos),
                 located_openings=opens[a,b], same_primary=int(group[a] == group[b])))

    observed, primary = defaultdict(list), defaultdict(list)
    for i in ids:
        primary[group[i]].append(i)
        for rid in members[i]["original_observed_region_ids"]:
            observed[rid].append(i)
    for basis, units in [("svg", observed), ("primary", primary)]:
        for g, unit in sorted(units.items()):
            if len(unit) < 2:
                continue
            subset = set(unit)
            counts = dict(sorted(Counter(typ[i] for i in unit).items()))
            common = dict(types=counts, basis=basis, members=unit)
            others = [(i,j) for i in unit for j in graph[i] if j not in subset]
            emit("unit", g, basis, dict(members=len(unit), functions=len(counts),
                 waits=len(subset & waiting), consultations=len(subset & consult),
                 supports=sum(typ[i] in support for i in unit), inside_edges=graph.subgraph(unit).size(),
                 outside_edges=len(others), external_targets=len({j for _,j in others})), **common)
            union = union_all([geo[i] for i in unit])
            emit("unit_shape", g, basis, dict(**relative(union, bounds, total),
                 pieces=len(getattr(union, "geoms", [union])),
                 waiting_share=area(subset & waiting)/area(unit),
                 traffic_share=area(subset & transit)/area(unit)), **common)
    for gate in entries:
        i = gate["target"]
        emit("entrance", gate["id"], gate.get("entrance_type") or "unspecified",
             dict(target_hall=int(i in hall), hops_to_hall=hops(i, hall),
                  hops_to_arrival=hops(i, arrival), hops_to_wait=hops(i, waiting),
                  hops_to_consult=hops(i, consult),
                  hops_to_staff_support=hops(i, {k for k in ids if typ[k]=="staff_support"}),
                  hops_to_supply=hops(i, {k for k in ids if typ[k]=="sterile_supply"}),
                  hops_to_waste=hops(i, {k for k in ids if typ[k]=="waste_handling"}),
                  reachable_nodes=len(nx.node_connected_component(graph, i))), target_kind=typ[i])
    sub = graph.subgraph(transit)
    components = nx.number_connected_components(sub)
    emit("network", "floor", "all", dict(halls=len(hall), transit_nodes=len(transit),
         links=sub.size(), components=components, cycle_rank=sub.size()-len(transit)+components,
         branches=sum(d >= 3 for _, d in sub.degree), gates=len(entries),
         open_courts=sum(r["review_class"] == "open_courtyard" for r in review),
         named_street_nodes=sum("医疗街" in raw[i]["name"] or "医疗主街" in raw[i]["name"] for i in transit),
         primary_multi=sum(len(s)>1 for s in primary.values()), svg_multi=sum(len(s)>1 for s in observed.values()),
         shared_contacts=sum(len({group[j] for j in graph[i] if j not in transit}) > 1 for i in transit)))
    emit("coverage", "floor", "all", dict(**shape(coverage), traffic_share=area(transit)/total,
         hall_share=area(hall)/total, wait_share=area(waiting)/total,
         consult_share=area(consult)/total, coverage_over_sum=coverage.area/total,
         waiting_to_consults=area(waiting)/area(consult) if consult and waiting else None))
    for row in review:
        i = row["space_id"]
        require(i not in typ and i in raw and row["name"] == raw[i]["name"], "background mismatch")
        emit("courtyard", i, row["review_class"], {}, roof=row["roof_status"])
        if row["review_class"] == "open_courtyard":
            court = polygon(raw[i]["polygon_px"])
            emit("open_shape", i, "open_courtyard", dict(**shape(court), to_indoor=court.area/total,
                 to_transit=min((court.distance(geo[j]) for j in transit), default=math.inf)
                 /math.sqrt(total) if transit else None))


def build():
    plans = training()
    ledger = defaultdict(list)
    with REVIEW.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["sample_id"] in plans:
                ledger[row["sample_id"]].append(row)
    audit, tables = Counter(), defaultdict(list)
    vocab = vocabulary()
    for sid, meta in plans.items():
        observe(sid, meta, ledger[sid], vocab, tables, audit)
    sources = [RUN/"manifest.json", RUN/"fold0/data.json", SPLITS, REVIEW, FIT, VOCAB, ROLES, Path(__file__)]
    return dict(version="historical-prior/1", mask=MASK, audit=dict(audit), cases=plans,
                sources={q.resolve().relative_to(REPO).as_posix(): sha(q) for q in sources}, tables=tables)


if __name__ == "__main__":
    import gzip

    data = build()
    output = HERE / "observations.json.gz"
    output.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":"),
                                               sort_keys=True, allow_nan=False).encode(), mtime=0))
    index = {k: v for k, v in data.items() if k != "tables"}
    index.update(sha256=sha(output), records={k: len(v) for k, v in data["tables"].items()})
    (HERE / "sources.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf8")
    print(index["audit"], index["records"], index["sha256"])
