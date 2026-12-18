"""Publish auditable inputs, development failures, issued plans and the editable drawings."""

import json
import platform
import re
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from core.workspace import ROOT
from experiments.layout10.cad import library
from experiments.layout14.batch import read

from .audit import BEFORE, QUERIES
from .plates import TARGET
from .survey import BASE


def encoded(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf8")


def files():
    for folder in ["experiments/layout15", "tools/layout15"]:
        for p in sorted((ROOT / folder).glob("*.py")):
            yield "source/" + p.relative_to(ROOT).as_posix(), p
    yield "source/tests/test_layout15.py", ROOT / "tests/test_layout15.py"
    for f in (
        "train.json",
        "test.json",
        "val.json",
        "observations.json",
        "issued.json",
        "benchmark.json",
        "comparisons.json",
        "summary.json",
        "summary.csv",
        "schedules.json",
        "labels.json",
        "verified.json",
        "matrix.json",
        "focused.log",
        "final.log",
    ):
        yield "layout15/" + f, BASE / f
    for folder in ("issued", "runs", "cad", "link-probe"):
        for p in sorted((BASE / folder).iterdir()):
            if p.suffix.lower() in (".json", ".dxf"):
                yield "layout15/" + folder + "/" + p.name, p
    for p in sorted(BASE.glob("previous-*")):
        if not (p / "matrix.json").exists():
            continue
        yield "development/" + p.name + "/matrix.json", p / "matrix.json"
        for row in read(p / "matrix.json"):
            if not row["ok"]:
                yield "development/" + p.name + "/" + row["label"] + ".json", p / (row["label"] + ".json")
    for p in sorted(BASE.glob("*fold.json")):
        yield "development/early/" + p.name, p
    for folder in sorted((BASE / "v2").iterdir()):
        if (folder / "receipt.json").exists():
            for name in ("calls.json", "receipt.json", "evidence.json"):
                yield "layout15/v2/" + folder.name + "/" + name, folder / name
    for q in QUERIES:
        f = BEFORE / (q + "-forum-joint-seam")
        for name in ("r01.json", "result.json", "request.json"):
            yield "baselines/layout14/" + f.name + "/" + name, f / name
    dep = {
        f.relative_to(ROOT).as_posix(): sha256(f.read_bytes()).hexdigest()
        for folder in (
            "tools",
            "core",
            "agents",
            "experiments/layout10",
            "experiments/layout11",
            "experiments/layout12",
            "experiments/layout14",
        )
        for f in sorted((ROOT / folder).rglob("*.py"))
        if "layout15" not in f.parts
    }
    yield "dependencies.json", encoded(dep)
    yield (
        "run.json",
        encoded(
            {
                "python": platform.python_version(),
                "packages": {
                    k: version(k) for k in ("numpy", "shapely", "pymupdf", "networkx", "langgraph", "pytest")
                },
                "ezdxf": library().__version__,
                "seed": None,
                "deterministic": True,
                "model": "scripted V2 regression only",
                "raw_images": "repository annotation corpus (external)",
                "input_hashes": "layout15/observations.json",
                "baseline": "layout14/runs/matrix/*-forum-joint-seam",
                "issued": "layout15/issued.json",
                "early_failures": "layout15/runs and layout15/link-probe",
                "steps": [
                    "python -m experiments.layout15." + s
                    for s in ("survey", "batch", "audit", "live", "cad", "plates", "verify", "archive")
                ],
                "atlas_sha256": sha256((TARGET / "Layout15.pdf").read_bytes()).hexdigest(),
            }
        ),
    )


def publish():
    verified = read(BASE / "verified.json")
    if verified["pdf_sha256"] != sha256((TARGET / "Layout15.pdf").read_bytes()).hexdigest():
        raise ValueError("Review the latest atlas before packaging")
    for name, item in read(BASE / "cad/verified.json").items():
        if sha256((BASE / "cad" / (name + ".dxf")).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("DXF changed " + name)
    result = TARGET / "evidence.zip"
    manifest = {}
    tmp = BASE / "evidence.zip"
    with ZipFile(tmp, "w", ZIP_DEFLATED, compresslevel=6) as z:
        for key, value in files():
            raw = value.read_bytes() if isinstance(value, Path) else value
            if key in manifest:
                raise ValueError("Duplicate " + key)
            if key.endswith((".json", ".log", ".csv")) and re.search(
                rb"(?i)([a-z]:[\\/]|sk-[A-Za-z0-9]{24,}|Bearer [a-z0-9_]{16,})", raw
            ):
                raise ValueError("Local path or credential in " + key)
            manifest[key] = sha256(raw).hexdigest()
            z.writestr(key, raw)
        z.writestr("sha256.json", encoded(manifest))
    with ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise ValueError("CRC")
        for k, h in json.loads(z.read("sha256.json")).items():
            if sha256(z.read(k)).hexdigest() != h:
                raise ValueError(k)
    result.write_bytes(tmp.read_bytes())
    print(len(manifest), result.stat().st_size, sha256(result.read_bytes()).hexdigest())


if __name__ == "__main__":
    publish()
