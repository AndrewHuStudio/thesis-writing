"""Run real professional tools on immutable inputs, separately from model benchmarks."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from time import perf_counter
from zipfile import ZipFile

# Working directory chooses the implementation under test, including the unmodified baseline.
sys.path.insert(0, str(Path.cwd()))
from tools.layout18 import formal
from tools.layout_geometry.audit import fingerprint
from tools.reviewer.floor import build_report
from tools.reviewer.publication import validate

ARCHIVE = Path(__file__).resolve().parents[1]/"../docs/phase1/evidence/phase1.zip"


def source(root, key, revision=1):
    with ZipFile(ARCHIVE) as z:
        case = json.loads(z.read(key+".json"))
    db = root/case["stages"][0]["name"]/"project.sqlite3"
    if Path(str(db)+"-wal").exists() and Path(str(db)+"-wal").stat().st_size:
        raise ValueError("Expected a closed archive")
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as conn:
        def read_version(name, version):
            row = conn.execute("SELECT value FROM artifact_revisions WHERE key=? AND revision=?",
                               (name, version)).fetchone()
            return json.loads(row[0])
        floor = read_version("floor_layout", revision)
        study = floor["delivery"]["study_revision"]
        refs = floor["sources"] | dict(floor_layout=revision, ground_study=study, floor_review_report=revision)
        return {k: (v, read_version(k, v)) for k, v in refs.items()}


def benchmark(root, key, revision, generate):
    data = source(root, key, revision)
    read = lambda keys: {k: data[k] for k in keys}
    floor = data["floor_layout"][1]
    args = floor["delivery"]
    times = {}

    def run(name, fn, *params):
        now = perf_counter()
        result = fn(*params)
        times[name] = round(perf_counter()-now, 5)
        return result

    study = data["ground_study"][1]
    # A repair must see the old floor and report up to the instant of publication.
    prior = data.copy()
    if repair := study["method"].get("repair"):
        previous = source(root, key, repair["versions"]["floor_layout"])
        prior.update({k: previous[k] for k in repair["versions"]})
    def before(keys):
        return {k: prior[k] for k in keys}
    if generate:
        if revision != 1 and not repair:
            raise ValueError("Reconsideration has no new trial")
        options = dict(organization_revision=floor["sources"]["ground_organization"], seed=args["seed"],
                       count=3, decision=study["decision"])
        if repair:
            options.update(repair_report=repair["versions"]["floor_review_report"], count=1)
        new = run("study", formal.study, options, before)
        assert fingerprint(new["plans"]) == fingerprint(study["plans"]), "Candidate divergence"
        assert fingerprint(new["comparison"]) == fingerprint(study["comparison"])
    selected = run("select", formal.select, args, before)
    # Early Phase 1 repair fixtures predate repair_sources. Validate that binding against
    # the exact prior report/floor; keep both raw hashes and compare all other fields.
    expected = floor
    legacy = bool(repair and "repair_sources" not in args)
    if legacy:
        versions = repair["versions"]
        assert all(before([k])[k][0] == v for k, v in versions.items())
        expected = floor | {"delivery": args | {"repair_sources": versions}}
    assert fingerprint(selected) == fingerprint(expected)
    run("validate", formal.validate_floor, selected, before)
    for name in ("layout", "lead"):
        metrics = run(name, formal.remeasure, read, selected)
        assert fingerprint(metrics) == args["assessment_sha256"]
    report = run("review", build_report, {"floor_revision": revision}, read)
    run("validate_review", validate, report, read)
    assert fingerprint(report) == fingerprint(data["floor_review_report"][1])
    assert all(r["doorIds"] and r["indoorM"] > 0 for r in report["routes"])
    return dict(case=key, revision=revision, times=times, seconds=round(sum(times.values()), 4),
                legacy_repair=legacy, original=fingerprint(floor), published=fingerprint(selected),
                assessment=args["assessment_sha256"], geometry=report["planId"], report=fingerprint(report),
                rooms=len(floor["plan"]["rooms"]), doors=len(floor["plan"]["doors"]),
                entries=len(report["entries"]), routes=len(report["routes"]), issues=len(report["issues"]),
                alternatives=len(study["plans"]), mode=study["method"]["mode"], seed=args["seed"])


def contexts(root):
    """Isolate adapter impact at fixed saved history. This cannot predict live turns or Token usage."""
    from collections import Counter, defaultdict
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    from agents.decision_context import CONTRACT, project_request
    from core.context import prepare_context
    from core.model import encode
    from core.runtime import Runtime
    from core.store import Store
    from core.workspace import TEMP
    from experiments.performance_run import request_sizes
    from mediplan import mediplan, load_prompt

    serde = JsonPlusSerializer()
    TEMP.mkdir(parents=True, exist_ok=True)
    totals = {}
    with TemporaryDirectory(dir=TEMP) as scratch, ZipFile(ARCHIVE) as archive:
        with patch("mediplan.Runtime", wraps=Runtime) as constructor:
            mediplan(None, Store(Path(scratch)/"registry.sqlite3"))
        runtime = Runtime(*constructor.call_args.args, **constructor.call_args.kwargs)
        for key in "ABCDEFGI":
            stages = json.loads(archive.read(key+".json"))["stages"]
            stages = [root/s["name"] for s in stages]
            turns = set()
            for folder in stages:
                for line in (folder/"events.jsonl").read_text("utf8").splitlines():
                    if line.startswith("{") and (event := json.loads(line))["kind"] == "model_finished":
                        turns.add(event["turn_id"])
            db = stages[0]/"project.sqlite3"
            uri = db.resolve().as_uri()+"?mode=ro&immutable=1"
            seen = set()
            results = defaultdict(Counter)
            with closing(sqlite3.connect(uri, uri=True)) as conn:
                for kind, raw in conn.execute("SELECT type, checkpoint FROM checkpoints ORDER BY checkpoint_id"):
                    state = serde.loads_typed((kind, raw))["channel_values"]
                    if "branch:to:choose" not in state or state.get("turn_id") not in turns:
                        continue
                    identity = state["task_id"], state["turn_id"], state["steps"]
                    if identity in seen:
                        continue
                    seen.add(identity)
                    role = runtime.agents[state["agent"]]
                    tools = runtime.registry(role, not state.get("parent_task_id"),
                                             read_only=bool(state.get("delegation_read_only")))
                    tools = runtime.scoped_tools(state, tools)
                    definitions = [t.definition() for t in tools.values()]
                    scope = state.get("completion_scope", {})
                    contract = dict(task_type=state.get("completion_type"), scope=scope,
                                    handoff=state.get("handoff_context"))
                    # Do not substitute today's project state into yesterday's request.
                    refs = {}
                    for r in state.get("evidence", []):
                        if r["tool"] == "read_artifact" and r["receipt"]["ok"]:
                            ref = r["receipt"]["data"]["artifact"]
                            refs[ref["key"]] = {"revision": ref["revision"]}
                    contract["project_work"] = refs
                    system = dict(role="system", content=load_prompt(role.prompt)+CONTRACT+encode(contract))
                    prepared = prepare_context(system, state["messages"], definitions,
                                               task_start=state["task_start"], read_keys=role.read_keys,
                                               publishing_tools={t.name for t in tools.values() if t.publishes},
                                               scope=scope, working=state.get("working_context"))
                    old = prepared.messages, definitions
                    new = project_request(*old)
                    row = results[role.name]
                    row["snapshots"] += 1
                    for label, pair in (("before", old), ("after", new)):
                        sizes = request_sizes(*pair)
                        for part, n in sizes.items():
                            row[label+"/"+part] += n
                        peak = label+"/peak"
                        row[peak] = max(row[peak], sizes["request"])
            totals[key] = results
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("cases", nargs="*")
    parser.add_argument("--contexts", action="store_true")
    parser.add_argument("--revision", type=int, default=1)
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    if args.contexts:
        print(json.dumps(contexts(args.original)))
    elif not args.cases or set(args.cases)-set("ABCDEFGI"):
        parser.error("Specify one or more Phase 1 cases")
    for case in args.cases:
        print(json.dumps(benchmark(args.original, case, args.revision, args.generate)), flush=True)
