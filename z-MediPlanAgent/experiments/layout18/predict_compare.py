"""Paired, same-denominator evaluation of enabled and withheld model recommendations."""

import argparse
import json
from collections import defaultdict
from math import dist, fsum, isclose
from statistics import fmean

from experiments.layout18.predict_audit import _hash, validate_campaign
from tools.layout17.tiles import Pose
from tools.layout18.design import preferences
from tools.layout18.relations import (
    CACHE,
    assess,
    bias,
    digest,
    forces,
    predict,
    predict_local,
)
from tools.layout18.units import assemble
from tools.topology_gcn import MODELS

ARMS = {"frequency": "Frequency", "mlp": "MLP", "gcn": "GCN", "full": "Frequency"}
PAIRS = [("semantic", "frequency"), ("semantic", "mlp"), ("semantic", "gcn"), ("reflect", "full")]
METRICS = (
    "total",
    "urgent",
    "staff_wait",
    "staff_overlap",
    "waste_public",
    "clean_pairs",
    "supply",
    "blind",
    "straight",
    "share",
    "fissure",
    "service",
    "detour",
)


def read(path):
    return json.loads(path.read_bytes())


def audit_trials(folder, run, name):
    """Check every stored trial, including invalid geometry, before accounting for a selection."""
    pred = run["prediction"]
    floor = pred["global"]
    units = run["approved"]
    raw = forces(floor, units) if floor else []
    scale = max(1, sum(w for _, _, w in raw))
    links = [[a, b, round(4 * w / scale, 6)] for a, b, w in raw]
    if links != pred["links"] or not floor and pred["local"]:
        raise ValueError(f"Unexpected topology preferences {name}")
    ideas = 0
    for phase in run["phases"]:
        pods, _ = assemble(preferences(units, run["mode"]), run["organization"], phase["pitch"])
        for item in phase["candidates"]:
            points = {}
            for entry in item["poses"]:
                pose = Pose(**entry)
                points[pose.key] = pose.pt(pods[pose.key].length * 0.5, 0)
            span = sum(w * dist(points[a], points[b]) for a, b, w in links)
            if abs(span - item["relation_distance"]) > 0.000501:
                raise ValueError(f"Incorrect ranking contribution {name}")
            ideas += 1
    traces = {"checked_growth_proposals": ideas, "passed": 0, "rejected": 0, "not_issued": 0}
    for step in run["trials"]:
        if "digest" not in step:
            if step["ok"]:
                raise ValueError("Feasible plan lacking digest")
            traces["not_issued"] += 1
            continue
        key = f"{name}-{step['index']}"
        candidate = read(folder / "candidates" / f"{key}.json")
        plan = candidate["plan"]
        if step["digest"] != plan["digest"] or candidate["ok"] != step["ok"]:
            raise ValueError(f"Trial mismatch {key}")
        checked = candidate.get("model_check")
        if candidate["ok"] and floor:
            if (
                checked["input"] != floor["input_sha256"]
                or checked["version"] != floor["version"]
                or checked["global"] != assess(floor, plan)
                or checked["contact_support"] != bias(floor, plan["rooms"])
                or checked["local"] != {g: assess(r, plan) for g, r in pred["local"].items()}
            ):
                raise ValueError(f"Model mismatch in candidate {key}")
        elif checked:
            raise ValueError(f"Unexpected model evidence in {key}")
        traces["passed" if candidate["ok"] else "rejected"] += 1
    return traces


