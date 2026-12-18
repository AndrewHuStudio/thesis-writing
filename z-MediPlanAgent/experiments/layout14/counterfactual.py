"""Replay accepted plans under unchanged circulation with only satellite service choices disabled."""

import argparse
import json
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from statistics import median

from core.workspace import ACCEPTANCE, ROOT
from tools.layout12.review_routes import build_networks, extended_routes, patients
from tools.layout14.service import SERVICES, column_review, counters, optimize
from tools.layout_geometry.audit import fingerprint

BASE = ACCEPTANCE / "layout14"
ROUTES = ("extended", "full")
SCENARIOS = ("actual", "central_only")


def restrict(kinds, services):
    changed = defaultdict(list, kinds)
    for kind in SERVICES:
        changed[kind] = [k for k in kinds[kind] if services[k]["central"]]
        if kinds[kind] and not changed[kind]:
            raise ValueError(f"No primary {kind} available")
    return changed


def signature(graphs):
    return fingerprint(
        [
            (key, list(g.graph.edges(data="weight")), list(g.positions.items()), list(g.bends.items()))
            for key, g in sorted(graphs.items())
        ]
    )


def indexes(routes):
    index = {r["target"]: r for r in routes}
    if len(index) != len(routes):
        raise ValueError("Multiple trips for one clinic")
    return index


def measures(trips):
    values = {}
    for key in ROUTES:
        lengths = [r["length_m"] for r in trips[key]]
        values[key + "_m"] = round(median(lengths), 4) if lengths else None
        values[key + "_max_m"] = max(lengths, default=None)
        values[key + "_count"] = len(lengths)
    return values


def compare(values):
    actual, central = (values[name] for name in SCENARIOS)
    return {
        k: round(central[k] - v, 4) if v is not None and central[k] is not None else None
        for k, v in actual.items()
        if k.endswith("_m")
    }


def usage(trips, services):
    for name in SCENARIOS:
        for key, item in services.items():
            item[name] = {}
            for kind in ROUTES:
                visits = [r["stops"].count(key) for r in trips[name][kind]]
                item[name][kind + "_clinics"] = sum(v > 0 for v in visits)
                item[name][kind + "_visits"] = sum(visits)
            if name == "central_only" and not item["central"] and any(item[name].values()):
                raise ValueError("Satellite service still active")
    for name in SCENARIOS:
        for service in SERVICES:
            rows = [v[name] for v in services.values() if v["kind"] == service]
            if not rows:
                continue
            for kind in ROUTES:
                n = len(trips[name][kind])
                expected = n * (2 if kind == "full" and service == "registration" else 1)
                if sum(row[kind + "_visits"] for row in rows) != expected:
                    raise ValueError("Service visit accounting mismatch")


def pair(actual, central, rooms, services):
    evidence = []
    index = {name: {k: indexes(t[k]) for k in ROUTES} for name, t in zip(SCENARIOS, [actual, central])}
    patients_by_id = indexes(actual["patient"])
    required = {key for key, room in rooms.items() if room["kind"] == "consultation"}
    if patients_by_id.keys() != required:
        raise ValueError("Missing clinic in baseline")
    for kind in ROUTES:
        target_set = (
            required if kind == "full" or set(SERVICES) <= {s["kind"] for s in services.values()} else set()
        )
        if any(index[name][kind].keys() != target_set for name in SCENARIOS):
            raise ValueError("Different clinic sets")
    for goal, base in patients_by_id.items():
        start, wait, clinic, end = base["stops"]
        if clinic != goal or start != end:
            raise ValueError("Invalid reference journey")
        item = {
            "clinic": goal,
            "group": rooms[goal]["group"],
            "origin": start,
            "waiting": wait,
            "patient_m": base["length_m"],
        }
        for name in SCENARIOS:
            item[name] = {}
            for kind in ROUTES:
                route = index[name][kind].get(goal)
                if not route:
                    continue
                stops = route["stops"]
                if stops[0] != start or stops[-1] != start or wait not in stops or clinic not in stops:
                    raise ValueError("Entry, mandatory wait or clinic changed")
                item[name][kind + "_m"] = route["length_m"]
                item[name][kind + "_stops"] = stops
        item["saved"] = compare(item)
        other = [[s for s in item[n]["full_stops"] if s not in services] for n in SCENARIOS]
        item["non_counter_stop_changed"] = other[0] != other[1]
        evidence.append(item)
    return evidence


