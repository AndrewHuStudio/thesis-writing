"""Bundle only measured outputs, inputs, source code and offline validation receipts."""

import json
import platform
import re
from hashlib import sha256
from importlib.metadata import version
from zipfile import ZIP_DEFLATED, ZipFile

from core.workspace import ROOT
from experiments.layout10.cad import library
from experiments.layout14.batch import read, write

from .analysis import names
from .blind import verify
from .survey import BASE, DOC


def main():
    verify()
    docs = read(BASE / "verified.json")
    cad = read(BASE / "cad/verified.json")
    assert set(docs["sheets"]) == set(cad) == set(names())
    assert docs["pdf_sha256"] == sha256((DOC / "Layout17.pdf").read_bytes()).hexdigest()
    for key, data in cad.items():
        assert data["sha256"] == sha256((BASE / "cad" / (key + ".dxf")).read_bytes()).hexdigest()
    receipts = sorted((BASE / "v2").glob("*/receipt.json"))
    approved = receipts[-1]
    assert read(approved)["accepted"]
    packages = {
        k: version(k) for k in ("shapely", "networkx", "numpy", "pymupdf", "pytest", "langgraph", "pillow")
    }
    packages["ezdxf"] = library().__version__
    packages["rhino3dm"] = read(BASE / "holdout.json")["version"]
    write(
        BASE / "environment.json",
        {
            "model": "scripted offline",
            "python": platform.python_version(),
            "packages": packages,
            "seed": 0,
            "openblas_threads": 1,
            "hash_seed": 0,
            "pdf_sha256": docs["pdf_sha256"],
            "cohort_sha256": sha256((BASE.parent / "layout16/cohort.json").read_bytes()).hexdigest(),
        },
    )
    members = {}
    for pattern in (
        "*.json",
        "summary.csv",
        "regression.log",
        "cad/*.dxf",
        "cad/verified.json",
        "confirmed/*/*.json",
        "holdout/*/*.json",
        "marked/*/*.json",
        "cross/*/*.json",
        "trial/*/*.json",
        "pass4/*/*.json",
        "probe/*.json",
        "approach/*.json",
        "arrival/*.json",
    ):
        for path in BASE.glob(pattern):
            members["layout17/" + path.relative_to(BASE).as_posix()] = path
    for file in ("receipt.json", "calls.json", "evidence.json"):
        members["layout17/v2/" + file] = approved.parent / file
    for pat in ["tools/layout17/*.py", "experiments/layout17/*.py", "tests/test_layout17*.py"]:
        for p in ROOT.glob(pat):
            if len(p.read_text("utf8").splitlines()) >= 600:
                raise ValueError(p)
            members["src/" + p.relative_to(ROOT).as_posix()] = p
    for key in ["Base", "Small", "Medium", "Large", "Campus", "Regional"]:
        for form in ["cross", "ring"] if key in ("Campus", "Regional") else ["ring"]:
            path = f"{key}-{form}.json"
            members["layout16/issued/" + path] = BASE.parent / "layout16/issued" / path
    members["layout16/cohort.json"] = BASE.parent / "layout16/cohort.json"
    hashes = {}
    target = BASE / "evidence.zip"
    with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=6) as z:
        for key, path in sorted(members.items()):
            data = path.read_bytes()
            if re.search(
                rb"(?i)(?:api_key=|bearer sk-|lsv2_pt_)[a-z0-9_-]{6,}|[a-z]:[/\\]+(?:users|aa2024)", data
            ):
                raise ValueError("Private data in " + key)
            z.writestr(key, data)
            hashes[key] = sha256(data).hexdigest()
        z.writestr("sha256.json", json.dumps(hashes, indent=2))
    with ZipFile(target) as archive:
        assert set(archive.namelist()) == set(hashes) | {"sha256.json"} and not archive.testzip()
        for key, digest in json.loads(archive.read("sha256.json")).items():
            assert sha256(archive.read(key)).hexdigest() == digest
    (DOC / "evidence.zip").write_bytes(target.read_bytes())
    print(len(hashes), target.stat().st_size)


if __name__ == "__main__":
    main()
