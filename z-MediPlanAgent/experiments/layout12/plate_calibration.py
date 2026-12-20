"""Independent, one-axis checks. No recovered dimensions enter the fitted priors or generator."""

import json
from hashlib import sha256
from statistics import mean

import numpy as np
import pymupdf as pdf
from PIL import Image
from shapely import Polygon

from tools.medigraph import DATASETS
from core.workspace import ACCEPTANCE, ROOT
from experiments.layout10.draw import GREY, INK, SEA

from .draw import heading

DATA = DATASETS
OUT = ACCEPTANCE / "layout12/plates/calibration"

# Manual transcription in source-image pixel coordinates before display rotation.
# For 15 only, the dimension strings are provisionally read in millimetres.
READINGS = {
    "15": {"ticks": [700, 792, 883, 974], "x": [2290, 2302], "labels": [0, 8.1, 16.2, 24.3],
               "ruler": [2263, 688, 2403, 988], "room": [1431, 835, 1752, 1047],
               "ids": [f"S{i}" for i in range(208, 216)], "rotation": -90,
               "caption": "原图右侧连续三跨，按 3 × 8100 mm 试读。"},
    "36": {"ticks": [2801, 2877, 3030], "x": [227, 243], "labels": [0, 5, 15],
               "ruler": [203, 2768, 365, 3075], "room": [709, 1272, 1408, 2024],
               "ids": ["S080", "S082"], "rotation": 90,
               "caption": "图示比例尺为 0、5、15 m，标尺沿原图纵向。"},
}


def checked(s, split):
    key = s["sample_id"]
    if key not in split["train"]:
        raise ValueError(f"Not a training sample: {key}")
    for f in s["files"].values():
        if sha256((ROOT.parent / f["path"]).read_bytes()).hexdigest() != f["sha256"]:
            raise ValueError("Input fingerprint mismatch: " + f["path"])
    path = ROOT.parent / s["files"]["image"]["path"]
    ann = json.loads((ROOT.parent / s["files"]["annotation"]["path"]).read_text(encoding="utf-8-sig"))
    info = ann["image"]
    with Image.open(path) as img:
        if info["file"] != path.name or img.size != (info["width"], info["height"]):
            raise ValueError("Annotation and raster differ")
        gray = np.asarray(img.convert("L"))
    for v in ann["spaces"]:
        x, y, u, t = Polygon(v["polygon_px"]).bounds
        if x < 0 or u > gray.shape[1] or y < 0 or t > gray.shape[0]:
            raise ValueError(f"Out-of-image coordinates {key} {v['id']}")
    return path, gray, ann


def measure(gray, ann, spec):
    """Locate dark tick centres inside manually read windows. Labels are not OCR estimates."""
    x0, x1 = spec["x"]
    lines = gray[:, x0:x1].mean(axis=1)
    observed = []
    for t in spec["ticks"]:
        ys = [y for y in range(t - 6, t + 7) if lines[y] < 128]
        if len(ys) < 2 or len(ys) > 10 or ys[-1] - ys[0] + 1 != len(ys):
            raise ValueError(f"Ambiguous tick around row {t}")
        observed.append(mean(ys) + .5)
    labels = spec["labels"]
    run = observed[-1] - observed[0]
    scale = labels[-1] / run
    estimated = [(p - observed[0]) * scale for p in observed]
    errors = [round(v - l, 5) for v, l in zip(estimated, labels, strict=True)]
    if max(map(abs, errors)) > .20:
        raise ValueError("Internal reference failed")
    rows = []
    for rid in spec["ids"]:
        r = next(q for q in ann["spaces"] if q["id"] == rid)
        _x, y, _u, v = Polygon(r["polygon_px"]).bounds
        length = v - y
        # Perturb each reference endpoint by 1 px and each boundary by 3 px independently.
        span = [(length - 6) * labels[-1] / (run + 2), (length + 6) * labels[-1] / (run - 2)]
        rows.append({"id": rid, "name": r["name"], "y_px": [y, v], "length_m": round(length * scale, 4),
                         "sensitivity_m": [round(d, 4) for d in span]})
    return {"source_axis": "y", "ticks_px": observed, "reference_m": labels, "metres_per_px": scale,
                "check_error_m": errors, "objects": rows, "settings": spec}


