"""Read-only remeasurement of archived plans. Writes only a new Layout14 audit subdirectory."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from statistics import median

import shapely as sh
from shapely.geometry import shape

from core.workspace import ACCEPTANCE
from tools.layout12.review import audit as read_plan
from tools.layout14.check import inspect
from tools.layout_geometry.audit import fingerprint

from .audit_distance import comparison, mask

FIELDS = (
    "rooms",
    "net_m2",
    "patient_m",
    "patient_max_m",
    "full_m",
    "staff_m",
    "staff_wait",
    "delivery_m",
    "clean_soiled_overlap_m",
    "waste_public",
    "traffic_share",
    "lobby_usable",
    "open_stations",
    "same_wait",
    "direct_wait",
    "exposed",
    "structure",
)
WITNESS_ERRORS = (
    "wall_crossings",
    "length_errors",
    "wrong_portal",
    "missed_door",
    "door_count",
    "access_errors",
)


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def portal_point(point, segment):
    x, y = point
    (a, b), (c, d) = segment
    eps = 1e-5
    return min(a, c) - eps <= x <= max(a, c) + eps and min(b, d) - eps <= y <= max(b, d) + eps


def review_routes(plan, report):
    """Measure polyline lengths and test actual, correctly ordered interior door points."""
    solid = shape(plan["solid"])
    sh.prepare(solid)
    doors = {d["id"]: d for d in plan["doors"]}
    counts = Counter({k: 0 for k in (*WITNESS_ERRORS, "paths", "crossings")})
    faults = []
    for role, rows in report["routes"].items():
        if role in ("clean", "waste"):
            continue
        for t in rows:
            points = t["points"]
            line = sh.LineString(points)
            errors = Counter()
            counts["paths"] += 1
            if solid.intersects(line):
                errors["wall_crossings"] += 1
            if abs(line.length - t["length_m"]) > 1e-4:
                errors["length_errors"] += 1
            if len(t["doors"]) != len(t["rooms"]) - 1:
                errors["door_count"] += 1
            cursor = -1
            for (u, v), key in zip(pairwise(t["rooms"]), t["doors"], strict=False):
                d = doors.get(key)
                counts["crossings"] += 1
                if not d or d["kind"] == "window" or set(d["spaces"]) != {u, v}:
                    errors["wrong_portal"] += 1
                    continue
                if role in {"patient", "exam", "extended", "full"} and d["role"] not in {"patient", "all"}:
                    errors["access_errors"] += 1
                i = next(
                    (i for i in range(cursor + 1, len(points)) if portal_point(points[i], d["segment"])), None
                )
                if i is None:
                    errors["missed_door"] += 1
                else:
                    cursor = i
            if errors:
                counts.update(errors)
                faults.append({"role": role, "destination": t["target"], "errors": dict(errors)})
    return dict(counts) | {"route_errors": faults}


def witness(plan, report, check):
    """Count each interior boundary via perimeter cancellation and intersect merged usable floors once."""
    m = check["metrics"]
    result = review_routes(plan, report)
    rectangles = [sh.box(*r["box"]) for r in plan["rooms"]]
    shared = (sum(p.length for p in rectangles) - sh.union_all(rectangles).length) / 2
    interior = sh.union_all([sh.box(*r["clear"]) for r in plan["rooms"]])
    columns = sh.union_all([sh.box(*q["box"]) for q in plan.get("grid", {}).get("columns", [])])
    result.update(
        boundary_delta_m=round(abs(shared - m["shared_boundary_m"]), 7),
        loss_delta_m2=round(abs((interior & columns).area - m["column_loss_m2"]), 7),
    )
    return result


def compare_receipt(path, fresh, row):
    if not path.is_file():
        row["mismatch"].append("missing:" + path.name)
        return
    data = read(path)
    keys = {"ok", "issues"}
    if path.stem == "review01":
        keys.update(("routes", "entries"))
    row["mismatch"].extend(f"{path.stem}.{k}" for k in sorted(keys) if data.get(k) != fresh.get(k))
    recorded = data.get("metrics", {})
    row["mismatch"].extend(
        f"{path.stem}.metrics.{k}"
        for k, v in fresh["metrics"].items()
        if k not in recorded or recorded[k] != v
    )


def validate_selection(folder, plan, row, summary, checked):
    if summary:
        for k in ("ok", "issues"):
            if summary.get(k) != checked.get(k):
                row["mismatch"].append("result." + k)
        if summary.get("digest") != plan.get("digest"):
            row["mismatch"].append("result.digest")
    if "digest" in plan and plan["digest"] != fingerprint({k: v for k, v in plan.items() if k != "digest"}):
        row["mismatch"].append("plan.digest")
    if (folder / "trials.json").is_file():
        trials = read(folder / "trials.json")
        row["trial_count"] = len(trials)
        available = [v for v in trials if v.get("ok") and v.get("cost") is not None]
        if available:
            minimum = min(v["cost"] for v in available)
            if not any(v.get("digest") == plan.get("digest") and v["cost"] == minimum for v in available):
                row["mismatch"].append("trials.selected")
        elif checked["ok"]:
            row["mismatch"].append("trials.no_feasible_proposal")


def inspect_folder(folder, *, legacy=False):
    """Read a single archive. Layout12 has no column receipt."""
    files = (
        "request.json",
        "input.json",
        "r01.json",
        "review01.json",
        "check.json",
        "result.json",
        "trials.json",
    )
    row = {
        "name": folder.name,
        "batch": folder.parent.name,
        "legacy": legacy,
        "status": "missing_plan",
        "accepted": False,
        "mismatch": [],
        "issues": [],
        "metrics": {},
        "witness": {},
        "sha256": {n: sha256((folder / n).read_bytes()).hexdigest() for n in files if (folder / n).is_file()},
    }
    summary = read(folder / "result.json") if (folder / "result.json").is_file() else {}
    request = read(folder / "request.json") if (folder / "request.json").is_file() else {}
    row["request_id"] = request.get("id")
    if not (folder / "r01.json").is_file():
        row["issues"] = summary.get("issues", [])
        if summary.get("ok"):
            row["mismatch"].append("missing_selected_plan")
        return row
    if not (folder / "input.json").is_file():
        row.update(status="missing_input", mismatch=["missing:input.json"])
        return row
    case = read(folder / "input.json")
    plan = read(folder / "r01.json")
    report = read_plan(case, plan)
    checked = inspect(case, plan, report)
    row["request_id"] = row["request_id"] or case.get("id")
    row["params"] = plan.get("params", {})
    row["pitch"] = plan.get("grid", {}).get("pitch")
    row["centres"] = len(plan.get("centres", []))
    row["metrics"] = {k: report["metrics"].get(k) for k in FIELDS} | checked["metrics"]
    row["issues"] = sorted(set(report["issues"] + checked["issues"]))
    compare_receipt(folder / "review01.json", report, row)
    if not legacy:
        if "grid" not in plan:
            row["mismatch"].append("missing:grid")
        compare_receipt(folder / "check.json", checked, row)
        validate_selection(folder, plan, row, summary, checked)
    if checked["ok"]:
        result = witness(plan, report, checked)
        row["witness"] = result
        row["mismatch"].extend("witness." + k for k in WITNESS_ERRORS if result[k])
        if result["boundary_delta_m"] > 0.001:
            row["mismatch"].append("shared_boundary")
        if result["loss_delta_m2"] > 1e-5:
            row["mismatch"].append("usable_floor")
    row["accepted"] = checked["ok"] and not row["mismatch"]
    row["status"] = "accepted" if row["accepted"] else "mismatch" if row["mismatch"] else "rejected"
    return row


def summarize(rows):
    valid = [row for row in rows if row["accepted"]]
    data = defaultdict(list)
    for row in valid:
        for key, value in row["metrics"].items():
            if type(value) in (int, float):
                data[key].append(value)
    return {
        "attempted": len(rows),
        "accepted": len(valid),
        "with_receipt_mismatch": sum(bool(row["mismatch"]) for row in rows),
        "status": dict(Counter(row["status"] for row in rows)),
        "issues": dict(Counter(s.split(":")[0] for row in rows for s in row["issues"])),
        "totals": {
            k: sum(row["witness"].get(k, 0) for row in rows) for k in ("paths", "crossings", *WITNESS_ERRORS)
        },
        "form_hashes": len({r["metrics"]["form_hash"] for r in valid}),
        "network_hashes": len({r["metrics"]["network_hash"] for r in valid}),
        "medians": {k: round(median(v), 6) for k, v in data.items()},
        "available": {k: len(v) for k, v in data.items()},
    }


def subdir(root, name):
    target = (root / name).resolve()
    if Path(name).name != name or target.parent != root.resolve():
        raise ValueError("Use a batch name")
    return target


def run(output, batches, legacy):
    sources = []
    for prefix, names in (("layout14", batches), ("layout12", legacy)):
        for name in names:
            root = subdir(ACCEPTANCE / prefix / "runs", name)
            folders = sorted(f for f in root.iterdir() if f.is_dir())
            if not folders:
                raise ValueError(f"No archives under {prefix}/{name}")
            sources.extend((prefix, f) for f in folders)
    target = subdir(ACCEPTANCE / "layout14" / "audit", output)
    target.mkdir(parents=True, exist_ok=False)
    rows = defaultdict(list)
    forms = defaultdict(list)
    with (target / "records.jsonl").open("x", encoding="utf8") as stream:
        for prefix, folder in sources:
            row = inspect_folder(folder, legacy=prefix == "layout12")
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            cohort = f"{prefix}/{row['batch']}"
            rows[cohort].append(row)
            if row["accepted"]:
                forms[cohort].append(mask(read(folder / "r01.json")))
    result = {k: summarize(v) | {"silhouettes": comparison(forms[k])} for k, v in rows.items()}
    with (target / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False, allow_nan=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output")
    parser.add_argument("batches", nargs="*")
    parser.add_argument("--legacy", nargs="+", default=[])
    args = parser.parse_args()
    if not args.batches and not args.legacy:
        parser.error("At least one batch required")
    stats = run(args.output, args.batches, args.legacy)
    for k, t in stats.items():
        print(k, t["attempted"], t["accepted"], t["with_receipt_mismatch"], t["totals"])
    if any(t["with_receipt_mismatch"] for t in stats.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
