"""Read-only replay of the Layout10 live receipts and client checks; never calls a model."""

import csv
from collections import Counter
from hashlib import sha256

from core.model import decode
from tools.layout_geometry.audit import fingerprint

from .live import OUT, write
from .live_validation import validate


def get(path):
    return decode(path.read_text("utf8"))


def export(name, rows):
    with (OUT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def examine(folder):
    meta = get(folder.parent / "inputs.json")
    case = get(folder / "input.json")
    assert case in meta["cases"]
    info = get(folder / "run.json") if (folder / "run.json").exists() else {}
    result = get(folder / "result.json") if (folder / "result.json").exists() else {}
    events = folder / "events.jsonl"
    records = [decode(s) for s in events.read_text("utf8").splitlines()] if events.exists() else []
    calls = [r for r in records if r["kind"] == "model_finished"]
    roles = Counter(r["agent"] for r in calls)
    tokens = sum(r["usage"]["total_tokens"] for r in calls)
    receipts = [r["receipt"] for r in records if r["kind"] == "tool_result"]
    errors = Counter(r["error"]["code"] for r in receipts if not r["ok"])
    delegated = [r["data"] for r in receipts if r["tool"] == "delegate" and r["ok"]]
    if result:
        assert len(calls) == result["model_calls"] and result["tokens"] == tokens
    previous = meta.get("parent_batch")
    return dict(
        batch=folder.parent.name,
        case=folder.name,
        parent=previous,
        mode=(
            "pilot"
            if folder.parent.name.startswith("precheck")
            else "resume"
            if meta.get("resuming")
            else "recover"
            if meta.get("recovering")
            else "exchange"
            if meta.get("move")
            else "door"
            if previous
            else "design"
        ),
        task=info.get("task_id"),
        model=info.get("model"),
        tokens=tokens,
        model_calls=len(calls),
        **{k: roles[k] for k in ("lead", "analyst", "topology", "layout", "reviewer")},
        trace_verified=bool(result.get("trace_url")),
        status=result.get("status", "exception"),
        error=get(folder / "error.json")["error_type"] if (folder / "error.json").exists() else None,
        client_passed=result.get("client_passed"),
        elapsed_s=result.get("elapsed_s"),
        attempt_budget=result.get("budget", {}).get("limit"),
        cumulative_steps=result.get("budget", {}).get("used"),
        model_failures=sum(r["kind"] == "model_failed" for r in records),
        rejected_tools=sum(errors.values()),
        assignments=" ".join(d["agent"] + "/" + d["status"] for d in delegated),
        tool_errors=dict(errors),
        input_sha256=sha256((folder / "input.json").read_bytes()).hexdigest(),
    )


def episode(index, row):
    batch, key = row["batch"], row["case"]
    folder = OUT / batch / key
    chain = [row]
    while chain[-1]["mode"] in ("resume", "recover"):
        chain.append(index[chain[-1]["parent"], key])
    original = chain[-1]
    assert all(r["task"] == row["task"] and r["input_sha256"] == row["input_sha256"] for r in chain)
    calls = sum(r["model_calls"] for r in chain)
    if row["cumulative_steps"] is not None:
        assert row["cumulative_steps"] == calls
    receipt = {
        "case": key,
        "mode": original["mode"],
        "start": original["batch"],
        "end": batch,
        "start_status": original["status"],
        "original_calls": original["model_calls"],
        "continues": len(chain) - 1,
        "calls": calls,
        "tokens": sum(r["tokens"] for r in chain),
        "client_passed": row["client_passed"],
        "status": row["status"],
    }
    if not (folder / "issued.json").exists():
        return receipt
    snapshot = get(folder / "artifacts.json")
    program = snapshot["program"][1]
    selection = snapshot["selection"][1]
    requirements = snapshot["organization"][1]
    version = get(folder / "issued.json")
    task, order = None, None
    if original["parent"]:
        task = get(folder / "change.json")
        base = get(OUT / original["parent"] / key / "issued.json")
        order = {"base": base}
        assert version["parent"] == base["digest"] and version["revision"] == base["revision"] + 1
    audited, plan = validate(get(folder / "input.json"), snapshot, task=task, order=order)
    assert plan == version and audited["ok"] == row["client_passed"]
    assert selection["digest"] == fingerprint(plan)
    assert plan["digest"] == fingerprint({k: v for k, v in plan.items() if k != "digest"})
    fields = (
        "rooms",
        "clinics",
        "net_m2",
        "wall_m2",
        "footprint_m2",
        "doors",
        "windows",
        "collisions",
        "seats",
        "patient_m",
        "patient_max_m",
        "extended_m",
        "staff_wait",
        "staff_m",
        "delivery_m",
        "cycles",
        "traffic_share",
        "shared_staff_corridors",
        "clean_soiled_corridors",
        "area_error",
    )
    return receipt | dict(
        version=plan["version"],
        revision=plan["revision"],
        parent_digest=plan["parent"],
        digest=plan["digest"],
        strategy=requirements["strategy"],
        required=requirements["required"],
        candidate=selection["candidate"],
        halls=program["halls"],
        task=task["request"] if task else "",
        client_issues=audited["issues"],
        moved=audited.get("moved"),
        retained_doors=audited.get("prior_doors"),
        changed_doors=audited.get("doors_changed"),
        **{k: plan["metrics"][k] for k in fields},
    )


def main():
    inputs = [p for p in sorted(OUT.glob("*/*/input.json")) if (p.parent.parent / "inputs.json").exists()]
    runs = [examine(p.parent) for p in inputs]
    index = {(r["batch"], r["case"]): r for r in runs}
    resumed = {(r["parent"], r["case"]) for r in runs if r["mode"] in ("resume", "recover")}
    completed = [episode(index, r) for k, r in index.items() if k not in resumed and r["mode"] != "pilot"]
    completed.sort(key=lambda r: (r["mode"], r["case"], r["start"]))
    export("runs", runs)
    export("deliveries", completed)
    summary = {}
    for mode in ("design", "door", "exchange"):
        trials = [r for r in completed if r["mode"] == mode]
        summary[mode] = {
            "attempts": len(trials),
            "initial": sum(r["start_status"] == "completed" for r in trials),
            "approved": sum(bool(r["client_passed"]) for r in trials),
            "calls": sum(r["calls"] for r in trials),
            "tokens": sum(r["tokens"] for r in trials),
        }
    summary.update(
        total_calls=sum(r["model_calls"] for r in runs),
        total_tokens=sum(r["tokens"] for r in runs),
        failures=sum(r["model_failures"] for r in runs),
        traces=sum(r["trace_verified"] for r in runs),
    )
    write(OUT / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    main()
