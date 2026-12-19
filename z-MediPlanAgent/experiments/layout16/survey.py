"""Whole annotation census. Preserve acute, ward and technical scopes before filtering."""

import re
from collections import Counter, defaultdict
from hashlib import sha256

import networkx as nx
import numpy as np
import shapely as sh

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout11.survey import inputs
from experiments.layout14.batch import read, write
from experiments.layout14.precedent import CHAINS, SURVEY, SURVEY_HASH

BASE = ACCEPTANCE / "layout16"
PATTERN = r"神经内科|心血管内科|消化内科|神经外科|口腔|耳鼻喉|全科|妇产|妇科|产科|老年|儿科|内科|外科|骨科|眼科|皮肤|中医|康复|呼吸|肿瘤|乳腺|牙科|泌尿|内分泌|心内|疼痛|精神|风湿|肾内|感染"
DOMAINS = ("clinic", "acute", "diagnostic", "pharmacy", "ward", "support", "public", "circulation", "other")


def function(v):
    k, s = v["kind"], v["scope"]
    if k in ("corridor", "vertical_core", "vestibule", "entrance"):
        return "circulation"
    if s == "emergency" or k == "resuscitation":
        return "acute"
    if s == "inpatient" or k == "ward":
        return "ward"
    if k in ("pharmacy", "pharmacy_counter") or re.search("药库|取药|调剂", v["name"]):
        return "pharmacy"
    if k in ("imaging", "laboratory") or s == "shared_medical_technical":
        return "diagnostic"
    if (
        k
        in (
            "office",
            "staff_support",
            "waste_handling",
            "building_services",
            "equipment_room",
            "hospital_logistics",
            "storage",
            "sterile_supply",
            "building_control",
        )
        or s == "institutional_operations"
    ):
        return "support"
    if k in ("hall", "toilet", "registration", "service", "retail_service") or s == "shared_public_service":
        return "public"
    if s in ("outpatient", "infectious_outpatient", "preventive_health") or k in (
        "consultation",
        "treatment",
        "examination",
    ):
        return "clinic"
    return "other"


def quant(values):
    return np.quantile(values, [0.25, 0.5, 0.75]).round(5).tolist() if values else []


def measure(p, ann):
    code = p["id"]
    scale = None
    if code in CHAINS:
        scale = np.prod([(ticks[-1] - ticks[0]) * 1000 / sum(dims) for _, ticks, dims in CHAINS[code]])
    raw = {r["id"]: r for r in ann["spaces"]}
    counts = Counter()
    area = Counter()
    names = set()
    kinds = {}
    groups = set()
    graph = nx.Graph()
    pairs = Counter()
    metrics = defaultdict(list)
    skipped = Counter()
    for r in p["objects"]:
        if r["level"] in ("functional_block", "landscape") or r["kind"] in ("landscape", "courtyard"):
            skipped[r["level"]] += 1
            continue
        poly = sh.Polygon(raw[r["id"]]["polygon_px"])
        if poly.area <= 0 or not poly.is_valid:
            skipped["invalid"] += 1
            continue
        key = function(r) if r["known"] == "confirmed" else "other"
        kinds[r["id"]] = key
        counts[key] += 1
        area[key] += poly.area
        if key == "clinic":
            names.update(re.findall(PATTERN, r["name"]))
            if r["kind"] == "consultation" and r["group"] is not None:
                groups.add(r["group"])
        if key == "circulation" or r["kind"] == "hall":
            graph.add_node(r["id"])
        metrics[key].append(poly.area)
    for a, b in p["edges"]["access"]:
        if a in kinds and b in kinds and kinds[a] != kinds[b]:
            pairs["/".join(sorted((kinds[a], kinds[b])))] += 1
        if a in graph and b in graph:
            graph.add_edge(a, b)
    total = sum(area.values())
    return {
        "id": code,
        "title": p["title"],
        "split": p["split"],
        "floor": p["floor"],
        "category": p["category"],
        "raw": len(raw),
        "excluded": skipped,
        "n": sum(counts.values()),
        "counts": counts,
        "named": sorted(names),
        "named_count": len(names) if names else None,
        "clinic_patches": len(groups),
        "shares": {k: round(area[k] / total, 6) if total else None for k in DOMAINS},
        "area_estimate": round(total / scale, 2) if scale else None,
        "size_by_use": {
            k: quant([a / scale if scale else a / total for a in seq]) for k, seq in metrics.items()
        },
        "unit": "m2" if scale else "sheet_fraction",
        "access": pairs,
        "entries": len(p["entrances"]),
        "branches": sum(d >= 3 for _, d in graph.degree),
        "loops": len(nx.cycle_basis(graph)),
        "components": nx.number_connected_components(graph),
    }


def summarize(rows):
    cols = ["named_count", "clinic_patches", "entries", "branches", "loops", "n"]
    return {
        "plans": [r["id"] for r in rows],
        "n": len(rows),
        "with_name": sum(bool(r["named"]) for r in rows),
        "features": {k: quant([r[k] for r in rows if r[k] is not None]) for k in cols},
        "shares": {k: quant([r["shares"][k] for r in rows]) for k in DOMAINS},
        "present": {k: sum(k in r["counts"] for r in rows) for k in DOMAINS},
        "links": dict(sum((Counter(r["access"]) for r in rows), Counter()).most_common(12)),
    }


def main():
    BASE.mkdir(exist_ok=True, parents=True)
    samples, _, _, split, info = inputs()
    if sha256(SURVEY.read_bytes()).hexdigest() != SURVEY_HASH:
        raise ValueError("Survey changed")
    plans = {p["id"]: p for p in read(SURVEY)}
    rows = []
    for s in samples:
        key = s["sample_id"]
        record = s["files"]["annotation"]
        f = ROOT.parent / record["path"]
        if sha256(f.read_bytes()).hexdigest() != record["sha256"] or split[key] != plans[key]["split"]:
            raise ValueError("Annotation mismatch " + key)
        rows.append(measure(plans[key], read(f)) | {"sha256": record["sha256"]})
    write(BASE / "census.json", rows)
    first = [r for r in rows if r["floor"] == "首层" and r["n"]]
    bins = {"small": (0, 60), "medium": (60, 150), "large": (150, 1e6)}
    summary = {
        "sheets": len(rows),
        "objects": sum(t["raw"] for t in rows),
        "first": summarize(first),
        "inputs": info["sources"],
        "floors": Counter(t["floor"] for t in rows),
    }
    for k, (lo, hi) in bins.items():
        records = [r for r in first if lo <= r["n"] < hi]
        summary[k] = summarize(records)
        summary["train_" + k] = summarize([r for r in records if r["split"] == "train"])
    write(BASE / "cohort.json", summary)
    for k in ["first", *bins, *("train_" + i for i in bins)]:
        d = summary[k]
        print(
            k,
            d["n"],
            d["with_name"],
            [values[1] if values else None for values in d["features"].values()],
            {key: round(values[1] * 100, 1) for key, values in d["shares"].items() if values},
        )
    print(summary["objects"], summary["floors"])


if __name__ == "__main__":
    main()
