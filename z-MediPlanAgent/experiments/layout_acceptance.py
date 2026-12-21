"""Summarise the Layout 03-04 CLI thread or independently remeasure its portable snapshots."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from core.store import Store
from core.workspace import TEMP, prepare_workspace
from tools.layout_contract import CURRENT_KEYS, LAYOUT_KEY
from tools.layout_design import Snapshot
from tools.layout_geometry.audit import fingerprint
from tools.layout_quality import measure
from tools.layout_tools import verify_current, verify_issue

RUNS = ("A", "A2", "A3", "B", "B2", "C", "C2")
PHASES = {"initial": "A3", "change": "B2", "feedback": "C2"}


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )


def require(condition, message):
    if not condition:
        raise ValueError(message)


def receipts(root, tag):
    output = load(root / f"{tag}.out")
    costs, models, errors = Counter(), Counter(), Counter()
    calls = []
    successes = Counter()
    for line in (root / f"{tag}.events").read_text(encoding="utf8").splitlines():
        event = json.loads(line)
        if event["kind"] == "model_finished":
            models[event["agent"]] += 1
            costs.update(event["usage"])
        elif event["kind"] == "model_failed":
            errors[event["message"]] += 1
        elif event["kind"] == "tool_result":
            receipt = event["receipt"]
            name = receipt["tool"]
            if receipt["ok"]:
                successes[name] += 1
            if name != "predict_topology_access" and not name.startswith(
                ("publish_", "generate_", "revise_", "measure_", "verify_", "report_", "inspect_layout")
            ):
                continue
            data = receipt.get("data") or {}
            record = {k: receipt.get(k) for k in ("tool", "ok", "elapsed_ms", "call_id")}
            record["role"] = event["agent"]
            if receipt["ok"]:
                if name == "predict_topology_access":
                    for field in (
                        "model",
                        "seed",
                        "checkpoint_sha256",
                        "freeze_run_sha256",
                        "split_sha256",
                        "budget",
                        "input_sha256",
                        "taxonomy_version",
                        "prior_version",
                    ):
                        record[field] = data.get(field)
                for key in ("key", "revision", "study_revision", "assessment_sha256"):
                    if key in data:
                        record[key] = data[key]
            else:
                record["error"] = receipt.get("error", {}).get("code")
            calls.append(record)
    result = {k: output.get(k) for k in ("task_id", "model", "status", "stop_reason", "budget", "trace_url")}
    return result | dict(
        seconds=float((root / f"{tag}.elapsed").read_text()),
        usage=costs,
        calls_by_role=models,
        successful_tools=successes,
        unmetered_failures=errors,
        calls=calls,
        arguments=load(root / f"{tag}.args.json"),
    )


def read_snapshot(source, path):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(path)) as copy:
            db.backup(copy)
            require(copy.execute("pragma integrity_check").fetchall() == [("ok",)], "SQLite integrity")
    return Store(path)


def changes(before, after, key):
    previous, current = ({r["id"]: r for r in value.get(key, [])} for value in (before, after))
    common = previous.keys() & current.keys()
    return dict(
        retained=len(common),
        added=sorted(current.keys() - previous.keys()),
        removed=sorted(previous.keys() - current.keys()),
        modified=sorted(k for k in common if previous[k] != current[k]),
    )


def studies(store, count):
    result = []
    for n in range(1, count + 1):
        study, stale, _ = store.read_revision("layout_study", n)
        row = study["alternatives"][-1]
        entry = dict(
            revision=n,
            candidate=len(study["alternatives"]),
            stale=stale,
            brief=study["brief_revision"],
            topology=study["topology_revision"],
            project=study["site"]["project_revision"],
            options=row["options"],
            decision=row["decision"],
            status=row["details"]["status"],
        )
        if row["assessment"]:
            summary = row["assessment"]["summary"]
            entry.update({k: summary[k] for k in ("eligible", "blocks", "consultations_fit", "seats")})
            entry["assessment_sha256"] = fingerprint(row["assessment"])
            if "parent" in row["options"]:
                parent = study["alternatives"][row["options"]["parent"] - 1]["layout"]
                require(parent["spaces"] == row["layout"]["spaces"], "Local repair changed spaces")
                entry["moved_openings"] = changes(parent, row["layout"], "openings")["modified"]
        else:
            entry["diagnostics"] = row["details"]
        result.append(entry)
    return result


def collect(root, dest, scratch):
    runs = {tag: receipts(root, tag) for tag in RUNS}
    require(len({r["task_id"] for r in runs.values()}) == 1, "Different task IDs")
    total = sum((run["usage"] for run in runs.values()), Counter())
    elapsed = sum(run["seconds"] for run in runs.values())
    save(dest / "site.json", load(root / "site.json"))
    previous, deliveries = {}, []
    for n, (phase, tag) in enumerate(PHASES.items(), 1):
        source = root / phase
        store = read_snapshot(source / "published.sqlite3", scratch / f"{phase}.sqlite3")
        out = dest / phase
        out.mkdir()
        proof = verify_current(store, dict(revision=n))
        completion = load(root / f"{tag}.out")["completion"]
        digest = proof["assessment_sha256"]
        require(
            completion["assessment_sha256"] == digest
            and completion["artifact"]["revision"] == n
            and runs[tag]["status"] == "completed",
            "Completion disagrees with current checks",
        )
        actors = {
            c["role"]
            for c in runs[tag]["calls"]
            if c["tool"] == "measure_floor_layout"
            and c.get("assessment_sha256") == digest
            and c.get("revision") == n
        }
        require(actors == {"lead", "layout"}, "Missing remeasurement receipt")
        for key, (_, value) in store.read([*CURRENT_KEYS, LAYOUT_KEY]).items():
            if key == "project":
                require(value == load(dest / "site.json")["project"], "Project changed")
            else:
                save(out / f"{key}.json", value)
        floor = load(out / "floor_layout.json")
        assessment = load(source / "export/assessment.json")
        require(
            floor == load(source / "export/floor_layout.json") and fingerprint(assessment) == digest,
            "Export disagrees with published source",
        )
        for file in ("plan.svg", "equipment.json"):
            shutil.copyfile(source / "export" / file, out / file)
        if n == 3:
            save(out / "assessment.json", assessment)
            shutil.copyfile(source / "flows/plan.svg", out / "flows.svg")
        stale = [store.read_revision(LAYOUT_KEY, i)[1] for i in range(1, n + 1)]
        require(stale == [True] * (n - 1) + [False], "Unexpected historical validity")
        spaces = [r for r in assessment["audit"]["spaces"] if r["room_id"]]
        deliveries.append(
            proof
            | dict(
                phase=phase,
                study=completion["study"],
                stale=stale,
                warning_count=len(assessment["audit"]["issues"]),
                net_m2=sum(r["area_m2"] for r in spaces),
                max_net_delta_m2=max(abs(r["area_deviation_m2"]) for r in spaces),
                spaces=changes(previous, floor, "spaces"),
                doors=changes(previous, floor, "openings"),
            )
        )
        previous = floor
    journal = store.read(["design_issues"])["design_issues"][1]
    require(journal["issues"], "Expected Layout feedback evidence")
    save(dest / "feedback/design_issues.json", journal)
    for key, revision in (("design_brief", 3), ("spatial_topology", 5), ("design_issues", 1)):
        save(dest / "feedback" / f"{key}-r{revision}.json", store.read_revision(key, revision)[0])
    for item in journal["issues"].values():
        require(item["status"] == "resolved", "Unresolved Layout issue")
        verification = item["verification"]
        refs = {row["key"]: row["revision"] for row in verification["artifact_refs"]}
        active = store.read(list(refs))
        require(all(active[k][0] == v for k, v in refs.items()), "Stale recheck")
        verify_issue(verification | {"issue_id": item["issue_id"]}, active, store.read)
    regression = root / "regression-release"
    save(dest / "regression.json", load(regression / "summary.json"))
    save(dest / "nonplanar.json", load(regression / "change/generation.json"))
    for label in "FGHI":
        shutil.copyfile(regression / label / "plan.svg", dest / f"{label}.svg")
    save(
        dest / "evidence.json",
        dict(
            runs=runs,
            usage=total,
            seconds=elapsed,
            deliveries=deliveries,
            studies=studies(store, deliveries[-1]["study"]["revision"]),
        ),
    )
    print(dict(usage=total, seconds=elapsed))


def verify(dest):
    evidence = load(dest / "evidence.json")
    project = load(dest / "site.json")["project"]
    for row in evidence["deliveries"]:
        phase = dest / row["phase"]
        state = {
            k: (rev, project if k == "project" else load(phase / f"{k}.json"))
            for k, rev in row["sources"].items()
        }
        floor = load(phase / "floor_layout.json")
        snapshot = Snapshot(lambda keys: {k: state[k] for k in keys})
        if floor["delivery"]["method"] == "metric-schematic-1":
            # Read-only archive replay. Project review is external to the original evidence.
            from tools.layout_quality import assess
            reviews = load(Path(__file__).resolve().parents[1] / "../docs/layout/layout05/reviews.json")
            snapshot.rows["project"] = (row["sources"]["project"], project | {
                "reviewed_layout_mappings": [reviews[row["phase"]]]
            })
            bare = {k: v for k, v in floor.items() if k != "delivery"}
            require(fingerprint(bare) == floor["delivery"]["geometry_sha256"], "Changed archived geometry")
            result = assess(snapshot, bare, floor["delivery"]["criteria"])
            print("Current review", row["phase"], result["method"], fingerprint(result), result["summary"]["eligible"])
            require(result["summary"]["eligible"], "New checks reject this archive")
            result = {k: v for k, v in result.items() if k != "method"}
        else:
            result = measure(snapshot, floor)
        digest = fingerprint(result)
        require(digest == row["assessment_sha256"], "Portable snapshot mismatch")
        if (phase / "assessment.json").exists():
            require(digest == fingerprint(load(phase / "assessment.json")), "Exported audit mismatch")
        print(row["phase"], row["sources"], digest, result["summary"]["eligible"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Portable evidence directory")
    parser.add_argument("--collect", type=Path, help="Local CLI archive to summarise into a NEW directory")
    args = parser.parse_args()
    if args.collect:
        prepare_workspace()
        args.directory.mkdir(parents=True, exist_ok=False)
        with TemporaryDirectory(dir=TEMP) as scratch:
            collect(args.collect, args.directory, Path(scratch))
    verify(args.directory)


if __name__ == "__main__":
    main()
