"""Publish the Layout14 atlas and CAD evidence from an explicit local selection manifest."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pymupdf as pdf

from core.workspace import ACCEPTANCE, ROOT

from .cad import publish
from .draw import sheet
from .draw_dims import measurements
from .plate_clash import clash
from .plate_routes import detour, flow, pillar
from .plate_views import detail, pair

HOME = ACCEPTANCE / "layout14"
OUT = HOME / "plates"
DOC = ROOT / "../docs/layout/layout14"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def select(spec):
    """Resolve a JSON record from the evidence tree without inferring an optimum."""
    if isinstance(spec, str):
        spec = {"path": spec}
    path = ACCEPTANCE / spec["path"]
    data = read(path)
    for k in spec.get("keys", []):
        data = data[k]
    if "plan" in data:
        data = data["plan"]
    if not data or not data.get("rooms"):
        raise ValueError(f"No measured plan in {spec}")
    checks = {
        "file": spec["path"],
        "keys": spec.get("keys", []),
        "sha256": digest(path),
        "digest": data.get("digest"),
        "measurements": measurements(data),
    }
    check = path.with_name("check.json")
    if path.name == "r01.json" and check.is_file():
        result = read(check)
        if sorted(result["issues"]) != sorted(data["issues"]):
            raise ValueError(f"Plan issues disagree with recorded review in {check}")
        checks.update(review_passed=result["ok"], review_sha256=digest(check))
    return data, checks


def place(doc, descriptor, jobs):
    row = dict(descriptor)
    view = row.pop("view", "functional")
    selected = row.pop("sources") if view in ("pair", "clash") else [row.pop("source")]
    plans, inputs = zip(*(select(f) for f in selected))
    record = {"view": view, "inputs": inputs, "page": len(doc) + 1, "code": row["code"]}
    if view == "functional":
        record["room_labels"] = [r["id"] for r in plans[0]["rooms"] if r["kind"] != "corridor"]
    if row.pop("cad", False):
        if view != "functional" or len(plans) != 1:
            raise ValueError("Only export individual architectural sheets")
        if not inputs[0].get("review_passed"):
            raise ValueError("Unreviewed or rejected geometry cannot be exported as approved CAD")
        jobs.append((row["code"], selected[0], plans[0]))
    if view == "pair":
        record.update(pair(doc, plans, **row))
    elif view == "clash":
        record.update(clash(doc, plans, **row))
    elif view == "flow":
        report = row.pop("report")
        report_path = ACCEPTANCE / report
        record.update(report=report, **flow(doc, plans[0], read(report_path), report_path, **row))
    elif view in ("detour", "pillar"):
        report, extra = row.pop("report"), row.pop("extra")
        inputs = (ACCEPTANCE / report, ACCEPTANCE / extra)
        record.update(
            report=report,
            report_sha256=digest(inputs[0]),
            extra=extra,
            extra_sha256=digest(inputs[1]),
            **(pillar if view == "pillar" else detour)(doc, plans[0], *map(read, inputs), **row),
        )
    elif view == "detail":
        record.update(detail(doc, plans[0], **row))
    elif view in ("functional", "structural"):
        if view == "structural" and not inputs[0]["measurements"]["columns_m"]:
            raise ValueError("Column plan without columns")
        sheet(doc, plans[0], grid=view == "structural", **row)
    else:
        raise ValueError(f"Unknown sheet type {view}")
    return record


def signature(page):
    preview = page.get_pixmap(matrix=pdf.Matrix(0.625, 0.625))
    return page.get_text(), sha256(preview.samples).hexdigest(), preview


def proof(path, rows, checks, before):
    images = path.parent / path.stem
    images.mkdir(exist_ok=True)
    with pdf.open(path) as doc:
        if len(doc) != len(rows) or len(doc.get_toc()) != len(rows):
            raise ValueError("Wrong page or bookmark count")
        for page, row, record, original in zip(doc, rows, checks, before, strict=True):
            text, code, preview = signature(page)
            info = "".join(text.split())
            if (text, code) != original:
                raise ValueError(f"Font subsetting changed page {record['page']}")
            for phrase in [row["title"], row["note"], "医院首层平面研究", "N", "m"]:
                if "".join(phrase.split()) not in info:
                    raise ValueError(f"Missing label on page {page.number + 1}: {phrase}")
            paths = len(page.get_cdrawings())
            if not paths or page.get_images() or "\ufffd" in text:
                raise ValueError(f"Invalid geometry or label on page {page.number + 1}")
            measured = record["inputs"][0]["measurements"]
            expected = []
            if record["view"] in ("functional", "structural"):
                expected.extend(measured["outside_mm"])
            if record["view"] == "functional":
                labels = Counter("×".join(measured["room_mm"][k]) for k in record["room_labels"])
                printed = Counter(line.replace(" ", "") for line in text.splitlines() if "×" in line)
                if labels - printed:
                    raise ValueError(
                        f"Unprinted clear dimensions on page {page.number + 1}: {labels - printed}"
                    )
            if record["view"] == "structural":
                for axis in ("x", "y"):
                    expected.extend(measured["bays_mm"][axis])
            if record["view"] == "detail":
                expected.extend(measured["room_mm"][record["room"]])
            for route in record.get("routes", []):
                expected.append(f"{route['length_m']:.1f}m")
            if any(value not in info for value in expected):
                raise ValueError(f"Dimension text missing on page {page.number + 1}")
            record.update(preview_sha256=code, vector_paths=paths)
            preview.save(images / f"{page.number + 1:02d}.png")


def build(rows, folder=OUT, *, name="Layout14", output=DOC, cad=True):
    if not rows:
        raise ValueError("Empty drawing selection")
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / (name + ".pdf")
    jobs = []
    with pdf.open() as doc:
        records = [place(doc, row, jobs) for row in rows]
        doc.set_toc([[1, row["code"] + "    " + row["title"], i] for i, row in enumerate(rows, 1)])
        doc.set_metadata(
            {
                "title": "MediPlan 14    /    门诊首层与柱网协调研究",
                "author": "MediPlan",
            }
        )
        before = [signature(p)[:2] for p in doc]
        doc.subset_fonts()
        doc.save(path, garbage=4, deflate=True)
    proof(path, rows, records, before)
    info = {"file": path.name, "sha256": digest(path), "pages": records}
    if cad and jobs:
        info["cad"] = publish(jobs)
    write(folder / (name + ".json"), info)
    if output and path.parent != output:
        output.mkdir(exist_ok=True, parents=True)
        destination = output / path.name
        destination.write_bytes(path.read_bytes())
        if digest(destination) != info["sha256"]:
            raise ValueError("PDF copy changed")
    return info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", default=OUT / "selection.json", type=Path)
    parser.add_argument("--pdf-only", action="store_true")
    args = parser.parse_args()
    info = build(read(args.selection), cad=not args.pdf_only)
    print(info["file"], len(info["pages"]), "pages,", len(info.get("cad", [])), "DXFs")


if __name__ == "__main__":
    main()
