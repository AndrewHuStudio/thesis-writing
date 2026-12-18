"""Measure annotated polygons. A common unit is a within-sheet proxy, never a metric observation."""

import re
from collections import Counter, defaultdict
from hashlib import sha256
from statistics import median

import numpy as np
import shapely as sh

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout11.survey import inputs
from experiments.layout14.batch import read, write
from experiments.layout14.precedent import CHAINS, SURVEY, SURVEY_HASH

BASE = ACCEPTANCE / "layout15"

MATCH = {
    "weak_current": "弱电|电信|网络机|信息机",
    "clean": "洁具|清洁|清扫|保洁",
    "linen": "布草|被服|被单|洁衣",
    "draw": "采血|抽血",
    "medicine_store": "药库|药品储|药品存|药品库",
    "duty": "值班",
    "expert": "^专家$|专家诊室|特需诊室",
    "specialist": "牙科诊|口腔诊|眼科诊|耳鼻喉诊|专科诊|妇科诊|骨科诊",
    "ordinary": "^普通诊室$|^诊室$|^门诊诊室$",
    "equipment": "设备间|器械间|器械库",
    "plant": "空调机房|新风机房|设备机房",
    "dispensing": "调剂|配药|摆药",
    "infusion": "输液",
    "pharmacy_store": "药品|药库",
}


def quant(seq):
    return np.quantile(seq, [0.15, 0.25, 0.5, 0.75, 0.85]).round(5).tolist() if seq else []


def feature(rows):
    nearest = Counter(k for r in rows for k in r["direct"])
    common = Counter(k for r in rows for k in r["same_zone"])
    metrics = [r["sqm"] for r in rows if r["sqm"]]
    return {
        "n": len(rows),
        "plans": sorted({r["plan"] for r in rows}),
        "metric_n": len(metrics),
        "area_m2": quant(metrics),
        "relative": quant([r["relative"] for r in rows]),
        "aspect": quant([r["aspect"] for r in rows if r["aspect"]]),
        "front": quant([r["front"] for r in rows if r["front"]]),
        "entry": quant([r["entry"] for r in rows if r["entry"] is not None]),
        "adjacent": dict(nearest.most_common(12)),
        "zone": dict(common.most_common(12)),
    }


def measure(p, spaces):
    code = p["id"]
    scale = None
    if code in CHAINS:
        scale = [(ticks[-1] - ticks[0]) * 1000 / sum(chain) for _, ticks, chain in CHAINS[code]]
    data = {r["id"]: r for r in p["objects"]}
    typical = [
        r["area"]
        for r in data.values()
        if r["kind"] == "consultation" and r["eligible"] and r["level"] == "room" and r["area"] > 0
    ]
    base = median(typical) if len(typical) >= 3 else 1
    graph = defaultdict(list)
    for a, b in p["edges"]["access"]:
        if a in data and b in data:
            graph[a].append(b)
            graph[b].append(a)
    for key, r in data.items():
        if not r["eligible"] or r["scope"] in {"emergency", "inpatient", "infectious_outpatient"}:
            continue
        if r["level"] == "functional_block" or r["known"] != "confirmed":
            continue
        if r["kind"] == "building_services" and "井" in r["name"]:
            continue
        xy = spaces[key]["polygon_px"]
        poly = sh.Polygon(xy)
        if not poly.is_valid or poly.area <= 0:
            continue
        metric = round(poly.area / scale[0] / scale[1], 4) if scale else None
        if r["fill"] < 0.70 and r["kind"] not in {"hall", "lobby", "corridor", "waiting"}:
            continue
        shape = r["aspect"]
        yield {
            "plan": code,
            "space": key,
            "name": r["name"],
            "kind": r["kind"],
            "sqm": metric,
            "relative": round(r["area"] / base, 5),
            "reference": "clinic" if len(typical) >= 3 else "sheet",
            "aspect": round(max(shape, 1 / shape), 4) if shape else None,
            "front": r["front"],
            "entry": r["entry_dist"],
            "zone": r["zone"],
            "direct": [data[o]["kind"] for o in graph[key]],
            "same_zone": [data[o]["kind"] for o in graph[key] if r["zone"] and data[o]["zone"] == r["zone"]],
        }


def main():
    BASE.mkdir(parents=True, exist_ok=True)
    records = defaultdict(list)
    samples, _, _, splits, info = inputs()
    if sha256(SURVEY.read_bytes()).hexdigest() != SURVEY_HASH:
        raise ValueError("Stale survey")
    data = {p["id"]: p for p in read(SURVEY)}
    sources = {}
    for item in samples:
        key = item["sample_id"]
        p = data[key]
        path = item["files"]["annotation"]
        f = ROOT.parent / path["path"]
        if sha256(f.read_bytes()).hexdigest() != path["sha256"] or splits[key] != p["split"]:
            raise ValueError("Source mismatch " + key)
        sources[key] = path["sha256"]
        spaces = {r["id"]: r for r in read(f)["spaces"]}
        records[p["split"]].extend(measure(p, spaces))
    train = records["train"]
    table = {k: feature([r for r in train if r["kind"] == k]) for k in sorted({r["kind"] for r in train})}
    labels = {
        k: feature(
            [
                r
                for r in train
                if re.search(pattern, r["name"])
                and r["kind"] not in {"corridor", "hall", "vertical_core", "lobby"}
                and (k not in {"ordinary", "specialist", "expert"} or r["kind"] == "consultation")
            ]
        )
        for k, pattern in MATCH.items()
    }
    for split, values in records.items():
        write(BASE / (split + ".json"), values)
    write(
        BASE / "observations.json",
        {
            "kinds": table,
            "labels": labels,
            "survey_sha256": SURVEY_HASH,
            "annotations": sources,
            "input": info["sources"],
            "partition": splits,
            "metric_plans": sorted(CHAINS),
            "quantiles": [0.15, 0.25, 0.5, 0.75, 0.85],
        },
    )
    print({k: len(v) for k, v in records.items()})
    for k, v in labels.items():
        print(k, v["n"], v["metric_n"], v["relative"][2:3])


if __name__ == "__main__":
    main()