def index_campaign(folder):
    study = read(folder / "study.json")
    records = {}
    tasks = {}
    groups = defaultdict(list)
    for name, request, mode, params in study["jobs"]:
        path = folder / "runs" / f"{name}.json"
        if not path.exists():
            raise ValueError(f"Not finished: {name}")
        run = read(path)
        if run["mode"] != mode or request != run["request"] or params != run["config"]:
            raise ValueError(f"Changed experimental conditions for {name}")
        key = name.removeprefix(mode + "-")
        condition = (request, params, run["approved"])
        if tasks.setdefault(key, condition) != condition:
            raise ValueError(f"Unpaired task, schedule or seed: {name}")
        groups[mode].append(key)
        used = run["prediction"]["global"]
        if (used and used["model"]) != ARMS.get(mode):
            raise ValueError(f"Unconfirmed prediction arm: {name}")
        rec = records[name] = {
            "issued": bool(run["keys"]),
            "attempts": len(run["trials"]),
            "model": ARMS.get(mode),
            "commission": digest(condition),
            "trial_audit": audit_trials(folder, run, name),
        }
        if not run["keys"]:
            rec["failure"] = run["termination"]
            continue
        if run["keys"] != [name]:
            raise ValueError(f"Expected exactly one issued plan: {name}")
        issued = read(folder / "issued" / f"{name}.json")
        if request != issued["request"] or not issued["ok"] or issued["issues"]:
            raise ValueError(f"Invalid result: {name}")
        plan = issued["plan"]
        entities = {r["id"] for r in plan["rooms"]}
        walls = {w["id"]: set(w["spaces"]) for w in plan["walls"]}
        gates = defaultdict(list)
        for d in plan["doors"]:
            if d["kind"] == "window" or d["clear_width"] <= 0 or not set(d["spaces"]) <= entities:
                continue
            if set(d["spaces"]) != walls[d["wall_id"]]:
                raise ValueError(f"Door and wall disagree in {name}/{d['id']}")
            gates[frozenset(d["spaces"])].append(d["id"])
        expansions = {}
        for group in run["approved"]["departments"]:
            if group + ":front" in entities:
                expansions[group + ":branch"] = group + ":front"
        rec.update(
            index=issued["index"],
            objectives=issued["objectives"],
            plan=plan["digest"],
            rooms=digest(sorted((r["id"], r["box"]) for r in plan["rooms"])),
            geometry=digest(sorted(d["segment"] for d in plan["doors"])),
            expansions=expansions,
            gates=gates,
        )
    required = {"rules", "stats", "semantic", "reflect", *ARMS}
    if set(groups) != required or any(sorted(values) != sorted(tasks) for values in groups.values()):
        raise ValueError("Incomplete factorial analysis")
    return records, tasks


def outcome(rec, queries):
    """Exact ID is primary. front/branch regrouping is a sensitivity analysis, never a new opening."""
    strict, additional, mass = [], [], []
    new_ids = []
    members = {}
    total = 0
    for q in queries:
        total += q["budget"]
        for edge in q["pairs"]:
            a, b = edge["a"], edge["b"]
            w = edge["weight"]
            mass.append(w)
            exact = rec["gates"].get(frozenset((a, b)))
            if exact:
                strict.append(w)
                members[(a, b)] = {"doors": exact, "weight": w}
                continue
            remapped = [(rec["expansions"].get(x, x), y) for x, y in ((a, b), (b, a))]
            for i, j in remapped:
                alt = rec["gates"].get(frozenset((i, j)))
                if alt:
                    additional.append(w)
                    new_ids.append({"candidate": [a, b], "actual": [i, j], "doors": alt, "weight": w})
                    break
    return {
        "budget": total,
        "retained": fsum(mass),
        "strict": fsum(strict),
        "with_front": fsum(strict + additional),
        "front_only": new_ids,
        "members": members,
    }


def rows_for_plan(rec, all_models):
    return {
        m: {k: outcome(rec, queries) for k, queries in groups.items()} for m, groups in all_models.items()
    }


def report_changes(left, right, model):
    change = {}
    for scope in ("floor", "clinics"):
        x, y = [row["models"][model][scope] for row in (left, right)]
        if (x["retained"], x["budget"]) != (y["retained"], y["budget"]):
            raise ValueError("Different model denominators")
        a, b = x["members"], y["members"]
        change[scope] = {
            "new": [[i, j, b[i, j]] for i, j in sorted(set(b) - set(a))],
            "lost": [[i, j, a[i, j]] for i, j in sorted(set(a) - set(b))],
        }
    delta = {k: round(right["objectives"][k] - left["objectives"][k], 5) for k in METRICS}
    return {
        "changed_boxes": left["rooms"] != right["rooms"],
        "changed_openings": left["geometry"] != right["geometry"],
        "delta": delta,
        "changes": change,
    }


