"""Read private experiment checkpoints without changing their contents or contacting any service."""

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from hashlib import sha256
from core.workspace import ACCEPTANCE
from layout_engine.validation import fingerprint
from .commission import project


HOME = ACCEPTANCE / "phase19"


def read(path):
    return json.loads(path.read_bytes())


def stages():
    return [p.parent for p in sorted(HOME.glob("B*/*/timing.json"))]


def events(folder):
    return [
        json.loads(a)
        for a in (folder / "events.jsonl").read_bytes().splitlines()
        if a.startswith(b"{") and a.endswith(b"}")
    ]


def snapshot(folder):
    with closing(
        sqlite3.connect((folder / "checkpoint.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        values = {
            key: json.loads(v)
            for key, v in db.execute("select key,value from project_state where key not like '_core%'")
        }
        studies = [
            json.loads(v)
            for (v,) in db.execute(
                "select value from artifact_revisions where key='ground_study' order by revision"
            )
        ]
    return values, studies


def audit(folder):
    log = events(folder)
    timings = read(folder / "timing.json")
    requests = [json.loads(l) for l in (folder / "usage.jsonl").read_bytes().splitlines()]
    valid = [e for e in log if e["kind"] == "tool_result" and e["receipt"]["ok"]]
    roles = Counter(e["agent"] for e in valid)
    timings["missing_usage"] = sum(not e.get("usage") for e in requests)
    timings["prompt"] = sum((e.get("usage") or {}).get("prompt_tokens", 0) for e in requests)
    timings["reply"] = sum((e.get("usage") or {}).get("completion_tokens", 0) for e in requests)
    timings["cached"] = sum(
        ((e.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens", 0) for e in requests
    )
    assert timings["usage"] == len(requests)
    result = read(folder / "result.json") if (folder / "result.json").stat().st_size else {}
    db, studies = snapshot(folder)
    report = db.get("floor_review_report", {})
    check = report.get("check")
    trials = [t for s in studies for t in s["trials"]]
    return dict(
        label=folder.parent.name,
        stage=folder.name,
        version=read(folder / "run.json")["version"][:8],
        roles=dict(roles),
        status=result.get("status"),
        current=result.get("delivery", {}).get("current"),
        attempts=len(trials),
        valid=sum(not t["errors"] for t in trials),
        floor=db.get("floor_layout", {}).get("delivery"),
        failed=sum(e["kind"] == "tool_result" and not e["receipt"]["ok"] for e in log),
        patient=check["indoor"]["patient"]["mean"] if check else None,
        **timings,
    )


def decisions(folder, base=None, *, intermediate=False):
    folder = Path(folder)
    summary = audit(folder)
    db, studies = snapshot(folder)
    if intermediate:
        assert base and not summary["current"] and summary["status"] == "blocked"
        accepted = dict(floor=db["floor_layout"], review=db["floor_review_report"])
    else:
        accepted = read(folder / "verified.json")
        assert summary["current"]
    roles = set(summary["roles"])
    if folder.name.endswith("-recheck"):
        thread = read(folder / "result.json")["task_id"]
        for prev in folder.parent.glob("*/result.json"):
            if prev.parent == folder or not prev.stat().st_size:
                continue
            if read(prev)["task_id"] == thread:
                roles.update(audit(prev.parent)["roles"])
    assert roles == ({"lead", "topology", "layout", "reviewer"} | (set() if base else {"analyst"}))
    f = accepted["floor"]
    assert f == db["floor_layout"] and accepted["review"] == db["floor_review_report"]
    d = f["delivery"]
    trial = studies[d["study_revision"] - 1]["trials"][d["candidate"] - 1]
    assert not trial["errors"] and trial["plan"] == f["plan"]
    assert fingerprint(accepted["review"]["check"]) == d["assessment_sha256"]
    initial = project()
    assert db["project"] == initial
    brief = db["design_brief"]
    p = brief["problem"]
    changes = {k: r["area"] for k, r in p["rooms"].items() if r["area"] != initial["rooms"][k]["area"]}
    original = fingerprint(initial)
    for k, v in changes.items():
        initial["rooms"][k]["area"] = v
    assert initial == p
    row = dict(
        label=folder.parent.name,
        intermediate=intermediate,
        source=original,
        seats=brief["waiting"],
        increases=changes,
        organization=f["intent"],
        control=trial["control"],
        assessment=d["assessment_sha256"],
        receipt=sha256((folder / "events.jsonl").read_bytes()).hexdigest(),
    )
    if base:
        row.update(
            label=row["label"] + "r" + str(accepted["review"]["sources"]["floor_layout"]),
            base=base,
            moved=f["change"]["moved"],
        )
    return row


if __name__ == "__main__":
    for path in stages():
        print(json.dumps(audit(path), ensure_ascii=False))
