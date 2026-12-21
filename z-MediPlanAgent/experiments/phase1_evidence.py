"""Export selected real CLI runs, preserving stops. Recheck geometry with no online service."""

import argparse
import json
from hashlib import sha256
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from tools.layout_geometry.audit import fingerprint
from tools.layout18.formal import BRIEF_KEY, LAYOUT_KEY, ORG, PROJECT, REPORT, STUDY
from tools.reviewer.floor import build_report
from tools.reviewer.recheck import comparison

SOURCE = ACCEPTANCE / "phase1"
OUT = ROOT / "../docs/phase1/evidence/phase1.zip"
RUNS = {
    "A": ["A", "A-resumed"],
    "B": ["B-2", "B-2-continued"],
    "B2": ["B-revise", "B-revise-continued", "B-recovered"],
    "C": ["C", "C-continued", "C-retry"],
    "D": ["D-corrected", "D-corrected-continued"],
    "E": ["E"], "F": ["F", "F-continued"], "G": ["G", "G-continued"],
    "I": ["I", "I-continued"],
}
NAMES = {"A": "社区门诊", "B": "全科与眼科", "B2": "两科改案", "C": "狭长三科门诊",
         "D": "折形四科门诊", "E": "斜向用地策划", "F": "多组团综合医院", "G": "切角用地", "I": "文字概念委托",
         "L": "两科门诊 GCN 专项"}


def load(path):
    return json.loads(path.read_text("utf-8"))