def optimized_comparison(paired, summary, reference):
    differences = [round(row[reference]["full_m"] - row["optimal"]["full_m"], 4) for row in paired]
    return {
        **{k: round(summary[reference][k] - summary["optimal"][k], 4) for k in ("full_m", "full_max_m")},
        "shorter": sum(d > 0 for d in differences),
        "unchanged": differences.count(0),
        "longer": sum(d < 0 for d in differences),
        "median_paired_saved_m": round(median(differences), 4),
    }


def replay(case, plan, report):
    if not report["ok"] or report["issues"] or plan.get("issues"):
        raise ValueError("Only accepted plans are eligible")
    if case["project"] != plan["project"] or plan["metrics"] != report["metrics"]:
        raise ValueError("Mismatched plan and audit")
    sources = fingerprint([case, plan, report])
    if plan["digest"] != fingerprint({k: v for k, v in plan.items() if k != "digest"}):
        raise ValueError("Plan fingerprint mismatch")
    rooms = {r["id"]: r for r in plan["rooms"]}
    kinds = defaultdict(list)
    for key, room in rooms.items():
        kinds[room["kind"]].append(key)
    services = counters(rooms, plan["doors"])
    origins = deepcopy(report["entries"])
    graphs = build_networks(case["project"], rooms, plan["doors"], plan["furniture"], origins)["patient"]
    network = signature(graphs)
    actual, central, issues = defaultdict(list), defaultdict(list), []
    patients(case["project"], rooms, kinds, graphs, origins, actual, issues)
    if issues:
        raise ValueError(f"Reference replay failed: {issues[:3]}")
    for kind in ("patient", *ROUTES, "exam"):
        if actual[kind] != report["routes"][kind]:
            raise ValueError("Reference route disagrees with archive: " + kind)
    if any(report["metrics"][k] != v for k, v in measures(actual).items()):
        raise ValueError("Reference metrics disagree")
    limited = restrict(kinds, services)
    for journey in actual["patient"]:
        source, wait, goal, _ = journey["stops"]
        extended_routes(rooms, limited, graphs[source], goal, wait, central, issues)
    if issues:
        raise ValueError(f"Central-only replay failed: {issues[:3]}")
    optimized = optimize(plan, report, graphs=graphs)
    if network != signature(graphs) or sources != fingerprint([case, plan, report]):
        raise ValueError("Trial changed geometry, entries, graph or source data")
    summary = {"actual": measures(actual), "central_only": measures(central)}
    paired = pair(actual, central, rooms, services)
    usage({"actual": actual, "central_only": central}, services)
    summary["optimal"] = {k: optimized[k] for k in ("full_m", "full_max_m", "full_count")}
    best = indexes(optimized["routes"])
    for row in paired:
        route = best[row["clinic"]]
        row["optimal"] = {"full_m": route["length_m"], "full_stops": route["stops"]}
        for reference in SCENARIOS:
            row["optimal"]["saved_vs_" + reference + "_m"] = round(
                row[reference]["full_m"] - route["length_m"], 4
            )
        if [k for k in route["stops"] if k not in services] != [
            k for k in row["actual"]["full_stops"] if k not in services
        ]:
            raise ValueError("Optimizer changed a fixed stop")
    for key, info in services.items():
        visits = [r["stops"].count(key) for r in best.values()]
        info["optimal"] = {"full_visits": sum(visits), "full_clinics": sum(v > 0 for v in visits)}
    effects = {}
    for kind in ROUTES:
        changes = [r["saved"][kind + "_m"] for r in paired if kind + "_m" in r["saved"]]
        effects[kind] = {
            "shorter": sum(v > 0 for v in changes),
            "longer": sum(v < 0 for v in changes),
            "unchanged": changes.count(0),
            "median_paired_saved_m": round(median(changes), 4) if changes else None,
        }
    return {
        "case": case["id"],
        "digest": plan["digest"],
        "network_sha256": network,
        "reference_exact_match": True,
        "geometry_and_network_unchanged": True,
        "saved_definition": "central_only minus actual, in metres, positive favours distributed counters",
        "counter_visits": "One trip per clinic. Full includes second billing stop at registration.",
        **summary,
        "saved": compare(summary),
        "effects": effects,
        "optimal_definition": "Full journeys only. Savings are reference minus optimized, metres.",
        "optimal_vs_actual": optimized_comparison(paired, summary, "actual"),
        "optimal_vs_central": optimized_comparison(paired, summary, "central_only"),
        "optimal_routes": optimized["routes"],
        "optimal_trials": optimized["trials"],
        "column_review": {
            "actual": column_review(plan, report, actual["full"]),
            "central_only": column_review(plan, report, central["full"]),
            "optimal": optimized["column_review"],
        },
        "services": services,
        "non_counter_stop_changes": sum(p["non_counter_stop_changed"] for p in paired),
        "paired": paired,
    }


