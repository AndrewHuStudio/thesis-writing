"""Record the first choice and failed attempts. Never replace a blind case."""

import json
import sys
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from secrets import token_hex
from time import perf_counter

from experiments.layout07bf.run import get
from experiments.layout09 import OUT as OLD
from tools.layout10.review import paths
from tools.layout10.search import alignment, solve
from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint
from tools.layout_units import service_project

from . import OUT, ROOT
from .audit_site import check
from .test_agent import make

KNOWN = ["F", "X08", "Y08", "Y09", "Y10", "XL"]


def write(file, value):
    file.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf8"
    )


def historic(key):
    location = Path("fresh" if key.startswith("Y") else "known") / key / "09"
    with zipfile.ZipFile(ROOT / "../docs/layout/layout09/evidence.zip") as z:
        for name in ("r01.json", "input.json", "audit.json"):
            if z.read((location / name).as_posix()) != (OLD / location / name).read_bytes():
                raise ValueError("Archive differs " + key)
    c = get(OLD / location / "input.json")
    p = service_project(c["project"], c["brief"])
    groups = {g["id"]: g["name"] for g in c["brief"]["groups"]}
    seats = {v["hall"]: v["minimum_seats"] for v in p["waiting_units"]}
    schedule = [
        {
            "key": r["id"],
            "name": r["name"],
            "group": groups[r["group_id"]],
            "kind": p["joint_program"]["room_types"][r["id"]],
            "count": r["count"]["value"],
            "area": r["unit_net_m2"]["value"],
            "minimum_seats": seats.get("brief:" + r["id"] + ":1", 0),
        }
        for r in c["brief"]["rooms"]
    ]
    labels = {"brief:" + r["key"] + ":1": r["name"] for r in schedule}
    pairs = [[labels[t["from_id"]], labels[t["to_id"]]] for t in p["layout_interfaces"]]
    old = get(OLD / location / "r01.json")
    rooms = []
    for r in old["floor"]["spaces"]:
        if r["room_id"]:
            g = polygon(r)
            if g.equals(g.envelope):
                rooms.append({"kind": "unit", "box": g.bounds})
    a = get(OLD / location / "audit.json")
    return {
        "id": key,
        "level": "C",
        "source": "layout09",
        "project": p,
        "schedule": schedule,
        "required": pairs,
        "archive": location.as_posix(),
        "old_digest": fingerprint(old),
        "baseline": dict(
            **alignment(rooms),
            rooms=len(rooms),
            area=a["verified"]["occupied"],
            old_m=a["verified"]["median_m"],
            old_long=a["verified"]["longest_m"],
        ),
    }


def freeze():
    files = [
        *ROOT.glob("tools/**/*.py"),
        *ROOT.glob("core/*.py"),
        *ROOT.glob("agents/*.py"),
        *ROOT.glob("prompts/layout10*.md"),
        ROOT / "prompts/runtime.md",
        ROOT / "mediplan.py",
        *ROOT.glob("tests/test_layout10*.py"),
        *(
            ROOT / "experiments/layout10" / p
            for p in (
                "__init__.py",
                "bench.py",
                "test_agent.py",
                "sites.py",
                "audit_site.py",
                "move_request.py",
                "live.py",
                "live_validation.py",
                "confirm.py",
            )
        ),
    ]
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files}


