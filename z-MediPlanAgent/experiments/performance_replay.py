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

ARCHIVE = Path(__file__).resolve().parents[1]/"docs/phase1/evidence/phase1.zip"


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
    if generate:
        if revision != 1:
            raise ValueError("Generation replay is for the initial designs")
        options = dict(organization_revision=floor["sources"]["ground_organization"], seed=args["seed"],
                       count=3, decision=study["decision"])
        new = run("study", formal.study, options, read)
        assert fingerprint(new["plans"]) == fingerprint(study["plans"]), "Candidate divergence"
        assert fingerprint(new["comparison"]) == fingerprint(study["comparison"])
    selected = run("select", formal.select, args, read)
    assert fingerprint(selected) == fingerprint(floor)
    run("validate", formal.validate_floor, selected, read)
    for name in ("layout", "lead"):
        metrics = run(name, formal.remeasure, read, selected)
        assert fingerprint(metrics) == args["assessment_sha256"]
    report = run("review", build_report, {"floor_revision": revision}, read)
    run("validate_review", validate, report, read)
    assert fingerprint(report) == fingerprint(data["floor_review_report"][1])
    assert all(r["doorIds"] and r["indoorM"] > 0 for r in report["routes"])
    return dict(case=key, revision=revision, times=times, seconds=round(sum(times.values()), 4),
                assessment=args["assessment_sha256"], geometry=report["planId"], report=fingerprint(report),
                rooms=len(floor["plan"]["rooms"]), doors=len(floor["plan"]["doors"]),
                entries=len(report["entries"]), routes=len(report["routes"]), issues=len(report["issues"]),
                alternatives=len(study["plans"]), mode=study["method"]["mode"], seed=args["seed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("cases", nargs="+", choices=list("ABCDEFGI"))
    parser.add_argument("--revision", type=int, default=1)
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    for case in args.cases:
        print(json.dumps(benchmark(args.original, case, args.revision, args.generate)), flush=True)
