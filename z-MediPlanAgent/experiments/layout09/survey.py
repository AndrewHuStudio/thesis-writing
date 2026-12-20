"""Survey annotator-defined clinical scopes. No metric scale inferred from image pixels."""

from collections import Counter
from hashlib import sha256
import json
from math import sqrt, pi
from statistics import median
import numpy as np
from shapely import Polygon, STRtree, union_all, get_parts
from tools.medigraph import DATASETS
from experiments.layout07bf.run import get, write
from . import BASE, ROOT, OUT

DATA = DATASETS


def read(key):
    manifest = (DATA / "manifest.json").read_bytes()
    assert sha256(manifest).hexdigest() == get(BASE / "survey.json")["manifest"]
    s = next(r for r in json.loads(manifest)["samples"] if r["sample_id"] == key)
    for f in s["files"].values():
        content = (ROOT.parent / f["path"]).read_bytes()
        assert sha256(content).hexdigest() == f["sha256"]
    raw = (ROOT.parent / s["files"]["annotation"]["path"]).read_text("utf-8-sig")
    nodes = json.loads(raw)["spaces"]
    return nodes


def close(g, r):
    return g.buffer(r, join_style="mitre", mitre_limit=2).buffer(-r, join_style="mitre", mitre_limit=2)


def cases(nodes):
    courtyard = [p for p in nodes if p["type"] in ("landscape", "courtyard")]
    parts = [p for p in nodes if p not in courtyard]
    blocks = [Polygon(p["polygon_px"]) for p in parts]
    room = [g.area for p, g in zip(parts, blocks) if p["level"] == "room"]
    span = sqrt(median(room or [g.area for g in blocks]))
    return parts, blocks, courtyard, span


def margins(mass, span):
    main = max(get_parts(mass), key=lambda g: g.area)
    hull = main.convex_hull
    whole = Polygon(main.exterior)
    holes = [Polygon(v).area / span**2 for v in main.interiors]
    return dict(
        main_share=main.area / mass.area,
        hull_fill=whole.area / hull.area,
        excess=whole.length / hull.length - 1,
        compact=4 * pi * main.area / main.length**2,
        enclosed=sum(holes) * span**2 / hull.area,
        major_holes=sum(h >= 1 for h in holes),
        slit_proxy=(close(whole, 0.5 * span) - whole).area / hull.area,
        box_fill=main.area / main.minimum_rotated_rectangle.area,
    )


def contacts(parts, blocks, span, tolerance):
    tree = STRtree(blocks)
    shared = 0
    count = 0
    mixed = set()
    for i, (obj, g) in enumerate(zip(parts, blocks)):
        region = g.boundary.buffer(tolerance * span, quad_segs=2)
        for j in tree.query(region):
            if j <= i or obj["scope"] == parts[j]["scope"]:
                continue
            length = (blocks[j].boundary & region).length
            if length >= 0.4 * span:
                count += 1
                mixed.update((obj["scope"], parts[j]["scope"]))
                shared += length
    return dict(pairs=count, scopes=len(mixed), span_units=shared / span)


def survey():
    old = get(BASE / "survey.json")
    rows = []
    for meta in old["rows"]:
        key = meta["sample"]
        nodes = read(key)
        parts, blocks, garden, span = cases(nodes)
        mass = union_all(blocks)
        row = dict(
            sample=key,
            rooms=meta["rooms"],
            nodes=len(nodes),
            scale_px=span,
            courts=Counter(p["type"] for p in garden),
            scopes=len({p["scope"] for p in parts}),
            joins={},
            levels={},
        )
        for ratio in [0.02, 0.05, 0.10]:
            row["joins"][str(ratio)] = contacts(parts, blocks, span, ratio)
            row["levels"][str(ratio)] = margins(close(mass, ratio * span / 2), span)
        rows.append(row)
    assert len(rows) == 110
    summary = {}
    for name, group in [("all", rows), ("medium", [r for r in rows if 30 <= r["rooms"] <= 60])]:
        for ratio in ["0.02", "0.05", "0.1"]:
            vals = [r["levels"][ratio] for r in group]
            multi = [r for r in group if r["scopes"] > 1]
            summary[name + ratio] = dict(
                n=len(vals),
                reliable=sum(r["main_share"] >= 0.9 for r in vals),
                holes=sum(r["major_holes"] > 0 for r in vals),
                garden=sum(bool(r["courts"]) for r in group),
                mix=len(multi),
                contact=sum(r["joins"][ratio]["pairs"] > 0 for r in multi),
                per_scope_pairs=median(r["joins"][ratio]["pairs"] for r in multi),
                quartiles={
                    k: np.round(np.percentile([q[k] for q in vals], [25, 50, 75]), 4).tolist()
                    for k in vals[0]
                },
            )
    OUT.mkdir(exist_ok=True, parents=True)
    write(OUT / "survey.json", dict(rows=rows, summary=summary, manifest=old["manifest"]))
    print(summary["all0.05"], summary["medium0.05"])


if __name__ == "__main__":
    survey()
