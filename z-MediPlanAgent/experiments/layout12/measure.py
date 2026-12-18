"""Read-only aggregation of Layout12 bench receipts. No generation or model inference."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from statistics import median

from core.workspace import ACCEPTANCE
from tools.layout10.partition import instances
from tools.layout_geometry.audit import fingerprint

from .measure_report import render

ROOT = ACCEPTANCE / "layout12"
FIELDS = ["batch", "mode", "id", "trial", "first_trial", "trial_ok", "selected", "rank", "champion", "case_ok", "case_error", "issues", "form", "variant", "fitted_variant", "fit_failures", "params", "digest", "seed", "tries", "limit", "elapsed", "feedback", "request_hash", "schedule_hash", "requested_instances", "requested_rooms", "requested_net_m2", "use_priors", "schedule_preserved", "verified_max_error_m2", "scale", "old_batch", "old_id", "old_ok", "old_issues", "old_input_sha256", "old_plan_sha256", "old_verified_max_error_m2"]
DIFFERENCES = ["structure", "cycles", "junctions", "entries", "lobby_links", "direct_wait", "same_wait", "corners", "holes", "longest_run", "back_corridors"]
BINS = ("<30", "30–60", "61–100", "101–150", "151–200", ">200", "未知")


def read(path):
    return json.loads(path.read_bytes())


def check(ok, message):
    if not ok:
        raise ValueError(str(message))


def verify_schedule(schedule, rooms):
    """Crosscheck identities and recompute every net rectangle, including scheduled halls."""
    expected = instances(schedule)
    actual = [r for r in rooms if r["kind"] not in {"corridor", "lobby", "vestibule"}]
    lookup = {r["id"]:r for r in actual}
    check(len(lookup) == len(actual) == len(expected), "inventory count mismatch")
    errors = []
    for e in expected:
        row = lookup.get(e["id"])
        check(row and all(row[k] == e[k] for k in ("group", "name", "kind", "target")),
              f"inventory mismatch {e['id']}")
        x, y, u, v = row["clear"]
        area = (u-x)*(v-y)
        errors.append(abs(area-e["target"]))
        check(u > x and v > y and max(errors[-1], abs(row["net"]-area)) <= 0.010001,
              f"area mismatch {e['id']}")
    return round(max(errors, default=0), 7)


def statistics(rows):
    values = defaultdict(list)
    for row in rows:
        for key, value in (row or {}).items():
            if isinstance(value, (float, int)):
                values[key].append(value)
    return {k:{"n": len(v), "median": median(v), "total": round(sum(v), 6), "low": min(v), "high": max(v)}
            for k, v in sorted(values.items())}


def paired(left, right):
    """Changing coverage must not change the old-side denominator silently."""
    keys = sorted(set(left) | set(right))
    missing, values, differences = [], defaultdict(list), {}
    for key in keys:
        a, b = left.get(key), right.get(key)
        if a is None or b is None:
            missing.append(key)
            continue
        delta = {}
        for k in sorted(set(a) & set(b) - {"design_cost", "prior_gap"}):
            if isinstance(a[k], (float, int)) and isinstance(b[k], (float, int)):
                delta[k] = round(b[k] - a[k], 7)
                values[k].append((a[k], b[k], delta[k]))
        differences[key] = delta
    metrics = {}
    for k, rows in values.items():
        x, y, d = zip(*rows)
        metrics[k] = {"n": len(d), "left": median(x), "right": median(y), "delta": median(d),
                          "down": sum(t < 0 for t in d), "equal": d.count(0), "up": sum(t > 0 for t in d)}
    return {"total": len(keys), "unmatched": missing, "matched": len(differences),
                "metrics": metrics, "delta_by_id": differences}


def diversity(ranked):
    pairs = list(combinations(ranked, 2))
    d = {"pairs": len(pairs)}
    for k in DIFFERENCES:
        ok = [(a[k], b[k]) for a,b in pairs if a.get(k) is not None and b.get(k) is not None]
        d[k] = sum(x != y for x,y in ok)
        d[k+"_n"] = len(ok)
    return d


def old_receipt(archive, mode, key, request):
    if mode == "model":
        mode, key = "historic", "Y09"
        request = {k:v for k,v in request.items() if k != "prediction"}
    if mode not in {"historic", "heldout"}:
        return None
    record = archive[mode, key]
    path = ACCEPTANCE/"layout11"/mode/key
    for filename, name in (("input", "input_sha256"), ("r01", "plan_sha256")):
        check(sha256((path/f"{filename}.json").read_bytes()).hexdigest() == record[name], path)
    check(request == read(path/"input.json"), f"original request differs {path}")
    error = verify_schedule(request["schedule"], read(path/"r01.json")["rooms"])
    return {"old_batch": mode, "old_id": key, "old_ok": record["ok"], "old_issues": record["issues"],
                "old_input_sha256": record["input_sha256"], "old_plan_sha256": record["plan_sha256"],
                "old_verified_max_error_m2": error, "metrics": record["metrics"]}


def inventory(request, case):
    schedule = case.get("schedule") or request.get("schedule")
    if not schedule:
        return {"scale": BINS[-1]}
    expected = instances(schedule)
    if "schedule" in request and case:
        check(schedule == request["schedule"] and case.get("required") == request.get("required"),
              "fixed schedule or required constraints changed")
    count = sum(e["kind"] != "hall" for e in expected)
    net = round(sum(e["target"] for e in expected), 6)
    brief = case.get("brief", {})
    check(count == brief.get("rooms", count) and abs(net-brief.get("net", net)) < .001,
          "brief totals differ")
    scale = BINS[sum(count > n for n in (29,60,100,150,200))]
    return {"schedule_hash": fingerprint(schedule), "requested_instances": len(expected),
                "requested_rooms": count, "requested_net_m2": net, "use_priors": brief.get("use_priors"),
                "schedule_preserved": True if "schedule" in request and case else None, "scale": scale}


def process(folder, mode, key, request, archive):
    path = folder/key
    result = read(path/"result.json") if (path/"result.json").exists() else {
        "id": key, "mode": mode, "ok": False, "error": "missing result.json"}
    check(result["id"] == key and result["mode"] == mode, path)
    if (path/"request.json").exists():
        check(read(path/"request.json") == request, path)
    elif result["ok"]:
        raise ValueError(f"Missing request {path}")
    case = read(path/"input.json") if (path/"input.json").exists() else {}
    info = inventory(request, case)
    old = old_receipt(archive, mode, key, request)
    old_fields = {}
    if old:
        old_fields.update({k:v for k,v in old.items() if k != "metrics"})
        old_fields.update({"old_"+k:v for k,v in old["metrics"].items()})
        check(abs(old["metrics"]["net_m2"]-info["requested_net_m2"]) < .001, path)
    config = {k:result.get(k) for k in ("seed", "tries", "limit", "elapsed")}
    meta = dict(batch=folder.name, mode=mode, id=key, case_ok=result["ok"],
                case_error=result.get("error"), request_hash=fingerprint(request), **config, **info)
    base = meta | old_fields
    log = read(path/"journal.json") if (path/"journal.json").exists() else []
    trials = sorted(path.glob("trial*.json"), key=lambda p:int(p.stem[5:]))
    check(len(trials) == len(log) == result.get("count", len(log)), f"trial count mismatch {path}")
    check(sum(x["ok"] for x in log) == result.get("passed", sum(x["ok"] for x in log)), path)
    selected = result.get("selected", [])
    check(bool(selected) == result["ok"], path)
    rows, ranked, issues = [], {}, Counter()
    for n, (p, attempt) in enumerate(zip(trials, log, strict=True), 1):
        check(p.name == f"trial{n:02}.json", p)
        trial = read(p)
        plan, review = trial["plan"], trial["report"]
        digest = plan["digest"] if plan else None
        check(digest == attempt["digest"] and all(attempt[k] == review[k] for k in ("ok","issues")), p)
        rank = next((i for i,d in enumerate(selected,1) if i not in ranked and d == digest), None)
        metrics = review.get("metrics", {})
        verified = None
        if rank:
            winner = read(path/f"r{rank:02}.json")
            audit = read(path/f"review{rank:02}.json")
            check(review["ok"] and plan == winner and audit == review and winner["metrics"] == audit["metrics"], p)
            check(fingerprint({k:v for k,v in winner.items() if k != "digest"}) == digest, p)
            verified = verify_schedule(case["schedule"], winner["rooms"])
            metrics = audit["metrics"]
            check(abs(metrics["net_m2"]-info["requested_net_m2"]) < .001, p)
            ranked[rank] = {"trial": n, "digest": digest, "form": attempt["params"]["form"],
                                "metrics": metrics, "verified_max_error_m2": verified}
        issues.update({v.partition(":")[0] for v in review["issues"]})
        params = attempt["params"]
        row = {"trial": n, "first_trial": n == 1, "trial_ok": review["ok"], "selected": bool(rank),
                   "rank": rank, "champion": rank == 1, "digest": digest, "issues": review["issues"],
                   "params": params, "verified_max_error_m2": verified, "feedback": review.get("feedback")}
        row.update({k:params.get(k) for k in ("form", "variant", "fitted_variant", "fit_failures")})
        rows.append(base | row | metrics)
    check(len(ranked) == len(selected), f"selected receipt missing {path}")
    if not rows:
        check(not result["ok"], path)
        rows.append(base | {"trial": 0, "first_trial": False, "trial_ok": False, "selected": False,
                               "champion": False, "issues": [result.get("error", "no trial")]})
    ranks = [ranked[k] for k in sorted(ranked)]
    summary = dict(**meta, old=old, forms=result.get("forms"), trial_count=len(log),
                   passed=sum(a["ok"] for a in log), first_ok=rows[0]["trial_ok"],
                   first_issues=rows[0]["issues"], problems=dict(sorted(issues.items())), ranked=ranks,
                   diversity=diversity([r["metrics"] for r in ranks]))
    return rows, summary


def best(case):
    return case["ranked"][0]["metrics"] if case["ranked"] else None


def summarize(records):
    data = list(records.values())
    issues, changes = Counter(), Counter()
    for r in data:
        issues.update(r["problems"])
        changes.update(r["diversity"])
    return {"total": len(data), "first_ok": sum(r["first_ok"] for r in data),
                "successes": sum(r["case_ok"] for r in data),
                "failures": [k for k,r in records.items() if not r["case_ok"]],
                "trials": sum(r["trial_count"] for r in data), "passed": sum(r["passed"] for r in data),
                "multiple": sum(len(r["ranked"]) >= 2 for r in data), "problems": dict(issues.most_common()),
                "diversity": dict(changes), "metrics": statistics([best(r) for r in data])}


def compare(batches):
    comparisons = {}
    modes = defaultdict(list)
    for name, batch in batches.items():
        modes[batch["mode"]].append(name)
        if batch["mode"] in {"historic", "heldout"}:
            cases = batch["cases"]
            left = {k:r["old"]["metrics"] if r["old"]["old_ok"] else None for k,r in cases.items()}
            comparisons[f"Layout11 → {name}"] = paired(left, {k:best(r) for k,r in cases.items()})

    def choose(mode):
        names = modes[mode]
        if mode in names:
            return batches[mode]["cases"], mode
        if len(names) == 1:
            return batches[names[0]]["cases"], names[0]
        return {}, None

    enabled, on = choose("open")
    disabled, off = choose("off")
    if on and off:
        a = {k:r for k,r in disabled.items() if k != "Resize"}
        b = {k:r for k,r in enabled.items() if k != "Resize"}
        for k in a.keys() & b.keys():
            check(a[k]["request_hash"] == b[k]["request_hash"], f"request mismatch {k}")
        result = paired({k:best(r) for k,r in a.items()}, {k:best(r) for k,r in b.items()})
        result["changed_schedule"] = sorted(k for k in a.keys() & b.keys()
                                            if a[k].get("schedule_hash") != b[k].get("schedule_hash"))
        result["changed_structure"] = sorted(k for k in result["delta_by_id"]
                                             if best(a[k])["structure"] != best(b[k])["structure"])
        comparisons[f"{off} → {on}"] = result
    historic, label = choose("historic")
    for name in modes["model"]:
        for key, case in batches[name]["cases"].items():
            if "Y09" in historic:
                comparisons[f"{label}/Y09 → {name}/{key}"] = paired(
                    {"Y09":best(historic["Y09"])}, {"Y09":best(case)})
    return comparisons


def run(names, output=ROOT/"measure"):
    archive_path = ROOT/"review/archive47.json"
    archive = {(r["batch"],r["name"]):r for r in read(archive_path)}
    batches, rows = {}, []
    for name in names:
        folder = ROOT/"runs"/name
        check(folder.parent == ROOT/"runs" and name not in batches, f"Bad batch {name}")
        requests = read(folder/"requests.json")
        results = [read(p) for p in folder.glob("*/result.json")]
        modes = {r["mode"] for r in results}
        check(len(modes) <= 1, name)
        mode = next(iter(modes), name)
        cases = {}
        for key, req in requests.items():
            trial_rows, cases[key] = process(folder, mode, key, req, archive)
            rows.extend(trial_rows)
        freeze = read(folder/"freeze.json")
        engine = {k:v for k,v in freeze["source"].items() if k.startswith("tools/layout12/")}
        batches[name] = dict(mode=mode, freeze=freeze["at"], engine=fingerprint(engine),
                             **summarize(cases), cases=cases, by_scale={
                                 scale:summarize({k:r for k,r in cases.items() if r["scale"] == scale})
                                 for scale in BINS if any(r["scale"] == scale for r in cases.values())})
    summary = {"batches": batches, "comparisons": compare(batches), "rows": len(rows),
                   "archive_sha256": sha256(archive_path.read_bytes()).hexdigest()}
    report = render(summary)
    metrics = set().union(*(v["metrics"] for v in archive.values()))
    metrics.update(k for row in rows for k in row if not k.startswith("old_") and k not in FIELDS)
    fields = FIELDS + sorted(metrics) + ["old_"+k for k in sorted(metrics)]
    check(len(set(fields)) == len(fields), "duplicate CSV field")
    output.mkdir(parents=True, exist_ok=True)
    with (output/"metrics.csv").open("w", newline="", encoding="utf-8-sig") as f:
        csvfile = csv.DictWriter(f, fieldnames=fields)
        csvfile.writeheader()
        for row in rows:
            csvfile.writerow({k:json.dumps(v, ensure_ascii=False, separators=(",", ":"))
                              if isinstance(v,(list,dict)) else v for k,v in row.items()})
    (output/"summary.json").write_text(json.dumps(summary, ensure_ascii=False, allow_nan=False,
                                                   indent=2), encoding="utf8")
    (output/"Evaluation.md").write_text(report, encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", nargs="+")
    result = run(parser.parse_args().batch)
    for name, data in result["batches"].items():
        print(name, data["successes"], "/", data["total"], "failures", data["failures"])
    print(result["rows"], "rows", ROOT/"measure")
