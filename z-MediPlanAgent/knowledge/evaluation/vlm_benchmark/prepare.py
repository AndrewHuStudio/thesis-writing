"""Freeze benchmark inputs from the pinned MediPlan processed builds."""

import argparse
import hashlib
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops

from run import APP, WORK, write_json

PROCESSED = APP / "knowledge/processed"
BUILDS = {
    "rooms": "6dffd82c0b13-1702fb17761e",
    "guide": "814f72e16429-d7278089b70b",
    "standard": "ba095ceb7d07-f7fbf0c6281e",
}
# IDs, categories, document, name, (PDF-page, normalized region) tuples.
SAMPLES = [
    ("R01", "房间详图", "rooms", "单人诊室（独立卫生间）", [(23, (.14, .30, .83, .82))]),
    ("R02", "房间详图", "rooms", "急诊诊室（双入口）", [(25, (.13, .30, .83, .82))]),
    ("R03", "房间详图", "rooms", "儿科诊室（小儿）", [(45, (.13, .30, .83, .82))]),
    ("R04", "房间详图", "rooms", "骨髓移植层流病房", [(65, (.13, .31, .78, .82))]),
    ("R05", "房间详图", "rooms", "心肺复苏室", [(81, (.13, .29, .77, .82))]),
    ("P01", "建筑平面图", "guide", "首层平面", [(124, (.02, .055, .96, .38))]),
    ("P02", "建筑平面图", "guide", "手术单元平面", [(139, (.025, .06, .97, .38))]),
    ("P03", "建筑平面图", "guide", "二层平面，急诊部", [(183, (.03, .061, .97, .39))]),
    ("F01", "功能关系与流线", "guide", "器具准备区域配置树状图", [(100, (.15, .43, .89, .94))]),
    ("F02", "功能关系与流线", "guide", "大型医院急诊科的典型组成部分", [(113, (.04, .16, .37, .39))]),
    ("F03", "功能关系与流线", "rooms", "内镜洗消室洁污流线", [(163, (.12, .30, .79, .82))]),
    ("D01", "建筑设计示意", "guide", "部门分布示意", [(174, (.018, .052, .32, .37))]),
    ("D02", "建筑设计示意", "guide", "诊疗中心轴测图", [(257, (.035, .061, .96, .38))]),
    ("T01", "复杂表格", "rooms", "单人诊室装备清单", [(24, (.20, .354, .83, .602))]),
    ("T02", "复杂表格", "standard", "表 7.2.2 净化用房的分级标准", [(68, (.125, .118, .854, .37))]),
    ("T03", "复杂表格", "standard", "表 6.4.1 医院生活热水用水量定额及续表",
     [(59, (.15, .68, .88, .90)), (60, (.12, .121, .86, .31))]),
    ("M01", "图文混排与密集标注", "rooms", "CT 室", [(154, (.17, .305, .86, .815))]),
    ("M02", "图文混排与密集标注", "rooms", "肛肠科诊室", [(31, (.13, .30, .83, .815))]),
]


def json_lines(path):
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def sources():
    result = {}
    for key, build in BUILDS.items():
        manifest_path = next(PROCESSED.glob(f"metadata/*/*/{build}/manifest.json"))
        rel = manifest_path.parent.relative_to(PROCESSED / "metadata")
        source = json.loads(manifest_path.read_text("utf-8"))["source"]
        pages = {row["page"]: row for row in json_lines(manifest_path.with_name("pages.jsonl"))}
        units = json_lines(PROCESSED / "chunks" / rel / "units.jsonl")
        result[key] = source, pages, units
    return result


def materialize(page_row, ID, page, box):
    record = page_row["evidence"]["page_image"]
    original = PROCESSED / record["path"]
    data = original.read_bytes()
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError(f"Unexpected processed image bytes: {original}")
    location = WORK / "images" / ID
    location.mkdir(parents=True, exist_ok=True)
    archive = location / f"p{page:03d}.png"
    shutil.copyfile(original, archive)
    detail = archive.with_name(f"p{page:03d}-detail.png")
    with Image.open(original) as image:
        region = tuple(round(fraction * image.size[i % 2]) for i, fraction in enumerate(box))
        image.crop(region).save(detail)
    return archive, detail, record


