"""Freeze before issuing commissions. Record every attempt and audit exported coordinates."""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from secrets import token_hex
from zipfile import ZIP_DEFLATED, ZipFile

from experiments.layout10 import OUT as OLD
from experiments.layout10.audit_site import check
from experiments.layout10.bench import get, historic, write
from experiments.layout10.clearance import clear
from experiments.layout10.resurvey import barriers, scan
from experiments.layout10.test_agent import make
from tools.layout10.review import audit
from tools.layout11.search import solve
from tools.layout11.structure import profile
from tools.layout_geometry.audit import fingerprint

from . import OUT, ROOT

HISTORY = ["F", "X08", "Y09", "Y10", "court"]


def folder(k):
    if k == "court":
        return OLD / "strategies/court/balanced"
    return OLD / ("known" if k in HISTORY else "fresh") / k


def cases():
    old = get(OLD / "fresh/inputs.json")
    for c in old:
        if c != get(folder(c["id"]) / "input.json"):
            raise ValueError("Historical input changed")
    return [historic(k) for k in HISTORY[:-1]] + [get(folder("court") / "input.json")] + old


def sources():
    files = [
        *ROOT.glob("tools/**/*.py"),
        *ROOT.glob("experiments/layout10/*.py"),
        Path(__file__),
        *ROOT.glob("experiments/layout11/live*.py"),
        *ROOT.glob("tests/test_layout11*.py"),
        *ROOT.glob("core/*.py"),
        ROOT / "experiments/layout07bf/run.py",
        ROOT / "experiments/layout09/__init__.py",
        *ROOT.glob("prompts/layout11*.md"),
    ]
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files}


def stamp():
    return datetime.now(UTC).isoformat()


def start(dest, mode, filtered):
    dest.mkdir(parents=True, exist_ok=False)
    locked = sources()
    write(
        dest / "freeze.json",
        {
            "files": locked,
            "source": fingerprint(locked),
            "time": stamp(),
            "python": sys.version,
            "packages": {k: version(k) for k in ("numpy", "shapely", "networkx")},
            "mode": mode,
            "seed": 11,
            "protocol": "First ranked, no substitution. Reaudit geometry, original schedule, journeys, 0.90 m square.",
        },
    )
    with ZipFile(dest / "source.zip", "x", ZIP_DEFLATED) as archive:
        for name in locked:
            archive.write(ROOT / name, name)
    seed = token_hex(20) if mode == "blind" else None
    batch = make(seed) if seed else cases()
    if filtered:
        if mode != "pilot":
            raise ValueError("Filtering only permitted in pilots")
        batch = [c for c in batch if c["id"] in filtered]
    write(dest / "inputs.json", batch)
    write(dest / "issued.json", {"seed": seed, "inputs": fingerprint(batch), "time": stamp()})


def verify(c, p):
    result = check(c, p)
    m, issues, routes = audit(c["project"], p, c["required"])
    faults = clear(p, 0.9)
    hits = scan(barriers(p), routes)
    if any(p["metrics"].get(k) != v for k, v in m.items()):
        issues.append("metric_mismatch")
    if p["digest"] != fingerprint({k: v for k, v in p.items() if k != "digest"}):
        issues.append("digest")
    return {
        "client": result,
        "issues": issues,
        "clearance": faults,
        "contacts": hits,
        "ok": result["ok"] and not (p["issues"] or issues or hits or faults),
    }, routes


def run(job):
    dest, c, mode = job
    key = c["id"]
    path = dest / key
    path.mkdir(exist_ok=False)
    log = {}
    write(path / "input.json", c)
    record = {"id": key, "started": stamp(), "ok": False, "options": []}
    if mode != "blind":
        p = get(folder(key) / "r01.json")
        original = get(folder(key) / "input.json")
        if any(original[k] != c[k] for k in ("project", "schedule", "required")):
            raise ValueError("Not the same input")
        record["baseline"] = {"digest": p["digest"], "metrics": p["metrics"] | profile(p)}
    try:
        plans = solve(c["project"], c["schedule"], c["required"], journal=log)
        for i, p in enumerate(plans, 1):
            file = path / f"r{i:02}.json"
            write(file, p)
            check_result, routes = verify(c, get(file))
            if i == 1:
                record["ok"] = check_result["ok"]
                write(path / "routes.json", routes)
            record["options"].append(
                dict(
                    method=p["params"]["method"], digest=p["digest"], metrics=p["metrics"], **check_result
                )
            )
    finally:
        write(path / "journal.json", log)
    record["finished"] = stamp()
    write(path / "result.json", record)
    print(
        key,
        log["frames"],
        record["ok"],
        [
            (o["method"], round(o["metrics"]["patient_m"]), o["metrics"]["holes"], o["ok"])
            for o in record["options"]
        ],
        flush=True,
    )
    return {"id": key, "ok": record["ok"], "retained": len(record["options"])}


def main(mode, name, filtered):
    if mode not in ("pilot", "replay", "blind") or not name.isalnum():
        raise ValueError("Expected pilot/replay/blind and a new alphanumeric name")
    dest = OUT / name
    if not dest.exists():
        start(dest, mode, filtered)
    lock = get(dest / "freeze.json")
    batch = get(dest / "inputs.json")
    if lock["mode"] != mode or get(dest / "issued.json")["inputs"] != fingerprint(batch):
        raise RuntimeError("Frozen commissions changed")
    if sources() != lock["files"]:
        raise RuntimeError("Solver changed before measurement")
    todo = [(dest, c, mode) for c in batch if not (dest / c["id"] / "result.json").is_file()]
    with ProcessPoolExecutor(min(len(todo) or 1, 10)) as pool:
        list(pool.map(run, todo, chunksize=1))
    if sources() != lock["files"]:
        raise RuntimeError("Source changed during measurement")
    results = [get(dest / c["id"] / "result.json") for c in batch]
    write(
        dest / "summary.json",
        {
            "time": stamp(),
            "ok": sum(r["ok"] for r in results),
            "cases": len(results),
            "source": lock["source"],
        },
    )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
