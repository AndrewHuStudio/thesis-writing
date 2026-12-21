"""Build the four books and editable CAD from explicit, immutable experiment selections."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import pymupdf as pdf

from core.workspace import ACCEPTANCE, ROOT

from .cad import package
from .draw import sheet
from .plate_flow import flow, site, split
from .plate_views import comparison, real, zoom

HOME = ACCEPTANCE / "layout12"
OUT = HOME / "plates"
DOC = ROOT / "../docs/layout/layout12"
TITLES = {"Layout12": "医院首层平面设计", "Comparison": "同题对照",
          "RealCases": "真实医院图纸对读", "Circulation": "多入口与室内流线"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve(source):
    """The source path is recorded, never inferred from a report score."""
    path = HOME / source
    if path.is_dir():
        path = path / "r01.json"
    data = read(path)
    if "plan" in data:
        plan, report = data["plan"], data["report"]
    else:
        plan = data
        check = path.with_name("review" + path.name[1:]) if path.stem.startswith("r0") else path.with_name("audit.json")
        report = read(check)
    if not plan:
        raise ValueError(f"No measured geometry in {path}")
    return path, plan, report


def issue(doc, descriptor):
    spec = dict(descriptor)
    code, source = spec.pop("code"), spec.pop("source")
    kind = spec.pop("kind", "sheet")
    path, p, report = resolve(source)
    record = {"code": code, "page": len(doc) + 1, "view": kind, "source": path.relative_to(HOME).as_posix(),
                  "sha256": sha256(path.read_bytes()).hexdigest(), "digest": p["digest"], "passed": report["ok"]}
    if spec.pop("failed", False) == report["ok"]:
        raise ValueError(f"Unexpected review status for {code}")
    if not report["ok"] and (kind != "sheet" or "失败" not in spec["title"]):
        raise ValueError("Unverified geometry must be labelled as a failed case")
    if kind == "sheet":
        sheet(doc, p, code=code, **spec)
    elif kind == "zoom":
        record["bounds"] = zoom(doc, p, code, kind=spec.pop("focus", "lobby"), **spec)
    elif kind == "comparison":
        old = ACCEPTANCE / "layout11" / spec.pop("baseline") / "r01.json"
        base = read(old)
        record.update(baseline=old.relative_to(ACCEPTANCE).as_posix(), old_digest=base["digest"])
        record["points_per_m"] = comparison(doc, base, p, code, **spec)
    elif kind == "real":
        record["real"] = spec["key"]
        real(doc, p, code=code, **spec)
    elif kind in ("site", "flow", "split"):
        fn = {"site": site, "flow": flow, "split": split}[kind]
        record["journey"] = fn(doc, p, report, code, **spec)
    else:
        raise ValueError("Unknown view: " + kind)
    return record


def preview(page):
    pix = page.get_pixmap(matrix=pdf.Matrix(.70, .70))
    return pix, sha256(pix.samples).hexdigest()


def proof(file, records, reference):
    thumbnails = OUT / file.stem
    thumbnails.mkdir(exist_ok=True, parents=True)
    with pdf.open(file) as doc:
        if len(doc) != len(records) or len(doc.get_toc()) != len(records):
            raise ValueError("Page / index mismatch")
        for page, row, before in zip(doc, records, reference, strict=True):
            pix, signature = preview(page)
            text = page.get_text()
            if "医院首层平面研究" not in text or "\ufffd" in text:
                raise ValueError(f"Chinese text did not survive export: {row}")
            if before != (text, signature):
                raise ValueError(f"Font subset changed rendering or extraction: {row}")
            if bool(page.get_images()) != (row["view"] == "real") or not page.get_cdrawings():
                raise ValueError("Page lacks measured vector geometry or has an unexpected raster")
            row.update(preview_sha256=signature, vector_paths=len(page.get_cdrawings()))
            pix.save(thumbnails / f"{page.number + 1:02}.png")
    return {"file": file.name, "sha256": sha256(file.read_bytes()).hexdigest(), "pages": records}


def book(name, catalog, directory=DOC):
    if not catalog:
        raise ValueError("No sheets selected")
    path = directory / f"{name}.pdf"
    directory.mkdir(exist_ok=True, parents=True)
    contents, records = [], []
    with pdf.open() as doc:
        for row in catalog:
            records.append(issue(doc, row))
            label = row.get("title", TITLES[name])
            contents.append([1, row["code"] + "    " + label, len(doc)])
        doc.set_toc(contents)
        doc.set_metadata({"title": "MediPlan 12    /    " + TITLES[name], "author": "MediPlan"})
        reference = [(p.get_text(), preview(p)[1]) for p in doc]
        doc.subset_fonts()
        stage = OUT / f"{name}.pdf"
        doc.save(stage, garbage=4, deflate=True)
    record = proof(stage, records, reference)
    if stage != path:
        path.write_bytes(stage.read_bytes())
        if sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("PDF copy mismatch")
    (OUT / (name + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(path, len(records), "pages", flush=True)
    return record


def drawings(catalog):
    jobs = []
    for row in catalog:
        if row.get("kind", "sheet") != "sheet" or row.get("failed"):
            continue
        path, _plan, report = resolve(row["source"])
        if not report["ok"] or "plan" in read(path):
            raise ValueError(f"Expected a reviewed plan, got {path}")
        jobs.append((row["code"], path))
    records = package(jobs)
    print(len(records), "DXF files,", sum(r["arcs"] for r in records), "arcs", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("volumes", nargs="*", default=[*TITLES, "CAD"])
    parser.add_argument("--selection", default=OUT / "selection.json", type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    selected = read(args.selection)
    for name in args.volumes:
        if name == "CAD":
            drawings(selected["Layout12"])
        else:
            book(name, selected[name])


if __name__ == "__main__":
    main()
