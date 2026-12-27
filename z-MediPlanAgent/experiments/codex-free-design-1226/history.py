"""Read only historical training samples. No target plan or metric inference."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import chain
from math import dist
from pathlib import Path
from statistics import median

from shapely import Polygon, make_valid


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
GRAPH = REPO / "m-MediGraph"
RUN = GRAPH / "experiments/organization-v1-training/run01"
RAW = REPO / "p-平面标注与数据处理"
MASK = "expanded_complete_candidate"


def read(path, expected=None):
    data = path.read_bytes()
    if expected and sha256(data).hexdigest() != expected:
        raise ValueError(f"Historical input changed: {path.name}")
    return json.loads(data)


def split():
    manifest = read(RUN / "manifest.json")
    data = read(RUN / "fold0/data.json")["sets"]
    base = read(GRAPH / "datasets/splits.json", manifest["source_split"])
    folds = manifest["outer_folds"]
    assert len(set(chain.from_iterable(folds))) == sum(map(len, folds)) == 110
    assert set(data["train"]) == set(chain.from_iterable(folds[2:]))
    assert set(data["test"]) == set(folds[0]) and set(data["val"]) == set(folds[1])
    sources = {i: g for g, items in base["source_groups"].items() for i in items}
    train = set(data["train"]) & set(base["partitions"]["train"])
    held = set(sources) - train
    assert set(map(sources.get, held)).isdisjoint(map(sources.get, train))
    return manifest, {i: sources[i] for i in sorted(train)}


def shape(points):
    polygon = Polygon(points)
    if not polygon.is_valid:
        polygon = make_valid(polygon)
    if polygon.is_empty or polygon.area <= 0:
        raise ValueError("No valid historical floor area")
    box = polygon.minimum_rotated_rectangle
    a, b, c = list(box.exterior.coords)[:3]
    short, long = sorted([dist(a, b), dist(b, c)])
    return polygon.area, long / short, polygon.area / box.area


def observations(i, source, hashes, pairs, counts):
    view = read(RAW / f"organization-eligibility-v1-20261225/full/{i}/training-view.json",
                hashes["training_view"])
    proxy = read(RAW / f"hierarchy-v1-20261225/full/design_proxy/{i}.json", hashes["proxy"])
    raw = read(RAW / f"annotation-qa-v1-20261225/integrated/{i}/integrated.json", hashes["integrated"])
    assert view["sample_id"] == proxy["sample_id"] == raw["sample_id"] == i
    assert view["source_group"] == source and view["outer_fold"] in (2, 3, 4)
    mask = view["views"][MASK]
    ids = set(mask["space_ids"])
    kind = {n["space_id"]: n["type"] for n in proxy["nodes"]}
    group = {r["space_id"]: r["primary_organization_id"] for r in view["records"]}
    sizes = Counter(group[k] for k in ids)
    same = Counter((group[k], kind[k]) for k in ids)
    geo = {r["space_id"]: shape(r["geometry"]["polygon_px"]) for r in raw["rooms"]
           if r["space_id"] in ids}
    assert geo.keys() == ids and len(ids) == len(mask["space_ids"])
    norm = median(a for a, _, _ in geo.values())
    degree = Counter()
    counts["rooms"] += len(ids)
    for label in ("positive_pairs", "negative_pairs"):
        for a, b in mask[label]:
            assert a in ids and b in ids and a != b
            counts[label] += 1
            if label == "positive_pairs":
                degree.update((a, b))
            if "unknown" not in (kind[a], kind[b]):
                key = "|".join(sorted((kind[a], kind[b])))
                pairs[key][source][label] += 1
    for k in sorted(ids):
        if kind[k] == "unknown":
            counts["untyped_rooms"] += 1
            continue
        area, aspect, fill = geo[k]
        size = sizes[group[k]]
        yield kind[k], dict(area_ratio=area / norm, aspect=aspect, rectangularity=fill,
                            degree=degree[k], group_size=size, same_type_fraction=same[group[k], kind[k]] / size)


def build():
    manifest, training = split()
    by_type = defaultdict(lambda: defaultdict(list))
    pairs = defaultdict(lambda: defaultdict(Counter))
    counts = Counter()
    for i, source in training.items():
        for kind, row in observations(i, source, manifest["input_hashes"][i], pairs, counts):
            by_type[kind][source].append(row)
    types = {}
    for kind, groups in sorted(by_type.items()):
        if len(groups) >= 3:
            keys = next(iter(groups.values()))[0]
            profile = {k: round(median(median(r[k] for r in rows) for rows in groups.values()), 6)
                       for k in keys}
            types[kind] = dict(profile, rooms=sum(map(len, groups.values())), sources=len(groups))
    links = {}
    for key, groups in sorted(pairs.items()):
        if len(groups) >= 3:
            rates = [c["positive_pairs"] / sum(c.values()) for c in groups.values()]
            links[key] = dict(support=len(groups), rate=round(sum(rates) / len(rates), 6),
                              reviewed=sum(sum(c.values()) for c in groups.values()))
    return dict(
        training=dict(run=RUN.relative_to(REPO).as_posix(), fold=0, training_folds=[2, 3, 4],
                      intersection="m-MediGraph/datasets/splits.json partitions.train",
                      mask=MASK, samples=training, plans=len(training), sources=len(set(training.values())),
                      manifest_sha256=sha256((RUN / "manifest.json").read_bytes()).hexdigest(),
                      source_split_sha256=manifest["source_split"], **counts),
        definitions=dict(
            types="Median of source medians, >=3 sources. Untyped rooms excluded from profiles.",
            area_ratio="Polygon area relative to median eligible room area of the same plan. No scale.",
            aspect="Long / short side of minimum-area bounding rectangle.",
            rectangularity="Polygon area / minimum-area bounding rectangle area.",
            degree="Reviewed direct access count in the induced graph. Not door count.",
            group_size="Historical candidate organization size, including self. Proxy only.",
            same_type_fraction="Fraction of the historical group sharing the room type, including self.",
            pairs="Mean source positive fraction among reviewed pairs only, >=3 sources. Not likelihood.",
        ),
        types=types, pairs=links,
    )


if __name__ == "__main__":
    artifact = build()
    (HERE / "history.json").write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