def receipts(folder):
    summary = load(folder / "timing.json")
    raw = folder / "result.json"
    answer = load(raw) if raw.stat().st_size else {}
    events, errors, largest = [], {}, {}
    for line in (folder / "events.jsonl").read_text("utf8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event["kind"]
        if kind == "context_prepared" and event["context_original_bytes"] > largest.get("original_bytes", 0):
            largest = dict(original_bytes=event["context_original_bytes"], prepared_bytes=event["context_bytes"])
        if kind not in {"task_started", "tool_started", "model_failed", "completion_checked", "model_finished",
                        "delegated", "step_budget_exhausted", "tool_result", "task_budget_exhausted"}:
            continue
        row = {k: event[k] for k in ("agent", "task_id", "parent_task_id", "kind", "usage", "verified",
                                      "tool", "call_id", "task_type", "stop_reason", "specialist", "child_id") if k in event}
        if kind == "tool_result":
            info = event["receipt"]
            result = info.get("data") or {}
            row.update(tool=info.get("tool"), call_id=info.get("call_id"), ok=info["ok"],
                       error=info.get("error", {}).get("code"), ms=info.get("elapsed_ms"))
            if row.get("error"):
                code = row["error"]
                errors[code] = errors.get(code, 0) + 1
            if isinstance(result, dict):
                row["result"] = {k: result[k] for k in ("agent", "task_id", "artifacts", "status", "key",
                                                       "revision", "assessment_sha256") if k in result}
        events.append(row)
    return dict(name=folder.name, status=answer.get("status", "exception"), stop=answer.get("stop_reason"),
                model=answer.get("model"), task_id=answer.get("task_id"), budget=answer.get("budget"),
                **{k: summary[k] for k in ("seconds", "exit_code", "calls", "tokens")},
                largest_context=largest, errors=errors, events=events)


def record(tag, runs):
    root = SOURCE / ("B-2" if tag == "B2" else runs[0])
    db = Store(root / "project.sqlite3")
    result = load(SOURCE / runs[-1] / "result.json")
    assert result["status"] == "completed", runs
    answer = result["completion"]
    report_ref = answer["review"]["artifact"]
    report = db.read_revision(REPORT, report_ref["revision"])[0]
    assert report["sources"][LAYOUT_KEY] == answer["artifact"]["revision"]
    state = {k: db.read_revision(k, v)[0] for k, v in report["sources"].items()}
    floor = state[LAYOUT_KEY]
    binding = floor["delivery"]
    study = db.read_revision(STUDY, binding["study_revision"])[0]
    i = binding["candidate"] - 1
    assert study["plans"][i] == floor["plan"]
    prediction = study["method"]["prediction"]
    stages = [receipts(SOURCE / run) for run in runs]
    assert {s["task_id"] for s in stages} <= {None, result["task_id"]}
    tools = [event for stage in stages for event in stage["events"]
             if event["kind"] == "tool_result" and event["ok"]]
    required = {("lead", "measure_floor_layout"), ("layout", "select_ground_floor"),
                ("layout", "measure_floor_layout"), ("reviewer", "review_floor_layout")}
    if tag != "B2":
        required.update({("analyst", "program_ground_floor"), ("topology", "organize_ground_floor")})
    assert required <= {(t["agent"], t["tool"]) for t in tools}
    assert len({r["id"] for r in report["rooms"]}) == len(floor["plan"]["rooms"])
    return dict(name=NAMES[tag], commission=load(SOURCE / runs[0] / "input.json"), model=result["model"],
                report_revision=report_ref["revision"], sources=report["sources"], **state,
                comparison=study["comparison"], method=study["method"]["mode"],
                trial_results=[{k: r[k] for k in ("index", "stage", "ok", "issues", "selected") if k in r}
                               for r in study["method"]["trials"]],
                prediction=prediction, realization=study["method"].get("model_checks", [None])[i],
                edits=study["method"].get("edits"),
                deferred=study["method"].get("repair", {}).get("deferred"), review=report,
                stages=stages, design_seconds=round(sum(s["seconds"] for s in stages), 3),
                calls=sum(s["calls"] for s in stages), tool_count=len(tools),
                token_usage={k: sum(s["tokens"][k] for s in stages) for k in ("input_tokens", "output_tokens")},
                finish=result["result"], assessment=answer["review"].get("comparison"))


def check(data):
    for tag, run in data.items():
        floor = run[LAYOUT_KEY]
        sources = run["sources"]
        read = lambda keys: {k: (sources[k], run[k]) for k in keys}
        assert sources[PROJECT] == run[BRIEF_KEY]["project_revision"]
        assert run[ORG]["sources"][BRIEF_KEY] == sources[BRIEF_KEY]
        assert fingerprint(floor["plan"]) == run["review"]["planId"]
        # build_report calls verified_scene and remeasures the selected plan against its original inputs.
        review = build_report({"floor_revision": sources[LAYOUT_KEY]}, read)
        assert fingerprint(review) == fingerprint(run["review"]), tag
        print(tag, run["calls"], run["design_seconds"], len(review["rooms"]), len(review["routes"]),
              review["indoor"]["patient"], flush=True)
    if "L" in data:
        run = data["L"]
        assert run["prediction"]["model"] == "GCN" and run["prediction"]["advisory_only"]
        assert run["project"] == data["B"]["project"]
        from tools.layout18.relations import assess
        assert assess(run["prediction"], run[LAYOUT_KEY]["plan"]) == run["realization"]["global"]
    after = data["B2"]
    result = comparison(data["B"]["review"], after["review"])
    assert result["status"] == "compared"
    assert result | {"beforeReport": data["B"]["report_revision"]} == after["assessment"]
    assert after[LAYOUT_KEY]["plan"]["parent"] == data["B"]["review"]["planId"]


def read_archive(file=OUT):
    with ZipFile(file) as z:
        manifest = json.loads(z.read("manifest.json"))
        for path, digest in manifest["sha256"].items():
            if sha256(z.read(path)).hexdigest() != digest:
                raise ValueError("Invalid evidence: " + path)
        data = {key: json.loads(z.read(key + ".json")) for key in manifest["cases"]}
        if "followups.json" in manifest["sha256"]:
            turns = json.loads(z.read("followups.json"))
            for name, origin in (("B-return", "B"), ("B-reselect", "B2")):
                step = turns[name]
                assert step["planId"] == data[origin]["review"]["planId"]
                assert step["restored_from"] == data[origin]["sources"][LAYOUT_KEY]
                assert step["task_id"] == data[origin]["stages"][0]["task_id"]
            assert turns["J"]["status"] == "needs_input" and turns["J-answer"]["status"] == "completed"
        return data


def followups(data):
    db = Store(SOURCE / "B-2/project.sqlite3")
    steps = {}
    for name in ("B-compare", "B-return", "B-reselect", "B-final", "B-verify", "B-denominator", "B-counts", "J", "J-answer"):
        folder = SOURCE / name
        answer = load(folder / "result.json")
        stage = receipts(folder)
        assert stage["status"] == ("needs_input" if name == "J" else "completed"), name
        if name == "J-answer":
            assert stage["task_id"] == steps["J"]["task_id"]
        if name.startswith("B-"):
            assert stage["task_id"] == data["B"]["stages"][0]["task_id"]
        if name in ("B-return", "B-reselect"):
            completion = answer["completion"]
            origin = data["B" if name == "B-return" else "B2"]
            revision = completion["artifact"]["revision"]
            floor = db.read_revision(LAYOUT_KEY, revision)[0]
            assert floor["delivery"]["restored_from"] == origin["sources"][LAYOUT_KEY]
            assert floor["plan"] == origin[LAYOUT_KEY]["plan"]
            review_version = completion["review"]["artifact"]["revision"]
            review = db.read_revision(REPORT, review_version)[0]
            assert review["sources"][LAYOUT_KEY] == revision
            assert review["routes"] == origin["review"]["routes"]
            assert review["indoor"] == origin["review"]["indoor"]
            stage.update(versions=review["sources"] | {REPORT: review_version},
                         restored_from=floor["delivery"]["restored_from"],
                         planId=review["planId"], sceneId=review["sceneId"])
        steps[name] = stage | {"input": load(folder / "input.json"), "model_response": answer["result"]}
    return steps


def references(name):
    folder = SOURCE / name
    data = receipts(folder)
    results = []
    for line in (folder / "events.jsonl").read_text("utf8").splitlines():
        if not line.startswith('{"kind":"tool_result"'):
            continue
        receipt = json.loads(line)["receipt"]
        if receipt.get("tool") == "search_external_cases" and receipt.get("ok"):
            pages = receipt["data"]
            rows = []
            for page in pages["results"]:
                u = urlsplit(page["url"])
                if u.scheme in ("http", "https") and u.hostname and not u.username:
                    rows.append(dict(site=page["site"], title=page["title"], host=u.hostname,
                                     path=u.path, content_status=page["content_status"]))
            results.append(dict(status=pages["status"], results=rows))
    answer = load(folder / "result.json")
    assert data["status"] == "completed" and results
    return data | dict(searches=results, input=load(folder / "input.json"),
                       model_measurements=[m for f in answer["completion"]["analysis"]["findings"]
                                           for m in f["measurements"]], verified_for_design=False)


def export():
    selected = dict(RUNS)
    sequence = [name for name in ("L", "L-continued", "L-retry") if (SOURCE / name / "timing.json").exists()]
    if sequence and load(SOURCE / sequence[-1] / "result.json")["status"] == "completed":
        selected["L"] = sequence
    data = {k: record(k, runs) for k, runs in selected.items()}
    check(data)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    entries = {k + ".json": v for k, v in data.items()}
    entries["followups.json"] = followups(data)
    entries["search.json"] = {k: references(k) for k in ("K", "K2")}
    if sequence and "L" not in data:
        trial = Store(SOURCE / "L/project.sqlite3").read_revision(STUDY, 1)[0]
        entries["gcn-trial.json"] = dict(stages=[receipts(SOURCE / s) for s in sequence],
                                         comparison=trial["comparison"], seed=trial["method"]["seed"],
                                         prediction=trial["method"]["prediction"],
                                         checks=trial["method"]["model_checks"], delivered=False)
    entries["advisory.json"] = load(ACCEPTANCE / "predict.json")
    entries["runs.json"] = [
        {k: v for k, v in receipts(p).items() if k != "events"} | {"input": load(p / "input.json"),
         "seed": load(p / "site.json") if (p / "site.json").exists() else None}
        for p in sorted(SOURCE.iterdir()) if (p / "timing.json").exists()
    ]
    manifest = {"cases": list(data), "sha256": {}}
    with ZipFile(OUT, "w", compression=ZIP_DEFLATED, compresslevel=9) as z:
        for path, value in entries.items():
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf8")
            manifest["sha256"][path] = sha256(raw).hexdigest()
            z.writestr(path, raw)
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
    assert len(read_archive()) == len(selected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true")
    options = parser.parse_args()
    if options.export:
        export()
    else:
        check(read_archive())
