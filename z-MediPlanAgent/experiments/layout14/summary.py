"""Build one record per attempt and unweighted, paired comparisons across the same briefs."""

import csv
from statistics import median

from .batch import BASE, read, write

MEASURES = (
    "rooms",
    "steps",
    "offsets",
    "aligned_tips",
    "facing_tips",
    "gap_inner_unfixed_m2",
    "gap_outer_narrow_m2",
    "exterior_m",
    "dim_count",
    "longest_row",
    "patient_m",
    "full_m",
    "full_max_m",
    "staff_wait",
    "waste_public",
    "clean_soiled_overlap_m",
    "traffic_share",
    "columns",
    "column_loss_m2",
    "column_near_routes",
    "grid_long_spans",
    "grid_short_spans",
    "grid_breaks",
    "cycles",
    "compact",
    "shared_boundary_m",
    "grid_coverage",
    "net_m2",
)


def record(batch, entry):
    label = entry["label"]
    p = BASE / "runs" / batch / label
    name, form, mode, stitch, *flag = label.split("-")
    raw = read(p / "request.json")
    if raw != read(BASE.parent / "layout12/runs/open" / name / "request.json"):
        raise ValueError("Different briefs")
    item = {
        "label": label,
        "batch": batch,
        "case": name,
        "form": form,
        "mode": mode,
        "stitch": stitch,
        "central": bool(flag),
        "ok": entry["ok"],
        "trials": len(read(p / "trials.json")),
    }
    if not entry["ok"]:
        return item | {"error": entry["issues"][0]}
    plan = read(p / "r01.json")
    a = read(p / "review01.json")["metrics"] | read(p / "check.json")["metrics"]
    item.update({k: a[k] for k in MEASURES})
    item.update(
        pitch=plan["grid"]["pitch"],
        centres=len(plan["centres"]),
        lateral=bool(plan["grid"].get("lounge")),
        form_hash=a["form_hash"],
        network_hash=a["network_hash"],
    )
    s = read(BASE / "network" / batch / (label + ".json"))
    for key in ["actual", "central_only", "optimal"]:
        for m in ("full_m", "full_max_m"):
            item[key + "_" + m] = s[key][m]
    if mode != "free":
        paths = read(BASE / "paths" / (label + ".json"))
        if not paths["ok"] or paths["digest"] != plan["digest"]:
            raise ValueError("Failed pillar clearance")
        item.update(
            sweeps=paths["sweeps"],
            near_after=paths["check"]["column_near_routes"],
            rerouted_full_m=paths["metrics"]["full_m"],
        )
    if label.endswith("joint-seam"):
        z = read(BASE / "staff" / (label + ".json"))
        for role in ("staff", "waste"):
            item[role + "_protected"] = z[role]["after"]
    return item


def main():
    output = BASE / "analysis"
    output.mkdir(exist_ok=True)
    records = [record(b, e) for b in ["study", "variety"] for e in read(BASE / "runs" / b / "summary.json")]
    with (output / "attempts.csv").open("w", encoding="utf-8-sig", newline="") as f:
        table = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in records for k in r)))
        table.writeheader()
        table.writerows(records)
    overview = {}
    for mode in ("free", "fixed", "joint"):
        samples = [r for r in records if r["batch"] == "study" and r["mode"] == mode and not r["central"]]
        for side in ("solo", "seam"):
            group = [r for r in samples if r["stitch"] == side]
            assert len(group) == 6 and all(r["ok"] for r in group)
            overview[mode + "-" + side] = {
                k: {
                    "sum": round(sum(r[k] for r in group), 6),
                    "median": round(median(r[k] for r in group), 6),
                }
                for k in MEASURES
                if all(r[k] is not None for r in group)
            }
        left = {r["case"]: r for r in samples if r["stitch"] == "solo"}
        right = {r["case"]: r for r in samples if r["stitch"] == "seam"}
        overview[mode + "-paired"] = {
            k: round(median(right[n][k] - left[n][k] for n in left), 6)
            for k in MEASURES
            if all(r[k] is not None for r in samples)
        }
    write(output / "controls.json", overview)


if __name__ == "__main__":
    main()
