"""Repeat the original-coordinate, geometric, clinical and paired checks on saved designs."""

import csv
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from statistics import mean, median

from experiments.layout17.analysis import inspect
from experiments.layout17.cases import lots
from tools.layout17.agents import reassess
from tools.layout17.measure import distance, distinct, mass
from tools.layout17.topology import program
from tools.layout18.geometry import exposure
from tools.layout18.judgment import measure
from tools.layout_geometry.audit import fingerprint

from .batch import BASE, read, write
from .holdout import FREEZE, manifest
from .refine import routes

ARMS = ["original", "aligned", "rules", "stats", "semantic", "frequency", "mlp", "gcn", "reflect", "full"]
NAMES = ["Base", "Medium", "Large", "Campus", "Regional", "Elbow", "Slender", "Diagonal"]
FIELDS = (
    "indoor",
    "approach",
    "total",
    "urgent",
    "straight",
    "share",
    "staff_wait",
    "waste_public",
    "staff_overlap",
    "staff_worst",
    "logistics_worst",
    "waste_worst",
    "supply",
    "clean_pairs",
    "blind",
    "windows",
    "fissure",
)


def audit(path):
    r = read(path)
    f = inspect(r)
    objectives = measure(r)
    visibility = exposure(r["plan"])
    if "objectives" in r:
        assert r["objectives"] == objectives and r["exposure"] == json.loads(json.dumps(visibility))
    intake = program(r["request"])
    assert r["case"]["vertical"] == intake["vertical"]
    report = {
        "case": path.stem,
        "batch": path.parent.parent.name,
        "verified": f["world_checked"],
        "method": r["method"],
        "index": r.get("index"),
        "digest": fingerprint(r["plan"]),
        "rooms": f["rooms"],
        "clinics": f["clinic_count"],
        "hospital": f["load"],
        "indoor": f["walks_m"],
        "approach": f["main_approach_m"],
        "windows": visibility["by_use"]["consultation"]["window"],
        "courts": f["courts_m2"],
        "warnings": f["warnings"],
        "columns": f["columns"],
        "corners": f["corners"],
        "report": bool(r["report"]["ok"]),
        **routes(r | {"objectives": objectives}),
    }
    if report["batch"] in ("showcase", "holdout"):
        issues, metrics, _ = reassess(intake, r["case"], r["plan"], r["organization"])
        assert not issues, (path.name, issues)
        assert fingerprint(metrics["hospital"]) == fingerprint(r["review"])
        report["reassessed"] = True
    return report


def arm(name, k):
    subset = "baseline" if name in ARMS[:2] else "ablation"
    return read(BASE / subset / "runs" / (name + "-" + k + ".json"))


def controls(rows):
    data = {r["case"]: r for r in rows if r["batch"] in {"baseline", "ablation"}}
    means = {}
    for k in NAMES:
        ref = arm("original", k)
        for name in ARMS:
            r = arm(name, k)
            assert r["request"] == ref["request"] and r["config"] == ref["config"]
            assert r["approved"] == ref["approved"] and r["keys"], (name, k)
    for name in ARMS:
        group = [data[name + "-" + k] for k in NAMES]
        means[name] = {f: round(mean(r[f] for r in group), 5) for f in FIELDS}
    effects = {}
    for left, right in [
        ("original", "aligned"),
        ("rules", "stats"),
        ("stats", "semantic"),
        ("semantic", "frequency"),
        ("semantic", "mlp"),
        ("semantic", "gcn"),
        ("semantic", "reflect"),
        ("frequency", "full"),
        ("reflect", "full"),
        ("original", "full"),
        ("aligned", "full"),
    ]:
        pair = {}
        for f in FIELDS:
            d = [round(data[right + "-" + k][f] - data[left + "-" + k][f], 5) for k in NAMES]
            pair[f] = {
                "mean": round(mean(d), 5),
                "median": median(d),
                "shorter": sum(v < 0 for v in d),
                "longer": sum(v > 0 for v in d),
                "delta": dict(zip(NAMES, d)),
            }
        effects[left + "-" + right] = pair
    return {"mean": means, "effects": effects}


def pairwise(keys):
    p = {k: read(BASE / "showcase/issued" / ("study-" + k + ".json")) for k in keys}
    first = next(iter(p.values()))
    assert all(r["case"]["vertical"] == first["case"]["vertical"] for r in p.values())
    results = []
    for a, b in combinations(keys, 2):
        x, y = p[a]["plan"], p[b]["plan"]
        results.append(
            {"a": a, "b": b, "different": distinct(x, y), "distance": distance(mass(x), mass(y))}
        )
    return results


def revisions():
    table = {}
    for p in sorted((BASE / "showcase/runs").glob("*.json")):
        r = read(p)
        if not r.get("selection"):
            continue
        passed = [t for t in r["trials"] if t["ok"]]
        chosen = next(t for t in passed if t["index"] == r["selection"][0])
        assert chosen == [t for t in passed if t["decision"]["adopt"]][-1]
        table[p.stem] = {
            "first": passed[0]["index"],
            "last": chosen["index"],
            "adopt": [t["index"] for t in passed if t["decision"]["adopt"]],
            "local": [t["index"] for t in passed if t["stage"] == "local"],
            "before": passed[0]["objectives"],
            "after": chosen["objectives"],
        }
    return table


def main():
    assert manifest() == read(FREEZE)
    batches = ("baseline", "pilot", "revision", "ablation", "showcase", "holdout", "refine")
    paths = [p for x in batches for p in sorted((BASE / x / "issued").glob("*.json"))]
    with ProcessPoolExecutor(max_workers=10) as pool:
        rows = list(pool.map(audit, paths))
    campus = pairwise(["Campus", "Campus-2", "Campus-3", "Campus-4", "Campus-5"])
    assert all(t["different"] and t["distance"] >= 0.16 for t in campus)
    summary = {
        "controls": controls(rows),
        "campus": campus,
        "lots": pairwise(list(lots())),
        "redesign": revisions(),
        "records": rows,
    }
    write(BASE / "analysis.json", summary)
    with (BASE / "summary.csv").open("w", encoding="utf-8-sig", newline="") as target:
        out = csv.DictWriter(target, fieldnames=sorted(set().union(*(r.keys() for r in rows))))
        out.writeheader()
        out.writerows(rows)
    print("verified", len(rows), "clinical_rechecks", sum(bool(r.get("reassessed")) for r in rows))


if __name__ == "__main__":
    main()