def start(dest, mode):
    dest.mkdir(parents=True, exist_ok=False)
    locked = freeze()
    write(
        dest / "lock.json",
        {
            "files": locked,
            "source": fingerprint(locked),
            "python": sys.version,
            "versions": {k: version(k) for k in ("shapely", "numpy", "networkx", "ortools")},
            "time": datetime.now(UTC).isoformat(),
            "mode": mode,
            "protocol": "First ranked, preserve all, 12 detailed attempts, four eligible, fallback empty if no fit",
        },
    )
    with zipfile.ZipFile(dest / "solver.zip", "x", zipfile.ZIP_DEFLATED) as z:
        for name in locked:
            z.write(ROOT / name, name)
    seed = token_hex(20) if mode == "blind" else None
    if mode == "replay":
        seed = get(OUT / "blind/seed.json")["seed"]
    cases = make(seed) if seed else [historic(k) for k in KNOWN]
    if mode == "replay" and cases != get(OUT / "blind/inputs.json"):
        raise RuntimeError("Commission replay mismatch")
    write(dest / "inputs.json", cases)
    write(
        dest / "seed.json",
        {"seed": seed, "generator": 10, "inputs": fingerprint(cases), "time": datetime.now(UTC).isoformat()},
    )


def signature(plan):
    """Invariant to corridor names, drawing origin and changes in doorway width."""
    sites = {r["id"]: r for r in plan["rooms"]}
    by_corridor = {k: [] for k, r in sites.items() if r["kind"] == "corridor"}
    for d in plan["doors"]:
        a, b = d["spaces"]
        if b in by_corridor and a not in by_corridor:
            by_corridor[b].append(a)
    return fingerprint([sorted(sorted(set(v)) for v in by_corridor.values()), plan["metrics"]["cycles"]])


def run(job):
    dest, c = job
    folder = dest / c["id"]
    folder.mkdir(exist_ok=False)
    journal = {}
    write(folder / "input.json", c)
    t = perf_counter()
    try:
        options = solve(c["project"], c["schedule"], c["required"], journal=journal)
        details = []
        for i, p in enumerate(options, 1):
            write(folder / f"r{i:02}.json", p)
            audit = check(c, p)
            details.append(
                {
                    "digest": p["digest"],
                    "metrics": p["metrics"],
                    "issues": p["issues"],
                    "topology": signature(p),
                    "client": audit,
                }
            )
        valid = [d for d in details if d["client"]["ok"] and not d["issues"]]
        passed = bool(valid and valid[0] == details[0])
        if options:
            write(folder / "routes.json", paths(c["project"], options[0]))
        result = {
            "id": c["id"],
            "source": c["source"],
            "ok": passed,
            "n": len(details),
            "eligible": len(valid),
            "distinct": len({r["topology"] for r in valid}),
            "options": details,
            "seconds": round(perf_counter() - t, 3),
        }
        write(folder / "result.json", result)
    except Exception as err:
        write(folder / "error.json", {"type": type(err).__name__, "message": str(err)})
        raise
    finally:
        write(folder / "journal.json", journal)
    summary = {k: v for k, v in result.items() if k != "options"}
    print(
        c["id"],
        summary,
        details[0]["issues"][:2] if details else journal.get("failure", "empty"),
        (details[0]["client"]["issues"][:2] if details else []),
        flush=True,
    )
    return summary


def batch(name, mode):
    dest = OUT / name
    if not dest.exists():
        start(dest, mode)
    src = get(dest / "lock.json")
    if src["mode"] != mode or src["files"] != freeze():
        raise RuntimeError("Use a new batch name if source changed")
    inputs = get(dest / "inputs.json")
    if fingerprint(inputs) != get(dest / "seed.json")["inputs"]:
        raise RuntimeError("Changed inputs")
    todo = [(dest, c) for c in inputs if not (dest / c["id"] / "result.json").exists()]
    with ProcessPoolExecutor(4) as runners:
        list(runners.map(run, todo))
    summary = []
    for c in inputs:
        r = get(dest / c["id"] / "result.json")
        summary.append({k: v for k, v in r.items() if k != "options"})
    if freeze() != src["files"]:
        raise RuntimeError("Source changed during measurement")
    write(dest / "summary.json", summary)
    print("First choice", Counter(r["ok"] for r in summary))


if __name__ == "__main__":
    mode, name = sys.argv[1:]
    if mode not in ("blind", "replay", "historic") or not name.isalnum():
        raise ValueError("Use blind, replay or historic followed by a new batch name")
    batch(name, mode)
