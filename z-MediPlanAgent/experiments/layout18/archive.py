"""Make a checked, local-only archive. Include only whitelisted evidence and source files."""

import json
import platform
import re
import sys
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from core.observability import settings
from experiments.layout10.cad import library
from tools.topology_gcn import FROZEN_RUN, MODEL_DIR

from .batch import BASE, ROOT, TEMP, ARCHIVE, digest, read
from .handoff import build
from .holdout import FREEZE, manifest

OUT = ROOT / "../docs/layout/layout18"
BATCHES = ("baseline", "pilot", "revision", "ablation", "showcase", "holdout", "refine")
SUPPORT = (
    "layout12/survey/plans.json",
    "layout15/observations.json",
    "layout16/cohort.json",
    "layout17/prior.json",
    "layout17/marked.json",
)


def matches(root, rules):
    for rule in rules:
        files = [p for p in root.glob(rule) if p.is_file()]
        if not files:
            raise FileNotFoundError(rule)
        yield from sorted(files)


def files():
    acceptance = [f"{b}/**/*.json" for b in BATCHES]
    acceptance.extend(
        [
            "analysis.json",
            "summary.csv",
            "freeze.json",
            "holdout-sources.json",
            "handoff.json",
            "replay.json",
            "replay-all.json",
            "before-guard.log",
            "regression.log",
            "artwork/*.json",
            "cad/*.dxf",
            "cad/verified.json",
            "research/clinic.json",
            "research/bank_effect.json",
            "research/examples.json",
            "research/notes.md",
            "prediction/**/*.json",
            "prediction/notes.md",
            "v2/*-*/*.json",
            "v2/replay-return.json",
            "v2/initial/*.py",
            "v2/initial/*.md",
            "v2/before_guard/*.py",
            "v2/before_guard/*.md",
        ]
    )
    for path in matches(BASE, acceptance):
        yield "layout18/" + path.relative_to(BASE).as_posix(), path
    for path in matches(BASE.parent, SUPPORT):
        yield "support/" + path.relative_to(BASE.parent).as_posix(), path
    for path in matches(
        ROOT,
        [
            "mediplan.py",
            "requirements*.txt",
            "agents/*.py",
            "core/**/*.py",
            "knowledge/**/*.py",
            "experiments/*.py",
            "tools/**/*.py",
            "tools/layout07/priors.json",
            "experiments/layout*/*.py",
            "prompts/*.md",
            "tests/test_layout18*.py",
            "docs/layout12/priors.json",
        ],
    ):
        yield "src/" + path.relative_to(ROOT).as_posix(), path
    for path in matches(
        MODEL_DIR,
        [
            "requirements-windows-gcn.txt",
            "datasets/taxonomy.json",
            "datasets/splits.json",
            "training/*.py",
            "models/*.py",
            "data_processing/*.py",
            "evaluation/*.py",
            "experiments/phase09-independent/analysis/summary.json",
            "experiments/phase09-independent/frozen/20261207/*.json",
            "experiments/phase09-independent/frozen/20261207/*.pt",
        ],
    ):
        yield "model/" + path.relative_to(MODEL_DIR).as_posix(), path


def environment():
    versions = {}
    for key in (
        "numpy",
        "networkx",
        "shapely",
        "pymupdf",
        "pytest",
        "langgraph",
        "langgraph-checkpoint-sqlite",
        "Pillow",
        "scipy",
        "ortools",
        "langsmith",
    ):
        try:
            versions[key] = metadata.version(key)
        except metadata.PackageNotFoundError:
            pass
    versions["ezdxf"] = library().__version__
    return {
        "base_git": "747d005a9afd799e9e804b2164d9298e9927bad0",
        "sources": "Use src/ snapshots for the working tree, including Layout17 and Layout18.",
        "python": platform.python_version(),
        "os": platform.platform(),
        "packages": versions,
        "hashseed": 0,
        "BLAS_threads": 1,
        "prediction_env": {
            "python": "3.12.7",
            "torch": "2.11.0+cu128",
            "numpy": "2.5.4",
            "device": "cpu",
        },
        "external": {"docs/layout17/evidence.zip": digest(ARCHIVE)},
        "pdf_sha256": digest(OUT / "Layout18.pdf"),
        "run": read(FROZEN_RUN / "freeze.json"),
        "layout17_source": {
            name: digest(ROOT / "tools/layout17" / name)
            for name in ("parts.py", "design.py")
        },
        "map": {
            "src": "z-MediPlanAgent",
            "model": MODEL_DIR.name,
            "support": "z-MediPlanAgent/workspace/acceptance",
            "layout18": "z-MediPlanAgent/workspace/acceptance/layout18",
        },
        "online": "Non-deterministic. Only synthetic inputs, tool events and milestone outputs. No credentials.",
    }


