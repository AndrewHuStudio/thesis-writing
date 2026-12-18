"""Rebuild Layout12 raw measurements, training-only summary, controls and holdout diagnostics."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout11.survey import DATA, digest, inputs
from tools.layout12.priors import FILE, REFERENCE_SHA, SPLITS_SHA

from .survey_fit import arrivals, by_kind, evaluate, fit, links
from .survey_measure import measure

OUT = ACCEPTANCE / "layout12/survey"


def write_json(path, data, *, indent=None):
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=indent) + "\n"
    path.write_bytes(encoded.encode("utf-8"))


def write_csv(name, rows):
    with (OUT / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
                for key, value in row.items()
            })


def validate():
    raw = (DATA / "splits.json").read_bytes()
    if digest(raw) != SPLITS_SHA:
        raise ValueError("Unexpected partition manifest")
    split = json.loads(raw)
    for name, hexdigest in split["assets_sha256"].items():
        if digest((DATA / name).read_bytes()) != hexdigest:
            raise ValueError("Fingerprint mismatch " + name)
    ids = [key for part in split["partitions"].values() for key in part]
    if len(set(ids)) != len(ids):
        raise ValueError("Overlapping partition labels")
    sem = defaultdict(dict)
    for rec in map(json.loads, (DATA / "space_semantics.jsonl").read_bytes().splitlines()):
        plan = sem[rec["sample_id"]]
        if rec["space_id"] in plan:
            raise ValueError("Duplicate semantic instance")
        plan[rec["space_id"]] = rec
    features = np.load(DATA / "features/node_features.npy", allow_pickle=False)
    if features.shape != (sum(map(len, sem.values())), 74):
        raise ValueError("Semantic feature matrix mismatch")
    return split, sem


def historical():
    """Read archived first-ranked designs only. No recomputation or modification of Layout11."""
    records = []
    for batch, expected in (("historic", 26), ("heldout", 21)):
        paths = sorted((ACCEPTANCE / "layout11" / batch).glob("*/r01.json"))
        if len(paths) != expected:
            raise FileNotFoundError(f"Need {expected} archived {batch} first designs")
        for path in paths:
            raw, plan, ranking = [json.loads((path.parent / f).read_bytes())
                                  for f in ("input.json", path.name, "result.json")]
            if ranking["options"][0]["digest"] != plan["digest"]:
                raise ValueError("Not first design " + str(path))
            rooms = {r["id"]: r for r in plan["rooms"]}
            requested = Counter((r["kind"], r["name"], r["group"], r["area"]) for r in raw["schedule"]
                                for _ in range(r["count"]))
            received = Counter((r["kind"], r["name"], r["group"], r["target"])
                               for r in rooms.values() if r["kind"] != "corridor")
            if requested != received:
                raise ValueError("Schedule mismatch " + str(path))
            front, = [d for d in plan["doors"] if d["id"] == "E-patient"]
            first, = [rooms[key] for key in front["spaces"] if key in rooms]
            x, y, a, b = first["clear"]
            solid = [r for r in rooms.values() if r["kind"] not in {"corridor", "hall"}]
            halls = [r for r in rooms.values() if r["kind"] == "hall"]
            records.append({
                "batch": batch, "id": raw["id"], "digest": plan["digest"], "rooms": len(solid),
                "target_15_18": sum(r["target"] in (15, 18) for r in solid),
                "net_15_18": sum(round(r["net"], 2) in (15, 18) for r in solid),
                "max_area_error": round(max(abs(r["net"] - r["target"]) for r in solid), 6),
                "halls": len(halls), "named_wait": sum("候诊" in r["name"] for r in halls),
                "arrival": first["name"], "first": first["kind"], "short_m": round(min(a-x, b-y), 4),
                **{kind: sorted({r["group"] for r in solid if r["kind"] == kind})
                   for kind in ("pharmacy", "pharmacy_counter", "registration")},
            })
    write_csv("layout11", records)
    return {
        "n": len(records), "first": Counter(r["first"] for r in records),
        "arrival": Counter(r["arrival"] for r in records),
        "foyer_depth": Counter(str(r["short_m"]) for r in records if r["arrival"] == "公共门厅"),
        "max_area_error": max(r["max_area_error"] for r in records),
        "all_general": sum(all(r[key] == ["全科"] for key in ("pharmacy", "pharmacy_counter", "registration"))
                           for r in records),
        **{key: sum(r[key] for r in records) for key in ("rooms", "target_15_18", "net_15_18",
                                                        "halls", "named_wait")},
    }


def summary(rows):
    objects = [obj for row in rows for obj in row["objects"]]
    gates = [gate for row in rows for gate in row["entrances"]]
    return {
        "plans": len(rows), "objects": len(objects), "categories": Counter(r["category"] for r in rows),
        "floors": Counter(r["floor"] for r in rows), "classification": Counter(r["status"] for r in rows),
        "roles": Counter(e["role"] for e in gates), "codes": Counter(e["entrance_type"] for e in gates),
        "first": Counter(e["first"] for e in gates),
        "plans_with_gates": sum(bool(r["gates"]) for r in rows),
        "plans_with_entrance_space": sum(any(x["kind"] == "entrance" for x in r["objects"]) for r in rows),
        "area_ratios": sum(obj["area_ratio"] is not None for obj in objects),
        "level": Counter(obj["level"] for obj in objects),
        "known": Counter(obj["known"] for obj in objects), "scope": Counter(obj["scope"] for obj in objects),
        "types": Counter(obj["kind"] for obj in objects), "zones": Counter(obj["zone"] for obj in objects),
        "raw_types": Counter(obj["raw_type"] for obj in objects),
        "raw_relations": sum((row["raw_edges"] for row in rows), Counter()),
        "direct_access": sum(row["access_n"] for row in rows),
        "n_lobby": sum(r["lobby"] for r in rows), "n_waiting": sum(r["waiting"] for r in rows),
        "coherent": sum(r["main_share"] >= 0.9 for r in rows),
        "measured_axis": sum(obj["front"] is not None for obj in objects),
        "eligible": sum(obj["eligible"] for obj in objects),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="Update the checked training reference")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    split, semantics = validate()
    samples, reviewed, _, parts, info = inputs()
    info["program"].update({p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
                            for p in sorted(Path(__file__).parent.glob("survey*.py"))})
    info["program"]["tools/layout12/priors.py"] = digest((ROOT / "tools/layout12/priors.py").read_bytes())
    rows = [measure(sample, reviewed[k], semantics[k], parts[k])
            for sample in samples for k in (sample["sample_id"],)]
    priors = fit(rows, split["source_groups"], info["sources"]["splits.json"])
    train = [r for r in rows if r["split"] == "train"]
    first = [r for r in rows if r["floor"] == "首层"]
    stricter = [r for r in first if r["split"] == "train" and r["category"] == "A"
                and r["status"] == "accepted" and r["main_share"] >= 0.9]
    summaries = {k: summary(v) for k, v in {"all": rows, "train": train, "first": first,
                                            "restricted": stricter}.items()}
    write_json(OUT / "audit.json", {**summaries, "sources": info}, indent=2)
    write_json(OUT / "plans.json", rows)
    write_csv("plans", [{k: v for k, v in row.items() if not isinstance(v, (dict, list))} for row in rows])
    write_csv("entrances", [{"plan": r["id"], "split": r["split"], **e} for r in rows for e in r["entrances"]])
    write_json(OUT / "strict.json", {"ids": [r["id"] for r in stricter],
                                     "rooms": by_kind(stricter), "arrival": arrivals(stricter)}, indent=2)
    write_json(OUT / "interfaces.json", {t: links(train, t) for t in ("service", "shared_wall")})
    write_json(OUT / "priors.json", priors)
    payload = (OUT / "priors.json").read_bytes()
    if digest(payload) != REFERENCE_SHA:
        raise ValueError("Unexpected training table. Check input and code before publication.")
    if args.publish:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_bytes(payload)
    print("Training digest", digest(payload), flush=True)
    write_json(OUT / "holdout.json", evaluate(priors, rows), indent=2)
    record = historical()
    write_json(OUT / "history.json", record, indent=2)
    print(record)


if __name__ == "__main__":
    main()
