"""Read-only evidence extraction from completed CLI checkpoints. No mock actors or model calls."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from core.workspace import TEMP
from experiments.layout_acceptance import load, require, read_snapshot
from experiments.layout05_evidence import events, verify_live, delta
from experiments.layout05_metrics import qualities
from experiments.layout05_scale import write
from tools.layout_design import Snapshot, project_input, generate
from tools.layout_quality import assess
from tools.layout_journeys import service, recommend, ORDER
from tools.layout_use import room_witnesses
from tools.layout_geometry.audit import fingerprint


def baseline(state):
    snapshot = Snapshot(lambda keys: {k: state[k][:2] for k in keys})
    _, floor, _ = state["floor_layout"]
    request, prepared, _ = project_input(
        snapshot,
        dict(
            project_revision=state["project"][0],
            brief_revision=state["design_brief"][0],
            topology_revision=state["spatial_topology"][0],
        ),
    )
    layout, details = generate(snapshot, request, prepared, dict(strategy="balanced", depth_mm=5000))
    if layout is None:
        return dict(layout=None, details=details)
    types = {v["id"]: v["semantics"]["type"] for v in state["spatial_topology"][1]["instances"]}
    layout, _, moves = room_witnesses(layout, types, True)
    assessment = assess(snapshot, layout, floor["delivery"]["criteria"])
    return dict(
        layout=layout,
        assessment=assessment,
        details=details
        | dict(moved_openings=moves, service=service(layout, assessment, state["project"][1])),
    )


def history(origin, dest):
    costs = []
    with TemporaryDirectory(dir=TEMP) as tmp:
        store = read_snapshot(origin / "project.sqlite3", Path(tmp) / "review.sqlite3")
        active = store.describe(
            ["project", "design_brief", "spatial_topology", "layout_study", "floor_layout", "design_issues"]
        )
        for k, (rev, value, stale) in active.items():
            rows = []
            previous = None
            for n in range(1, rev + 1):
                data, stale, sources = store.read_revision(k, n)
                if k == "layout_study":
                    lineage = (
                        data["brief_revision"],
                        data["topology_revision"],
                        data["site"]["project_revision"],
                    )
                    start = previous[1] if previous and lineage == previous[0] else 0
                    previous = lineage, len(data["alternatives"])
                    for i, a in enumerate(data["alternatives"][start:], start + 1):
                        d = a["details"]
                        costs.append(
                            dict(
                                study=n,
                                candidate=i,
                                sources=lineage,
                                strategy=a["options"]["strategy"],
                                status=d["status"],
                                solve_s=d.get("solve_s", 0),
                                assessment_s=d.get("assessment_s", 0),
                            )
                        )
                rows.append(dict(revision=n, stale=stale, sources=sources, value=data))
            write(dest / (k + ".history.json"), rows)
            if k == "floor_layout":
                validity = [v["stale"] for v in rows]
    return costs, validity


def collect(origin, dest):
    dest.mkdir(parents=True, exist_ok=False)
    ordered = sorted(origin.glob("*.out"), key=lambda f: f.stat().st_mtime_ns)
    runs = {p.stem: events(origin, p.stem) for p in ordered}
    for tag, receipt in runs.items():
        receipt["agent_summary"] = load(origin / (tag + ".out")).get("result")
        measurements = {}
        with (origin / (tag + ".events")).open(encoding="utf8") as stream:
            for line in stream:
                event = json.loads(line)
                if event["kind"] != "tool_result":
                    continue
                item = event["receipt"]
                if item["ok"] and item["tool"] == "measure_floor_layout":
                    measurements[item["call_id"]] = item["data"]
        for call in receipt["calls"]:
            if call["tool"] == "measure_floor_layout" and call["ok"]:
                call["measured"] = measurements[call["call_id"]]
    require(len({a["task_id"] for a in runs.values()}) == 1, "Task switch")
    write(dest / "input.json", load(origin / "input.json"))
    costs, stale = history(origin, dest)
    write(dest / "execution.json", dict(runs=runs, studies=costs, floors_stale=stale))
    previous = None
    last = 0
    for phase in ["design", "revise"]:
        if not (origin / (phase + ".state.json")).exists():
            continue
        folder = dest / phase
        folder.mkdir()
        group = [v for k, v in runs.items() if k.startswith(phase)]
        state = load(origin / (phase + ".state.json"))
        report = verify_live(state, group[-1])
        floor = state["floor_layout"][1]
        project = state["project"][1]
        require(project == load(origin / "input.json")["site"]["project"], "Project changed")
        journey = service(floor, report, project)
        proof = group[-1]["completion"]
        actors = {
            v["role"]
            for run in group
            for v in run["calls"]
            if v["tool"] == "measure_floor_layout" and v.get("assessment_sha256") == fingerprint(report)
        }
        require(actors == {"layout", "lead"}, "Missing remeasurement")
        q = qualities(floor, report, project)
        q.pop("journey")
        study = state["layout_study"][1]
        best, reasons = recommend(study["alternatives"])
        selected = floor["delivery"]["candidate"]
        require(
            fingerprint(journey) == fingerprint(study["alternatives"][selected - 1]["details"]["service"]),
            "Service journeys changed",
        )
        count = state["layout_study"][0]
        timed = [v for v in costs if last < v["study"] <= count]
        q.update(
            case=phase,
            plan_delivery="completed",
            publication=proof,
            selected=selected,
            service=journey,
            service_sha256=fingerprint(journey),
            recommended=best,
            comparison=reasons,
            elapsed_s=sum(a["seconds"] for a in group),
            model_s=sum(a["model_return_s"] for a in group),
            model_calls=sum(a["model_calls"] for a in group),
            model_failures=sum(sum(a["unmetered_failures"].values()) for a in group),
            tokens=sum((Counter(a["usage"]) for a in group), Counter()),
            solve_s=sum(a["solve_s"] for a in timed),
            assessment_s=sum(a["assessment_s"] for a in timed),
        )
        if previous:
            q["delta"] = delta(previous, floor)
            require(stale[0] and not stale[-1], "Stale history mismatch")
        for k, (_, value, _) in state.items():
            write(folder / (("study" if k == "layout_study" else k) + ".json"), value)
        write(folder / "result.json", q)
        write(folder / "assessment.json", report)
        write(folder / "baseline.json", baseline(state))
        previous, last = floor, count
        print(phase, proof["sources"], selected, best, {k: journey[k] for k in ORDER})