def preflight():
    if manifest() != read(FREEZE):
        raise ValueError("Frozen generation changed")
    for b in BATCHES:
        study = read(BASE / b / "study.json")
        if study["archive_sha256"] != digest(ARCHIVE):
            raise ValueError("Changed historical archive")
    for k, v in read(FROZEN_RUN / "freeze.json")["checkpoints"].items():
        if digest(FROZEN_RUN / f"{k}.pt") != v:
            raise ValueError(k)
    for k in ("verified", "visual"):
        if (
            digest(OUT / "Layout18.pdf")
            != read(BASE / f"artwork/{k}.json")["pdf_sha256"]
        ):
            raise ValueError("Changed drawings")
    for item in read(BASE / "cad/verified.json").values():
        if digest(BASE / "cad" / item["file"]) != item["sha256"]:
            raise ValueError("Changed CAD")
        if digest(BASE / item["source"]["json"]) != item["source"]["sha256"]:
            raise ValueError("Changed geometry")
    if len(read(BASE / "replay-all.json")) != sum(
        len(read(BASE / b / "study.json")["jobs"]) for b in BATCHES
    ):
        raise ValueError("Missing replay receipts")
    if "passed" not in (BASE / "regression.log").read_text("utf-16").splitlines()[-1]:
        raise ValueError("Wait for regression tests")
    build()


def raw(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=1).encode()


def validate(path):
    with ZipFile(path) as z:
        report = json.loads(z.read("sha256.json"))
        if len(z.namelist()) != len(report) + 1:
            raise ValueError("Incomplete digest index")
        for name, target in json.loads(z.read("duplicates.json")).items():
            if name in report or target not in report or "/issued/" not in target:
                raise ValueError("Invalid duplicate " + name)
        for key, expected in report.items():
            if sha256(z.read(key)).hexdigest() != expected:
                raise ValueError(key)
        print(
            "verified", len(report), "members plus index,", path.stat().st_size, "bytes"
        )


def main():
    target = OUT / "evidence.zip"
    if sys.argv[1:] == ["check"]:
        validate(target)
        return
    preflight()
    keys = [
        v.encode()
        for k, v in settings().items()
        if k.endswith("API_KEY") and len(v) >= 8
    ]
    secret = re.compile(rb"(?:sk-|lsv2_pt_)[A-Za-z0-9_\-]{24,}")
    with TemporaryDirectory(dir=TEMP, prefix="layout18-publish-") as temp:
        archive = Path(temp) / target.name
        parts = {}
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=6) as z:

            def add(name, data):
                if name in parts or ".." in name.split("/") or name.startswith("/"):
                    raise ValueError(name)
                if any(s in data for s in keys) or secret.search(data):
                    raise ValueError("Review file for secrets " + name)
                parts[name] = sha256(data).hexdigest()
                z.writestr(name, data)

            add("environment.json", raw(environment()))
            entries = list(files())
            issued = {digest(p): k for k, p in entries if "/issued/" in k}
            duplicates = {}
            for name, path in entries:
                data = path.read_bytes()
                ref = issued.get(sha256(data).hexdigest())
                if ref and "/candidates/" in name:
                    duplicates[name] = ref
                else:
                    add(name, data)
            add("duplicates.json", raw(duplicates))
            z.writestr("sha256.json", raw(parts))
        validate(archive)
        archive.replace(target)


if __name__ == "__main__":
    main()