def asset(path, label):
    return {"file": path.relative_to(WORK).as_posix(), "label": label,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def excerpt(units, page, source_key):
    candidates = []
    for unit in units:
        if page not in unit["pages"]:
            continue
        for block in unit["blocks"]:
            evidence = block.get("evidence", {})
            text = " ".join(block.get("text", "").split())
            if evidence.get("page") == page and block["kind"] == "text" and len(text) >= 28:
                if source_key == "standard" and ("定额" not in text and "净化" not in text):
                    continue
                candidates.append((text, evidence.get("bbox")))
    if source_key == "rooms":
        return [(t, b) for t, b in candidates if t.startswith(("说明", "注："))][:1]
    return [(t[:450], b) for t, b in candidates[:2]]


def verify_pdf():
    import pymupdf

    sys.path.insert(0, str(APP))
    from knowledge.ingestion.text.evidence import render

    samples = json.loads((WORK / "samples.json").read_text("utf-8"))
    grouped = defaultdict(list)
    for sample in samples:
        grouped[sample["source_pdf"]].append(sample)
    lookup = sources()
    audit = []
    with TemporaryDirectory(dir=WORK) as temp:
        for filename, group in grouped.items():
            pdf = APP / "knowledge/documents" / filename
            with pdf.open("rb") as stream:
                source_hash = hashlib.file_digest(stream, "sha256").hexdigest()
            if any(row["source_sha256"] != source_hash for row in group):
                raise ValueError(f"Source PDF hash differs: {filename}")
            _, pages, _ = next(row for row in lookup.values() if row[0]["relative_path"] == filename)
            with pymupdf.open(pdf) as document:
                for sample in group:
                    for item in sample["evidence"]:
                        page = item["pdf_page"]
                        dpi = pages[page]["evidence"]["page_image"]["dpi"]
                        target = Path(temp) / f"{sample['id']}-{page}.png"
                        render(document[page - 1], target, dpi)
                        with Image.open(target) as actual, Image.open(WORK / item["original"]) as frozen:
                            match = actual.size == frozen.size and ImageChops.difference(actual, frozen).getbbox() is None
                        audit.append({"sample": sample["id"], "source_pdf": filename, "pdf_page": page,
                                      "dpi": dpi, "source_sha256": source_hash, "identical_pixels": match})
    write_json(WORK / "pdf-audit.json", audit)
    if not all(row["identical_pixels"] for row in audit):
        raise ValueError("Some processed page renders differ from a fresh PDF render")
    print(f"Verified {len(audit)} page images against the source PDFs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-pdf", action="store_true")
    if parser.parse_args().verify_pdf:
        verify_pdf()
        return
    lookup = sources()
    result = []
    for ID, category, key, name, regions in SAMPLES:
        source, pages, units = lookup[key]
        inputs, evidence, context = [], [], []
        is_table = category == "复杂表格"
        for page, box in regions:
            archive, detail, record = materialize(pages[page], ID, page, box)
            if not is_table:
                inputs.append(asset(archive, f"图像：PDF 第 {page} 页全页。"))
            inputs.append(asset(detail, f"图像：PDF 第 {page} 页目标区域局部。"))
            excerpts = excerpt(units, page, key)
            context.extend(f"关联正文（PDF 第 {page} 页）：{text}" for text, _ in excerpts)
            evidence.append({
                "pdf_page": page, "original": archive.relative_to(WORK).as_posix(),
                "processed_image": record["path"], "original_sha256": record["sha256"],
                "crop_normalized": box, "text_excerpt_bboxes": [bbox for _, bbox in excerpts],
            })
        result.append({
            "id": ID, "name": name, "category": category,
            "prompt": "table" if is_table else "drawing",
            "source_pdf": source["relative_path"], "source_sha256": source["sha256"],
            "processed_build": BUILDS[key], "evidence": evidence, "images": inputs,
            "context": "\n".join([f"资料：{Path(source['relative_path']).stem}。",
                                  f"分析对象：{name}。", *context]),
        })
    write_json(WORK / "samples.json", result)


if __name__ == "__main__":
    main()
