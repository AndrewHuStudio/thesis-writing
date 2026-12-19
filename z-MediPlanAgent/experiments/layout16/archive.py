"""Package engineering evidence only. No database, credentials, local paths or source drawings."""

import csv
import json
import platform
import re
from hashlib import sha256
from importlib.metadata import version
from zipfile import ZIP_DEFLATED, ZipFile

from core.workspace import ROOT
from experiments.layout10.cad import library
from experiments.layout14.batch import read, write
from tools.layout15.measure import schedule

from .draw import issued
from .plates import TARGET
from .survey import BASE


def tabulate():
    rows = read(BASE / "table.json")
    pairs = read(BASE / "comparison.json")
    fields = [
        "label",
        "version",
        "load",
        "departments",
        "ground",
        "clinics",
        "count",
        "area_m2",
        "columns",
        "windows",
        "functions",
        "straight",
        "repeat_fraction",
        "outpatient_m",
        "staff_wait",
        "waste_public",
        "service_max_m",
    ]
    extra = [
        "matched_old_m",
        "matched_m",
        "matched_old_main_m",
        "matched_main_m",
        "extra_site_pairs",
        "warnings",
    ]
    with (BASE / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fields + extra)
        writer.writeheader()
        for row in rows:
            if not row["ok"]:
                raise ValueError("Failed candidate " + row["label"])
            comp = pairs[row["label"]]
            matched = comp.get("matched", {})
            writer.writerow(
                {k: row[k] for k in fields}
                | {
                    "matched_old_m": matched.get("linked"),
                    "matched_m": matched.get("updated"),
                    "matched_old_main_m": matched.get("linked_main_only"),
                    "matched_main_m": matched.get("updated_main_only"),
                    "extra_site_pairs": len(comp["exterior"]["overlap"]),
                    "warnings": "|".join(row["warnings"]),
                }
            )
    write(BASE / "schedules.json", {i["label"]: schedule(issued(i["label"])["plan"]) for i in rows})


def main():
    tabulate()
    receipts = sorted((BASE / "v2").glob("*/receipt.json"))
    if not receipts or not read(receipts[-1])["accepted"]:
        raise ValueError("Missing collaboration receipt")
    folders = sorted((BASE / "batches").glob("*/table.json"))
    if not folders:
        raise ValueError("No batch history")
    pdf = TARGET / "Layout16.pdf"
    checks = read(BASE / "verified.json")
    if sha256(pdf.read_bytes()).hexdigest() != checks["pdf_sha256"]:
        raise ValueError("Stale atlas")
    for name, info in read(BASE / "cad/verified.json").items():
        if sha256((BASE / "cad" / (name + ".dxf")).read_bytes()).hexdigest() != info["sha256"]:
            raise ValueError("Stale CAD")
    versions = {k: version(k) for k in ("shapely", "networkx", "numpy", "pymupdf", "pytest", "langgraph")}
    versions["ezdxf"] = library().__version__
    write(
        BASE / "environment.json",
        {
            "model": "offline scripted",
            "python": platform.python_version(),
            "packages": versions,
            "seed": None,
            "threads": 1,
            "atlas": checks["pdf_sha256"],
            "batch": folders[-1].parent.name,
            "receipt": receipts[-1].parent.name,
            "survey": sha256((BASE / "census.json").read_bytes()).hexdigest(),
            "sources": read(BASE / "cohort.json")["inputs"],
        },
    )
    members = {}
    for pattern in [
        "cohort.json",
        "census.json",
        "comparison.json",
        "schedules.json",
        "environment.json",
        "issued/*.json",
        "labels.json",
        "verified.json",
        "summary.csv",
        "table.json",
        "regression.log",
        "cad/*.dxf",
        "cad/verified.json",
        "v2/*/receipt.json",
        "v2/*/calls.json",
        "v2/*/evidence.json",
    ]:
        for file in BASE.glob(pattern):
            members["layout16/" + file.relative_to(BASE).as_posix()] = file
    if (BASE / "Campuscross.json").exists():
        members["layout16/development/porch-before-extra-waste-doors.json"] = BASE / "Campuscross.json"
    for index in folders:
        name = "layout16/batches/" + index.parent.name + "/"
        members[name + "table.json"] = index
        for row in read(index):
            filename = row["label"] + ".json"
            path = next(
                (
                    folder / filename
                    for folder in [index.parent, index.parent / "issued"]
                    if (folder / filename).is_file()
                ),
                None,
            )
            if path is not None and path.read_bytes() != (BASE / "issued" / filename).read_bytes():
                members[name + filename] = path
    for pattern in ("tools/layout16/*.py", "experiments/layout16/*.py", "tests/test_layout16*.py"):
        for f in ROOT.glob(pattern):
            members["src/" + f.relative_to(ROOT).as_posix()] = f
    hashes = {}
    path = BASE / "evidence.zip"
    with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for key, file in sorted(members.items()):
            data = file.read_bytes()
            if re.search(
                rb"(?i)(?:api_key=|bearer sk-|lsv2_pt_)[a-z0-9_-]{6,}|[a-z]:[/\\\\]+(?:users|aa2024)", data
            ):
                raise ValueError("Private data in " + key)
            archive.writestr(key, data)
            hashes[key] = sha256(data).hexdigest()
        archive.writestr("sha256.json", json.dumps(hashes, indent=2))
    with ZipFile(path) as archive:
        checked = json.loads(archive.read("sha256.json"))
        if set(archive.namelist()) != set(checked) | {"sha256.json"} or archive.testzip():
            raise ValueError("Broken evidence")
        for k, v in checked.items():
            if sha256(archive.read(k)).hexdigest() != v:
                raise ValueError(k)
    (TARGET / "evidence.zip").write_bytes(path.read_bytes())
    print(len(hashes), path.stat().st_size)


if __name__ == "__main__":
    main()