def aggregate(records, cases, before, after):
    model = ARMS[after]
    left = [records[f"{before}-{k}"] for k in cases]
    right = [records[f"{after}-{k}"] for k in cases]
    paired = [(k, a, b) for k, a, b in zip(cases, left, right, strict=True) if a["issued"] and b["issued"]]
    skipped = [k for k in cases if k not in {p[0] for p in paired}]
    paired_records = {k: report_changes(a, b, model) for k, a, b in paired}
    info = {
        "model": model,
        "comparison": [before, after],
        "paired": len(paired),
        "skipped": skipped,
        "by_case": paired_records,
    }
    if not paired:
        return info
    for scope in ("floor", "clinics"):
        old = [a["models"][model][scope] for _, a, _ in paired]
        new = [b["models"][model][scope] for _, _, b in paired]
        total = fsum(t["retained"] for t in old)
        data = info[scope] = {"budget": sum(t["budget"] for t in old), "retained": total}
        for key in ("strict", "with_front"):
            mass = [fsum(t[key] for t in group) for group in (old, new)]
            report = {
                "realized": mass,
                "pooled_pct": [round(100 * x / total, 4) for x in mass] if total else None,
            }
            deltas = [n[key] - o[key] for n, o in zip(new, old, strict=True)]
            report["up"] = sum(d > 1e-6 for d in deltas)
            report["down"] = sum(d < -1e-6 for d in deltas)
            report["same"] = len(deltas) - report["up"] - report["down"]
            report["case_equal_pct"] = (
                [
                    round(fmean(100 * t[key] / t["retained"] for t in group if t["retained"]), 4)
                    for group in (old, new)
                ]
                if total
                else None
            )
            data[key] = report
    for metric in METRICS:
        diffs = [q["delta"][metric] for q in paired_records.values()]
        info.setdefault("outcomes", {})[metric] = {
            "mean_delta": round(fmean(diffs), 6),
            "decreased": sum(d < 0 for d in diffs),
            "increased": sum(d > 0 for d in diffs),
        }
    return info


def compare(folder):
    records, tasks = index_campaign(folder)
    verified = validate_campaign(folder.name)
    for case, (_, _, c) in tasks.items():
        all_models = {
            m: {"floor": [predict(c, m)], "clinics": [predict_local(c, g, m) for g in c["departments"]]}
            for m in MODELS
        }
        for mode in ("rules", "stats", "semantic", "reflect", *ARMS):
            name = f"{mode}-{case}"
            row = records[name]
            if not row["issued"]:
                continue
            row["models"] = rows_for_plan(row, all_models)
            checked = verified["issued"][name]["checks"]
            for m in MODELS:
                for scope in ("floor", "clinics"):
                    rr = checked[m][scope]
                    values = [rr] if scope == "floor" else rr.values()
                    total = fsum(q["weighted"]["direct"] for q in values)
                    if not isclose(row["models"][m][scope]["strict"], total, abs_tol=1e-5):
                        raise ValueError(f"Direct access mismatch {name}/{m}/{scope}")
            row.pop("gates")
    summary = [aggregate(records, list(tasks), a, b) for a, b in PAIRS]
    for row in records.values():
        for arm in row.get("models", {}).values():
            for record in arm.values():
                record.pop("members")
    return {
        "study_sha256": _hash(folder / "study.json"),
        "records": records,
        "summary": summary,
        "independent_checks": verified,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", default="ablation", nargs="?")
    args = parser.parse_args()
    root = CACHE.parents[1] / args.campaign
    data = compare(root)
    path = CACHE.parent / f"paired-{root.name}.json"
    if path.exists():
        if read(path) != json.loads(json.dumps(data)):
            raise ValueError("Paired comparison changed")
    else:
        with path.open("x", encoding="utf8") as fp:
            json.dump(data, fp, ensure_ascii=False, allow_nan=False)
    for summary in data["summary"]:
        print(summary["comparison"], summary["paired"], summary["skipped"])
        for k in ("floor", "clinics"):
            if k in summary:
                print(k, summary[k]["strict"], summary[k]["with_front"])
    print(path.name, _hash(path))


if __name__ == "__main__":
    main()