def load(path):
    return json.loads(path.read_bytes())


def save(path, result):
    payload = (json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n").encode("utf8")
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(f"Cannot overwrite different evidence: {path}")
    else:
        with path.open("xb") as stream:
            stream.write(payload)


def run(batch, suffix=""):
    root = BASE / "runs" / batch
    out = BASE / "network" / (batch + suffix)
    if Path(batch + suffix).name != batch + suffix:
        raise ValueError("Invalid output name")
    if Path(batch).name != batch or not batch or batch in {".", ".."}:
        raise ValueError("Invalid batch")
    out.mkdir(parents=True, exist_ok=True)
    index = []
    for entry in load(root / "summary.json"):
        label = entry["label"]
        folder = root / label
        result = load(folder / "result.json")
        if result != entry:
            raise ValueError("Mismatched batch manifest for " + label)
        if not result["ok"]:
            index.append({"label": label, "eligible": False, "issues": result["issues"]})
            continue
        paths = [folder / f"{name}.json" for name in ("input", "r01", "review01")]
        case, plan, report = map(load, paths)
        if plan["digest"] != result["digest"] or not load(folder / "check.json")["ok"]:
            raise ValueError("Unverified result " + label)
        data = replay(case, plan, report)
        data["sources"] = {f.name: sha256(f.read_bytes()).hexdigest() for f in paths}
        data["label"] = label
        save(out / (label + ".json"), data)
        summary = {
            k: data[k]
            for k in (
                "label",
                "actual",
                "central_only",
                "saved",
                "effects",
                "non_counter_stop_changes",
                "optimal",
                "optimal_vs_actual",
                "optimal_vs_central",
                "column_review",
            )
        }
        summary.update(eligible=True, satellites=sum(not v["central"] for v in data["services"].values()))
        index.append(summary)
        print(label, data["saved"], flush=True)
    code = [
        ROOT / f
        for f in (
            "tools/layout10/routes.py",
            "tools/layout12/review_routes.py",
            "experiments/layout14/counterfactual.py",
            "tools/layout14/service.py",
            "tools/layout14/check.py",
        )
    ]
    save(
        out / "summary.json",
        {
            "batch": batch,
            "results": index,
            "program": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in code},
        },
    )
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", nargs="+")
    parser.add_argument(
        "--suffix", default="", help="Separate an updated replay from a prior evidence batch."
    )
    args = parser.parse_args()
    for name in args.batch:
        run(name, args.suffix)
