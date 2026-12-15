"""Rebuild existing formal and surveyed inputs without opening prior output geometry."""

from argparse import ArgumentParser
from contextlib import closing
from functools import partial
import csv
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from core.artifacts import validate_value
from core.store import Store
from core.workspace import ACCEPTANCE
from tools.layout_contract import prepare_layout_input
from tools.layout_design import generate
from tools.layout_geometry import render_svg
from tools.layout_geometry.audit import fingerprint
from tools.layout_network.svg import render_network
from tools.layout_network.tool import REBUILD, STUDY
from tools.layout_quality import assess


def get(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8")


def column(path, field):
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig") as stream:
        return {r["id"]: r[field] for r in csv.DictReader(stream) if r.get(field)}


def survey(root, out, normalized):
    data = {
        name: get(root / "blind" / (name + ".json")) for name in ("brief", "topology", "site", "semantics")
    }
    categories = column(root / "audit/evidence-reviewed.csv", "category")
    openings = column(root / "audit/points.csv", "kind")
    start = perf_counter()
    store = Store(out / "survey.sqlite3")
    survey = dict(
        records=data,
        categories=categories,
        opening_kinds=openings,
        scale_verified=not normalized,
        scale_basis=f"{root.name} blind/site.json mm_px={data['site']['mm_px']}, "
        + ("assumed" if normalized else "survey calibration"),
    )
    store.seed({"project": {"measured_program": survey}})
    args = dict(
        expected_revision=0,
        project_revision=1,
        decision="Balanced bank order, fixed shape multiplier",
        shape=1.08,
        reverse=False,
        order="balanced",
    )
    store.publish(
        "rerun",
        key=REBUILD.publishes,
        expected_revision=0,
        request=args,
        produce=partial(REBUILD.run, args),
        validate=partial(validate_value, REBUILD.publishes, STUDY),
        dependencies=STUDY.dependencies,
    )
    result = store.read([REBUILD.publishes])[REBUILD.publishes][1]
    seconds = perf_counter() - start
    (out / "plan.svg").write_text(render_network(data, result), encoding="utf8")
    for name in ("geometry", "generation", "assessment"):
        save(out / (name + ".json"), result[name])
    return dict(
        source=root.name,
        input=result["input_sha256"],
        method=result["generation"]["method"],
        classification_sha256=fingerprint([categories, openings]),
        seconds=seconds,
        **result["assessment"]["summary"],
    )


def formal(row, out):
    path = ACCEPTANCE / row["database"]
    working = out / "snapshot.sqlite3"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as origin:
        with closing(sqlite3.connect(working)) as copy:
            origin.backup(copy)
    store = Store(working)
    request = {k: row[k] for k in ("brief_revision", "topology_revision", "site")}
    handoff = prepare_layout_input(store, request)
    start = perf_counter()
    layout, details = generate(store, request, handoff, {"strategy": "auto"})
    summary = {
        "source": row["case"],
        "input": fingerprint(handoff),
        "status": details["status"],
        "brief_revision": row["brief_revision"],
        "topology_revision": row["topology_revision"],
        "instances": row["instance_count"],
        "seconds": perf_counter() - start,
    }
    save(out / "generation.json", details)
    if layout:
        assessment = assess(store, layout, [])
        save(out / "assessment.json", assessment)
        save(out / "floor_layout.json", layout)
        (out / "plan.svg").write_text(render_svg(layout, assessment["audit"]), encoding="utf8")
        summary.update(assessment["summary"])
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    dest = args.directory
    dest.mkdir(parents=True, exist_ok=False)
    results = []
    for label, source in (
        ("F", "layout02h-f-20261214"),
        ("G", "layout02h-g-20261214"),
        ("H", "layout02h-h-20261214"),
        ("I", "layout02h-i-20261214"),
    ):
        out = dest / label
        out.mkdir()
        result = survey(ACCEPTANCE / source, out, normalized=label == "I")
        results.append(result)
        print(result, flush=True)
        save(dest / "summary.json", results)
    for row in get(ACCEPTANCE / "layout01-20261211/joint-inputs.json"):
        out = dest / row["case"]
        out.mkdir()
        result = formal(row, out)
        results.append(result)
        print(str(result)[:360], flush=True)
        save(dest / "summary.json", results)


if __name__ == "__main__":
    main()
