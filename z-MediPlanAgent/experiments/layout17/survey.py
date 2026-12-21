"""Geometry and inter-zone contact priors from the frozen third chapter sample split."""

from collections import Counter
from hashlib import sha256
from itertools import chain

import numpy as np
import shapely as sh

from tools.medigraph import TAXONOMY_PATH
from core.workspace import ACCEPTANCE, ROOT
from experiments.layout11.survey import inputs
from experiments.layout14.batch import read, write
from experiments.layout14.precedent import CHAINS, SURVEY, SURVEY_HASH

BASE = ACCEPTANCE / "layout17"
DOC = ROOT / "../docs/layout/layout17"


def record(row, ann, zones):
    objects = {r["id"]: r for r in row["objects"]}
    known = {k: r["zone"] for k, r in objects.items() if r["zone"] in zones}
    uses = Counter(known.values())
    pairs = Counter()
    for u, v in row["edges"]["access"]:
        if u in known and v in known and known[u] != known[v]:
            pairs["/".join(sorted((known[u], known[v])))] += 1
    bounds = []
    angle = Counter()
    for v in ann["spaces"]:
        if v["level"] in ("landscape", "functional_block"):
            continue
        poly = sh.Polygon(v["polygon_px"])
        if not poly.is_valid or poly.area <= 0:
            continue
        bounds.append(poly)
        xy = np.diff(np.asarray(poly.exterior.coords), axis=0)
        for (x, y), length in zip(xy, np.linalg.norm(xy, axis=1), strict=True):
            angle[round(np.degrees(np.arctan2(y, x)) / 5) % 18] += length
    shell = sh.union_all(bounds)
    peak = angle.most_common(1)[0][0]
    aligned = sum(angle[q % 18] for q in range(peak - 1, peak + 2))
    geom = row["geometry"]["0.05"]
    return {
        "id": row["id"],
        "title": row["title"],
        "floor": row["floor"],
        "split": row["split"],
        "zones": uses,
        "contacts": pairs,
        "branch": row["branches"],
        "loops": row["cycles"],
        "gates": row["gates"],
        "courts": row["courts"],
        "axis_fraction": round(aligned / angle.total(), 4),
        "axis_deg": peak * 5,
        "compact": geom["compact"],
        "box_fill": geom["box_fill"],
        "main": geom["main_share"],
        "coverage": round(shell.area / shell.convex_hull.area, 4),
        "objects": len(bounds),
        "patches": len(row["patches"]),
        "measured_bays": [d / 1000 for _, _, ds in CHAINS.get(row["id"], []) for d in ds],
    }


def main():
    BASE.mkdir(parents=True, exist_ok=True)
    if sha256(SURVEY.read_bytes()).hexdigest() != SURVEY_HASH:
        raise ValueError("Survey changed")
    samples, _, _, split, info = inputs()
    dictionary = read(TAXONOMY_PATH)
    zones = {k: v["label"] for k, v in dictionary["functional_zones"].items() if k.startswith("Z")}
    assert len(zones) == 14
    source = {v["id"]: v for v in read(SURVEY)}
    records = []
    for s in samples:
        key = s["sample_id"]
        if split[key] != "train":
            continue
        path = s["files"]["annotation"]
        f = ROOT.parent / path["path"]
        if sha256(f.read_bytes()).hexdigest() != path["sha256"] or source[key]["split"] != "train":
            raise ValueError("Provenance:" + key)
        records.append(
            record(source[key], read(f), zones)
            | {"sha256": path["sha256"], "image": s["files"]["image"]["sha256"]}
        )
    first = [r for r in records if r["floor"] == "首层"]
    all_pairs = sum((Counter(r["contacts"]) for r in first), Counter())
    quant = {
        k: np.quantile([r[k] for r in first], [0.25, 0.5, 0.75]).round(4).tolist()
        for k in ["branch", "loops", "courts", "patches", "gates", "coverage", "box_fill", "axis_fraction"]
    }
    spans = Counter(chain.from_iterable(r["measured_bays"] for r in first))
    print(len(records), len(first), quant, all_pairs.most_common(9), spans.most_common(5))
    write(
        BASE / "prior.json",
        {
            "cases": len(records),
            "first": len(first),
            "zones": zones,
            "version": dictionary["version"],
            "links": all_pairs,
            "bays": spans,
            "quantiles": quant,
            "sources": info["sources"],
            "plans": records,
        },
    )


if __name__ == "__main__":
    main()
