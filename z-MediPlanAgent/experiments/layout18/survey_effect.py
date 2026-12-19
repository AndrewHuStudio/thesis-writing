"""Paired local partition probes before docking, search, room reassignment or model scoring."""

import json
from copy import deepcopy
from math import isfinite
from statistics import fmean

from experiments.layout14.precedent import save
from experiments.layout17.cases import inputs
from tools.layout15.partition import cost
from tools.layout17.parts import units
from tools.layout17.topology import intent, program
from tools.layout18.knowledge import SNAPSHOT, apply_priors

from .survey import OUT

CASES = ("Base", "Medium", "Large", "Campus", "Regional")
CONDITIONS = ("reference", "size", "order", "both")


def partition(case, graph, pitch):
    tasks = {r["key"]: r for r in case["schedule"]}
    _, parts = units(case, graph, pitch=pitch)
    selected = {}
    for group in case["departments"]:
        rooms = [r for r in parts[group].rows if r.get("sector") == "bank"]
        for r in rooms:
            x, y, u, v = r["box"]
            if r["via"] != group + ":branch" or not isfinite(cost(tasks[r["key"]], v - y, u - x)):
                raise ValueError(f"Invalid bank slot {group} {r['id']}")
            selected[r["id"]] = {
                "box": r["box"],
                "use": r["use"],
                "group": group,
                "desired": tasks[r["key"]]["desired"],
                "front_m": round(v - y, 5),
                "depth_m": round(u - x, 5),
                "net_m2": round((v - y - 0.16) * (u - x - 0.16), 5),
            }
    if set(selected) != {f"brief:{t['key']}:1" for t in tasks.values() if t["sector"] == "bank"}:
        raise ValueError("Missing bank rooms")
    return selected


def compare(raw, pitch):
    case = program(raw)
    graph = intent(case)
    updated = apply_priors(case)
    tests = {"reference": case, "size": deepcopy(case), "order": deepcopy(case), "both": updated}
    for name, fields in [("size", ("desired", "aspect")), ("order", ("basis",))]:
        for old, new in zip(tests[name]["schedule"], updated["schedule"], strict=True):
            if old["key"] != new["key"]:
                raise ValueError("Incomparable IDs")
            old.update({field: new[field] for field in fields})
    layouts = {name: partition(t, graph, pitch) for name, t in tests.items()}
    differences = []
    for key, base in layouts["reference"].items():
        for name, rooms in layouts.items():
            current = rooms[key]
            hints = updated["precedents"][base["group"]]
            differences.append({
                "group": base["group"],
                "id": key,
                "use": base["use"],
                "condition": name,
                "box_changed": current["box"] != base["box"],
                "size_changed": any(current[k] != base[k] for k in ("front_m", "depth_m")),
                "d_front_m": round(abs(current["front_m"] - hints["front_m"]), 5),
                "d_depth_m": round(abs(current["depth_m"] - hints["depth_m"]), 5),
                "d_net_to_fixed_m2": round(abs(current["net_m2"] - base["desired"]), 5),
            })
    return {"request": raw, "departments": case["departments"], "banks": layouts, "comparisons": differences}


def summary(rows):
    selected = [r for r in rows if r["use"] == "ordinary"]
    return {
        "bank": len(rows),
        "ordinary": len(selected),
        "changed_boxes": sum(r["box_changed"] for r in rows),
        "changed_sizes": sum(r["size_changed"] for r in rows),
        "ordinary_changed_sizes": sum(r["size_changed"] for r in selected),
        "ordinary_mean_abs": {
            k: round(fmean(r[k] for r in selected), 5) for k in ("d_front_m", "d_depth_m", "d_net_to_fixed_m2")
        },
    }


def main():
    tasks = inputs()
    pitch = 8.4
    pairs = {k: compare(tasks[k], pitch) for k in CASES}
    all_rows = [r for p in pairs.values() for r in p["comparisons"]]
    effect = {name: summary([r for r in all_rows if r["condition"] == name]) for name in CONDITIONS}
    payload = {
        "pitch_m": pitch,
        "seed": None,
        "snapshot_sha256": SNAPSHOT,
        "scope": "Pre-docking bank geometry only. No physical-performance or independent accuracy claim.",
        "cases": pairs,
        "summary": effect,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    buf = json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
    save(OUT / "bank_effect.json", (buf + "\n").encode())
    print(effect)


if __name__ == "__main__":
    main()
