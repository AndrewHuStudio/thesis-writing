"""Archive Layout05 CLI receipts and check the measured artifacts, without invoking a model."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from core.workspace import TEMP
from experiments.layout_acceptance import changes, load, read_snapshot, receipts, require, studies
from experiments.layout05_scale import sheet, write
from experiments.layout05_metrics import qualities
from tools.layout_design import Snapshot, polygon
from tools.layout_geometry.audit import fingerprint
from tools.layout_quality import measure


def events(folder, tag):
    timing = load(folder / f"{tag}.time.json")
    # Feed elapsed time into the same receipt reader used for 03–04.
    (folder / f"{tag}.elapsed").write_text(str(timing["seconds"]), encoding="ascii")
    row = receipts(folder, tag)
    readings = timing["completed_model_seconds"]
    require(len(readings) == sum(row["calls_by_role"].values()), f"{tag} missing model timing")
    row["model_return_s"] = sum(readings)
    row["model_calls"] = len(readings)
    row["tool_errors"] = Counter()
    row["predictions"] = []
    row["context_projections"] = 0
    row["completion_checks"] = []
    row["completion"] = load(folder / f"{tag}.out").get("completion")
    for line in (folder / f"{tag}.events").read_text("utf8").splitlines():
        event = json.loads(line)
        if event["kind"] == "completion_checked":
            row["completion_checks"].append(
                {k: event[k] for k in ("agent", "task_type", "verified", "reason") if k in event}
            )
        if event["kind"] == "context_prepared":
            row["context_projections"] += 1
        if event["kind"] == "tool_result":
            result = event["receipt"]
            if not result["ok"]:
                row["tool_errors"][result["error"]["code"]] += 1
            elif result["tool"] == "predict_topology_access":
                row["predictions"].append(result["data"])
    return row


def delta(previous, current):
    spaces = changes(previous, current, "spaces")
    before = {s["id"]: polygon(s) for s in previous["spaces"]}
    after = {s["id"]: polygon(s) for s in current["spaces"]}
    spaces["moved_m2"] = {
        key: round(before[key].symmetric_difference(after[key]).area, 6)
        for key in sorted(before.keys() & after.keys())
        if not before[key].equals(after[key])
    }
    return dict(spaces=spaces, doors=changes(previous, current, "openings"))


def verify_live(state, receipt):
    public = receipt["completion"]
    require(public and receipt["status"] == "completed", "Missing formal completion")
    for k, v in public["sources"].items():
        require(v == state[k][0] and not state[k][2], f"Stale {k}")
    rev, floor, stale = state["floor_layout"]
    require(not stale and public["artifact"]["revision"] == rev, "Stale floor")
    require(
        public["study"]["revision"] == state["layout_study"][0] and not state["layout_study"][2],
        "Stale study",
    )
    binding = floor["delivery"]
    study_revision, study, _ = state["layout_study"]
    require(study_revision == binding["study_revision"], "Stale study binding")
    candidate = study["alternatives"][binding["candidate"] - 1]
    require(
        candidate["layout"] == {k: v for k, v in floor.items() if k != "delivery"},
        "Selected candidate does not match published geometry",
    )
    require(
        fingerprint(candidate["assessment"]) == binding["assessment_sha256"],
        "Selected candidate does not match published assessment",
    )
    snapshot = Snapshot(lambda keys: {k: state[k][:2] for k in keys})
    report = measure(snapshot, floor)
    digest = fingerprint(report)
    require(digest == public["assessment_sha256"], "Completion mismatch")
    return report


def live(folder, dest):
    dest.mkdir(parents=True, exist_ok=False)
    inputs = load(folder / "input.json")
    write(dest / "input.json", inputs)
    ordered = sorted(folder.glob("*.out"), key=lambda f: f.stat().st_mtime_ns)
    runs = {p.stem: events(folder, p.stem) for p in ordered}
    require(len({r["task_id"] for r in runs.values()}) == 1, "Unexpected task switch")
    previous, deliveries = {}, {}
    for phase in ("design", "revise"):
        source = folder / f"{phase}.state.json"
        if not source.exists():
            continue
        state = load(source)
        group = [run for tag, run in runs.items() if tag.startswith(phase)]
        last = group[-1]
        report = verify_live(state, last)
        digest = fingerprint(report)
        actors = {
            c["role"]
            for run in group
            for c in run["calls"]
            if c["tool"] == "measure_floor_layout" and c.get("assessment_sha256") == digest
        }
        require(actors == {"lead", "layout"}, "Missing independent measurement")
        project = state["project"][1]
        require(project == inputs["site"]["project"], "Unexpected site change")
        floor = state["floor_layout"][1]
        q = qualities(floor, report, project)
        q["publication"] = last["completion"]
        q["plan_delivery"] = "completed"
        q["status"] = "published"
        if previous:
            q["delta"] = delta(previous, floor)
        previous = floor
        deliveries[phase] = q
        path = dest / phase
        path.mkdir()
        for key, (_, value, _) in state.items():
            write(path / (key + ".json"), value)
        write(path / "assessment.json", report)
        write(path / "result.json", q)
        sheet(floor, report, project, q, path / "plan.svg")
    with TemporaryDirectory(dir=TEMP) as tmp:
        store = read_snapshot(folder / "project.sqlite3", Path(tmp) / "copy.sqlite3")
        last = store.describe(
            ["project", "design_brief", "spatial_topology", "layout_study", "floor_layout", "design_issues"]
        )
        latest = {k: dict(revision=v, stale=s) for k, (v, _, s) in last.items()}
        study_log = studies(store, last["layout_study"][0])
        floors = [store.read_revision("floor_layout", i)[1] for i in range(1, last["floor_layout"][0] + 1)]
        if len(deliveries) == 2:
            require(floors[0] and not floors[-1], "Previous geometry not invalidated")
        store_timings = {}
        for key in ("layout_study", "design_brief", "spatial_topology", "design_issues"):
            history = []
            for v in range(1, last[key][0] + 1):
                data, stale, _ = store.read_revision(key, v)
                if key == "layout_study":
                    data["alternatives"] = data["alternatives"][-1:]
                    store_timings[v] = data["alternatives"][0]["details"]
                history.append(dict(revision=v, stale=stale, value=data))
            write(dest / (key + ".history.json"), history)
    journal = dict(runs=runs, studies=study_log, latest=latest, floors_stale=floors)
    for entry in study_log:
        current = store_timings[entry["revision"]]
        entry.update({k: current.get(k, 0) for k in ("solve_s", "assessment_s")})
    write(dest / "execution.json", journal)
    return journal, deliveries
