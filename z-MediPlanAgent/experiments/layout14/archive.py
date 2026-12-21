"""Collect immutable inputs and receipts for the Layout14 three-file handoff."""

import json
import platform
import shutil
import subprocess
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .batch import BASE, read

DOC = Path("../docs/layout/layout14")


def accepted_trial():
    for p in sorted((BASE / "agents").glob("*/result.json"), reverse=True):
        result = read(p)
        if result.get("accepted") and not result.get("changed_files"):
            return p.parent.name
    raise ValueError("No accepted scripted handoff")


def collect(agent):
    for folder in ("study", "variety"):
        yield from (BASE / "runs" / folder).rglob("*.json")
        yield from (BASE / "network" / folder).glob("*.json")
    for p in (BASE / "runs").glob("*/summary.json"):
        if p.parent.name not in ("study", "variety"):
            yield p
    for stage in ("p2", "p3"):
        for name in ("Base", "Medium"):
            yield from (BASE / "runs" / stage / (name + "-forum-fixed-seam")).glob("*.json")
    for f in ("analysis", "audit/final", "precedents", "paths", "staff", "plates/cad"):
        yield from (BASE / f).rglob("*.*")
    for filename in ("proof.json", "selection.json", "Layout14.json"):
        yield BASE / "plates" / filename
    for name, checksum in read(BASE / "plates/proof.json")["proofs"].items():
        p = BASE / "plates" / name
        if sha256(p.read_bytes()).hexdigest() != checksum:
            raise ValueError(name)
        yield p
    for folder in (BASE / "agents").iterdir():
        if folder.name == agent or folder.name.endswith(("-impossible", "-missing_geometry")):
            yield from folder.glob("*.json*")
    for log in ("regression.log", "focused.log", "pytest.log"):
        yield BASE / log
    for p in (BASE.parent / "layout12/runs/open").glob("*/r01.json"):
        for name in ("input.json", "request.json", "r01.json", "review01.json"):
            yield p.parent / name
    yield Path("docs/layout12/priors.json")
    for d in ("tools/layout14", "experiments/layout14"):
        yield from Path(d).glob("*.py")
    yield from Path("tests").glob("test_layout14*.py")
    yield Path("tests/test_layout02hg.py")
    yield Path("requirements.txt")


def publish():
    DOC.mkdir(exist_ok=True)
    proof = read(BASE / "plates/proof.json")
    pdf = BASE / "plates/Layout14.pdf"
    if sha256(pdf.read_bytes()).hexdigest() != proof["pdf_sha256"]:
        raise ValueError("Changed PDF")
    agent = accepted_trial()
    files = sorted(set(collect(agent)))
    paths = [x.as_posix() for x in files]
    for row in read(BASE / "plates/selection.json"):
        for source in row.get("sources", [row.get("source")]):
            if source and "workspace/acceptance/" + source not in paths:
                raise FileNotFoundError(source)
    meta = {
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "relative_to": "z-MediPlanAgent",
        "python": platform.python_version(),
        "versions": {
            name: version(name) for name in ("numpy", "networkx", "shapely", "pymupdf", "pillow", "pytest")
        },
        "pdf_sha256": proof["pdf_sha256"],
        "agent": agent,
        "scripted": True,
        "batches": {"study": "compare", "variety": "forms"},
        "exploratory": "Other batch manifests are historical diagnostics. Only the two clash pairs are included in full.",
        "files": {},
    }
    tmp = BASE / "evidence.zip"
    with ZipFile(tmp, "w", compression=ZIP_DEFLATED, compresslevel=6) as z:
        for file in files:
            data = file.read_bytes()
            meta["files"][file.as_posix()] = sha256(data).hexdigest()
            z.writestr(file.as_posix(), data)
        z.writestr("manifest.json", json.dumps(meta, ensure_ascii=False, indent=2))
    with ZipFile(tmp) as z:
        if len(z.namelist()) != len(files) + 1:
            raise ValueError("Duplicate path")
        for path, digest in meta["files"].items():
            if sha256(z.read(path)).hexdigest() != digest:
                raise ValueError(path)
    for p in [pdf, tmp]:
        destination = DOC / p.name
        shutil.copyfile(p, destination)
        if sha256(p.read_bytes()).digest() != sha256(destination.read_bytes()).digest():
            raise ValueError("Copy mismatch")
    print(len(files), "verified objects", tmp.stat().st_size)


if __name__ == "__main__":
    publish()
