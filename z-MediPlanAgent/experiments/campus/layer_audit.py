"""Immutable, event-linked verification of actual 06 CLI output. No model or investigator designs."""

import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime
from hashlib import sha256
from core.workspace import ACCEPTANCE
from layout_engine.validation import fingerprint, measure, geometry_id
from agents.scale_design import usage
from .concept_metrics import routes
from .scale_run import load, write, offline, local_env
from .layer_run import BATCH, log


def audit(folder, run="cold"):
    f = folder / run
    path = (folder if run == "cold" else f) / "project.sqlite3"
    assert not path.with_name(path.name + "-wal").exists()
    digest = sha256(path.read_bytes()).hexdigest()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("pragma quick_check").fetchone()[0] == "ok"
        state = {
            k: (n, json.loads(v))
            for k, n, v in db.execute("select key,revision,value from project_state where substr(key,1,1)!='_'")
        }
    versions = {k: n for k, (n, _) in state.items()}
    s = {k: v for k, (_, v) in state.items()}
    p = s["project"]
    assert p == load(folder / "input.json")["project"]
    pre = load(folder / "preflight.json")
    assert (
        pre["project"]
        == fingerprint(p)
        == load(ACCEPTANCE / "05-1223" / folder.name / "preflight.json")["project"]
    )
    result = load(f / "result.json")
    start = load(f / "start.json")
    end = load(f / "end.json")
    events = [json.loads(l) for l in (f / "events.jsonl").read_bytes().splitlines()]
    if run == "repair":
        raw = (folder / "cold/events.jsonl").read_bytes()
        events = [json.loads(l) for l in raw.split(b"Traceback")[0].splitlines()] + events
        assert all(
            e.get("work_id", result["work_id"]) == result["work_id"]
            for e in events
            if e["kind"] == "model_finished"
        )
        assert any(e["kind"] == "tool_result" and e["receipt"]["call_id"] == start["resume_call"] for e in events)
    requests = [e for e in events if e["kind"] == "model_request"]
    done = [e for e in events if e["kind"] == "model_finished"]
    calls = [e for e in events if e["kind"] == "tool_result"]
    assert all(e["model"] == pre["model"] for e in done) and pre["host"] == start["host"] == "tokease.cn"
    t = (datetime.fromisoformat(end["time"]) - datetime.fromisoformat(start["time"])).total_seconds()
    report = dict(
        project=fingerprint(p),
        database=digest,
        events=sha256((f / "events.jsonl").read_bytes()).hexdigest(),
        task_id=result["task_id"],
        work_id=result["work_id"],
        versions=versions,
        rooms=len(p["rooms"]),
        accepted=False,
        status=result["status"],
        budget=result["budget"],
        elapsed=round(t, 2),
        host=pre["host"],
        model=pre["model"],
        requests=len(requests),
        completed=Counter(e["agent"] for e in done),
        delivery=result["delivery"],
        usage={
            k: sum(e["usage"].get(k, 0) for e in done) for k in ("input_tokens", "output_tokens", "total_tokens")
        },
        claims=[
            (e["agent"], e["receipt"]["tool"], e["receipt"]["call_id"], e["receipt"]["data"].get("revision"))
            for e in calls
            if e["receipt"]["ok"]
        ],
        errors=[
            (
                e["agent"],
                e["receipt"]["tool"],
                e["receipt"]["error"]["code"],
                e["receipt"]["error"]["message"][:250],
            )
            for e in calls
            if not e["receipt"]["ok"]
        ],
    )
    if run == "repair":
        begin = load(folder / "cold/start.json")
        stop = load(folder / "cold/end.json")
        report.update(
            first_seconds=(
                datetime.fromisoformat(stop["time"]) - datetime.fromisoformat(begin["time"])
            ).total_seconds(),
            first_database=start["source"],
            first_events=sha256((folder / "cold/events.jsonl").read_bytes()).hexdigest(),
        )
    if "ground_organization" in s:
        intent = s["ground_organization"]["intent"]
        assert "traffic_sections" not in s
        assert intent["binding"] == fingerprint({k: v for k, v in intent.items() if k != "binding"})
        records = [
            e["receipt"]["data"]
            for e in calls
            if e["agent"] == "topology" and e["receipt"]["ok"] and e["receipt"]["tool"] == "consult_access"
        ]
        assert any(fingerprint(a) == intent["prior_receipt"] for a in records)
        report.update(
            intent=intent,
            prior_count=len(records[-1]["candidates"]),
            prediction=s["design_brief"]["prediction"]["checkpoint_sha256"],
        )
    if "ground_study" in s:
        study = s["ground_study"]
        report.update(study=study["report"], search=study["search"])
    if result["delivery"]["current"]:
        assert result["status"] == "completed" and end["handoff"] == 0
        for key, role, tool in [
            ("design_brief", "analyst", "program_ground_floor"),
            ("ground_organization", "topology", "organize_ground_floor"),
            ("ground_study", "layout", "study_ground_floor"),
            ("floor_layout", "lead", "select_ground_floor"),
        ]:
            assert any(
                agent == role and name == tool and n == versions[key] for agent, name, _, n in report["claims"]
            ), key
            assert all(versions[k] == n for k, n in s[key]["sources"].items())
        export = load(f / "handoff.json")
        floor = s["floor_layout"]
        receipt = floor["delivery"]
        assert (
            export["floor"] == floor
            and export["floor_revision"] == versions["floor_layout"] == result["delivery"]["revision"]
        )
        assert receipt["study_revision"] == versions["ground_study"]
        assert intent["binding"] == receipt["concept_binding"] == floor["intent"]["binding"]
        assert receipt["prior_receipt"] == intent["prior_receipt"]
        plan = floor["plan"]
        assert study["trials"][receipt["candidate"] - 1]["plan"] == plan
        check = measure(p, floor["intent"], plan)
        assert not check["errors"] and set(p["rooms"]) <= plan["boxes"].keys()
        assert check["plan_id"] == geometry_id(plan) == receipt["geometry_sha256"]
        assert fingerprint(check) == receipt["assessment_sha256"] == fingerprint(export["check"])
        scope = usage(check, p, s["design_brief"])
        assert set(check["legs"]) == {x["id"] for x in p["trips"]}
        paths = routes(p, plan, check)
        assert all(len(paths[x["id"]]["legs"]) == len(x["stops"]) - 1 for x in p["trips"])
        report.update(
            accepted=True,
            receipt=receipt,
            footprint=check["footprint"],
            net=check["net"],
            columns=len(plan["columns"]),
            rooms_verified=len(set(plan["boxes"]) & p["rooms"].keys()),
            usage_scope=scope,
            trips=paths,
            doors=len(plan["doors"]),
            openings_verified=all(d["id"] in check["verified"] for d in plan["doors"]),
        )
        assert report["openings_verified"]
    assert sha256(path.read_bytes()).hexdigest() == digest
    return report


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    label = sys.argv[1]
    folder = BATCH / label
    run = sys.argv[2] if len(sys.argv) > 2 else "cold"
    report = audit(folder, run)
    archive = folder / ("audit.json" if report["accepted"] else run + "-failure.json")
    if archive.exists():
        assert load(archive) == json.loads(json.dumps(report))
    else:
        write(archive, report)
        log(
            f"{label} {run} 正式回执重新计算 accepted={report['accepted']}，验证房间 {report.get('rooms_verified',0)}，用时 {report['elapsed']} 秒。"
        )
    print(report["status"], report["accepted"], report.get("receipt"), report["usage"], report.get("usage_scope"))