def plate(doc, key, path, ann, result):
    spec = result["settings"]
    g = heading(doc, "局部标定    /    训练图复读", path.stem.split("_")[1], "原图 " + key,
                "仅估计原图纵向投影。靛色线为已有标注，轮廓可能包含墙线和未分隔区域。")
    g.text(40, 149, "标注与原图对位", 21, SEA, True)
    g.text(1050, 149, "比例依据", 21, SEA, True)
    with pdf.open(path) as image, pdf.open(stream=image.convert_to_pdf(), filetype="pdf") as src:
        page = src[0]
        sx = page.rect.width / ann["image"]["width"]
        sy = page.rect.height / ann["image"]["height"]
        for r in ann["spaces"]:
            if r["id"] in spec["ids"]:
                page.draw_polyline([(x * sx, y * sy) for x, y in r["polygon_px"]], width=.8,
                                   color=(.16, .18, .84), closePath=True, fill=(.32, .32, .92),
                                   fill_opacity=.13)
        for name, dest, turn in [("room", (40, 172, 1001, 987), 0 if key == "15" else 90),
                                 ("ruler", (1050, 172, 1677, 510), spec["rotation"])]:
            clip = pdf.Rect(spec[name]) * pdf.Matrix(sx, sy)
            g.page.show_pdf_page(pdf.Rect(dest), src, 0, clip=clip, rotate=turn)
    g.text(1050, 575, spec["caption"], 18, INK)
    s = result["metres_per_px"]
    g.text(1050, 620, f"换算系数约 {s:.5f} m/px", 18, INK)
    g.text(1050, 655, "刻度中心纵坐标  " + "、".join(str(y) for y in result["ticks_px"]) + " px", 17, GREY)
    g.text(1050, 735, "同轴投影与敏感性范围", 21, SEA, True)
    for i, r in enumerate(result["objects"][:1] if key == "15" else result["objects"]):
        low, high = r["sensitivity_m"]
        label = "S208 至 S215 单间医办" if key == "15" else r["id"] + "  " + r["name"]
        g.text(1050, 787 + 50 * i, f"{label}    {r['length_m']:.2f} m    （{low:.2f}–{high:.2f} m）", 18)
    g.text(1050, 936, "每端刻度扰动 1 px，轮廓边界扰动 3 px。", 17, GREY)
    g.text(1050, 970, "限图上局部量级比较。未标定另一轴，未换算面积。", 17, GREY)
    g.finish()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    split = json.loads((DATA / "splits.json").read_bytes())
    manifest = (DATA / "manifest.json").read_bytes()
    if sha256(manifest).hexdigest() != split["assets_sha256"]["manifest.json"]:
        raise ValueError("Unexpected manifest")
    samples = {s["sample_id"]: s for s in json.loads(manifest)["samples"]}
    out = {}
    with pdf.open() as doc:
        for key in ("15", "36", "75"):
            s = samples[key]
            path, gray, ann = checked(s, split["partitions"])
            result = {"files": s["files"], "image": ann["image"], "objects_count": len(ann["spaces"])}
            if key in READINGS:
                result.update(measure(gray, ann, READINGS[key]))
                plate(doc, key, path, ann, result)
            else:
                result.update(source_axis=None, status="No identified labelled scale")
            out[key] = result
        doc.subset_fonts()
        doc.save(OUT / "checks.pdf", deflate=True, garbage=4)
    with pdf.open(OUT / "checks.pdf") as doc:
        for key, page in zip(READINGS, doc, strict=True):
            page.get_pixmap(matrix=pdf.Matrix(.8, .8)).save(OUT / (key + ".png"))
    (OUT / "measurements.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
