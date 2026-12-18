"""Rebuild acceptance from archived geometry, independent of trial selection."""

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools.layout12.generate import trials
from tools.layout12.review import audit
from tools.layout_geometry.audit import fingerprint

from .bench import OUT, dump, read

BATCHES = ("open", "off", "historic", "heldout", "model", "blind")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(path):
    case = read(path / "input.json")
    result = read(path / "result.json")
    initial = read(path / "journal.json")
    if len(initial) != 7 or result["count"] != 7:
        raise ValueError("Incomplete series " + str(path))
    for n, trial in enumerate(initial, 1):
        receipt = read(path / f"trial{n:02}.json")
        if trial["ok"] != receipt["report"]["ok"] or trial["issues"] != receipt["report"]["issues"]:
            raise ValueError("Journal differs")
        if receipt["plan"]:
            p = receipt["plan"].copy()
            if p.pop("digest") != trial["digest"] or fingerprint(p) != trial["digest"]:
                raise ValueError("Bad drawing hash " + str(path))
    row = {"picked": len(result["selected"]), "rebuilt": 0, "metrics_equal": 0, "issues": [], "routes": 0}
    for i, gid in enumerate(result["selected"], 1):
        p = read(path / f"r{i:02}.json")
        old = read(path / f"review{i:02}.json")
        if p["digest"] != gid or not old["ok"]:
            raise ValueError("Invalid selection")
        current = audit(case, p)
        if not current["ok"]:
            row["issues"].append(current["issues"])
        if current["metrics"] == old["metrics"]:
            row["metrics_equal"] += 1
        else:
            row["issues"].append(
                [k for k in old["metrics"] if current["metrics"].get(k) != old["metrics"][k]]
            )
        row["rebuilt"] += 1
        row["routes"] += sum(len(v) for v in current["routes"].values())
    if path.name in {"Base", "Y09", "B3", "Regional", "GCN"} and result["ok"]:
        selected = read(path / "r01.json")
        _, p, report = next(trials(case, [selected["params"]["form"]], 0))
        row.update(replay_same=bool(report["ok"] and p["digest"] == selected["digest"]))
    return path.relative_to(OUT / "runs").as_posix(), row


def check():
    inputs = []
    locked = read(OUT / "locked/freeze.json")
    lock = locked["source"]
    receipts = {}
    for batch in BATCHES:
        path = OUT / "runs" / batch
        signed = read(path / "freeze.json")["source"]
        changes = [k for k, v in lock.items() if signed.get(k) != v or sha(Path(k)) != v]
        if changes:
            raise ValueError(changes)
        cases = read(path / "requests.json")
        inputs.extend(path / key for key in cases)
        receipts[batch] = {"frozen": len(lock), "requests": len(cases)}
    if read(OUT / "blind/requests.json") != read(OUT / "runs/blind/requests.json"):
        raise ValueError("Blind tasks differ")
    with ProcessPoolExecutor(max_workers=7) as pool:
        data = dict(pool.map(verify, inputs))
    totals = {
        key: sum(row[key] for row in data.values())
        for key in ("picked", "rebuilt", "metrics_equal", "routes")
    }
    totals["replay"] = {k: r["replay_same"] for k, r in data.items() if "replay_same" in r}
    totals["problems"] = {k: r["issues"] for k, r in data.items() if r["issues"]}
    output = {"frozen": receipts, "totals": totals, "items": data}
    dump(OUT / "review" / "recheck.json", output)
    print(json.dumps(totals, ensure_ascii=False)[:1400])


if __name__ == "__main__":
    check()
