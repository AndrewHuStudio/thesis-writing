"""Compare frozen plans, the equal-pitch control and held-out observations."""

import csv
from collections import defaultdict
from math import log
from statistics import mean, median

from experiments.layout12.commissions import questions
from experiments.layout14.batch import read, write
from experiments.layout14.draw_dims import measurements
from tools.layout15.measure import assess, schedule

from .survey import BASE

BEFORE = BASE.parent / "layout14" / "runs" / "matrix"
QUERIES = ("Base", "Mixed", "Medium", "Large", "Campus", "Regional")


def old(q):
    path = BEFORE / (q + "-forum-joint-seam")
    if read(path / "request.json") != questions()[q]:
        raise ValueError("Different brief")
    return read(path / "r01.json")


def issued(label):
    return read(BASE / "issued" / (label + ".json"))


def distribution(rows):
    by = defaultdict(list)
    for r in rows:
        if r["reference"] == "clinic":
            by[r["kind"]].append(r)
    return {
        k: {
            "n": len(v),
            "plans": len({r["plan"] for r in v}),
            "relative": median(r["relative"] for r in v),
            "aspect": median(r["aspect"] for r in v if r["aspect"]) if any(r["aspect"] for r in v) else None,
        }
        for k, v in by.items()
        if len(v) >= 5 and len({r["plan"] for r in v}) >= 2
    }


def compare(s, refs):
    rooms = s["rooms"].values()
    scale = median(r["sqm"] for r in rooms if r["kind"] == "consultation")
    gaps = {}
    for key, row in refs.items():
        if key in {"corridor", "lobby", "vestibule"}:
            continue
        local = [r for r in rooms if r["kind"] == key]
        if not local:
            continue
        area = median(r["sqm"] for r in local) / scale
        shape = median(max(r["m"]) / min(r["m"]) for r in local)
        gaps[key] = {
            "n": len(local),
            "area": round(area, 5),
            "aspect": round(shape, 5),
            "area_error": abs(log(area / row["relative"])),
            "shape_error": abs(log(shape / row["aspect"])) if row["aspect"] else None,
        }
    return gaps


def check(plan):
    q = assess(plan)
    m = plan["metrics"]
    s = schedule(plan)
    mm = measurements(plan)
    for k, r in s["rooms"].items():
        assert [round(a * 1000) for a in r["m"]] == [int(z) for z in mm["room_mm"][k]]
        assert abs(r["sqm"] - mm["room_usable_m2"][k]) < 1e-5
    for key in [
        "full_m",
        "patient_m",
        "staff_wait",
        "staff_count",
        "waste_public",
        "waste_count",
        "clean_soiled_overlap_m",
        "traffic_share",
        "same_wait",
        "open_stations",
        "lobby_usable",
        "footprint_m2",
        "collisions",
        "outside_m2",
    ]:
        q[key] = m[key]
    return q, s


def main():
    refs = {k: distribution(read(BASE / (k + ".json"))) for k in ["test", "val"]}
    write(BASE / "benchmark.json", refs)
    summary = {}
    schedules = {}
    errors = {}
    for q in QUERIES:
        summary[q + "-14"], schedules[q + "-14"] = check(old(q))
    for row in read(BASE / "issued.json"):
        if not row["ok"]:
            continue
        label = row["label"]
        result = issued(label)
        plan = result["plan"]
        assert result["check"]["ok"] and result["report"]["ok"] and result["clearance"]["ok"]
        assert all(u["column_review"]["ok"] for u in result["bypass"].values())
        assert {r["id"] for r in plan["rooms"] if r["id"].startswith("brief:")} == {
            "brief:" + s["key"] + ":1" for s in result["case"]["schedule"]
        }
        q, s = check(plan)
        q.update(
            drift=result["drift"],
            pitch=plan["grid"]["pitch"],
            bypass_staff=result["bypass"]["staff"]["after"],
            bypass_waste=result["bypass"]["waste"]["after"],
        )
        if q["same_wait"] != q["clinics"] or not q["lobby_usable"]:
            raise ValueError(label)
        summary[label] = q
        schedules[label] = s
    for label, s in schedules.items():
        errors[label] = {k: compare(s, r) for k, r in refs.items()}
        for split, gaps in errors[label].items():
            for key in ("area_error", "shape_error"):
                summary[label][split + "_" + key] = round(
                    mean(g[key] for g in gaps.values() if g[key] != None), 5
                )
    for label, s in schedules.items():
        if not label.endswith("-load"):
            continue
        other = schedules[label[:-5]]["rooms"]
        fixed = [(r, other[k]) for k, r in s["rooms"].items() if k.startswith("brief:")]
        summary[label]["changed"] = sum(r["m"] != v["m"] for r, v in fixed)
        summary[label]["total"] = len(fixed)
    write(BASE / "comparisons.json", errors)
    write(BASE / "schedules.json", schedules)
    write(BASE / "summary.json", summary)
    keys = ["label", "straight_m"] + [
        k for k, v in summary["Base-fold"].items() if not isinstance(v, (list, dict))
    ]
    with (BASE / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, keys, extrasaction="ignore")
        w.writeheader()
        for label, q in summary.items():
            w.writerow(dict(q, label=label, straight_m=q["straight"]["m"]))
            print(
                label,
                q["count"],
                q["straight"]["m"],
                round(q["full_m"], 1),
                q["test_area_error"],
                q["test_shape_error"],
            )


if __name__ == "__main__":
    main()
