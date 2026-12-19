"""Read back the atlas and compare text, extension spans and columns to final geometry."""

from collections import Counter
from hashlib import sha256
from itertools import combinations, pairwise

import pymupdf as pdf

from experiments.layout14.batch import read, write
from experiments.layout14.draw_dims import measurements, mm

from .analysis import issued
from .plates import TARGET
from .survey import BASE


def verify():
    path = TARGET / "Layout17.pdf"
    output = {"pdf_sha256": sha256(path.read_bytes()).hexdigest(), "sheets": {}}
    records = read(BASE / "labels.json")
    with pdf.open(str(path)) as doc:
        output["pages"] = len(doc)
        dest = BASE / "previews"
        dest.mkdir(exist_ok=True)
        for page in doc:
            page.get_pixmap(matrix=pdf.Matrix(0.45, 0.45)).save(dest / f"{page.number + 1:02}.png")
            if any(
                not page.rect.contains(pdf.Rect(s["bbox"]))
                for b in page.get_text("dict", flags=0)["blocks"]
                for l in b["lines"]
                for s in l["spans"]
            ):
                raise ValueError(f"Overflow page {page.number + 1}")
            if page.get_images():
                raise ValueError("Raster content")
            if not page.get_text().strip() or page.get_pixmap(matrix=pdf.Matrix(0.2, 0.2)).is_monochrome:
                raise ValueError(f"Empty page {page.number + 1}")
        for label, record in records.items():
            plan = issued(label)["plan"]
            data = measurements(plan)
            page = doc[record["page"] - 1]
            boxes = record["labels"]
            text = page.get_text()
            spans = [
                s
                for block in page.get_text("dict", flags=0)["blocks"]
                for line in block.get("lines", [])
                for s in line["spans"]
            ]
            dimensions = Counter()
            for axis in record["chains"].values():
                for k in ("outside", "groups", "axes"):
                    for a, b in pairwise(axis[k]):
                        dimensions[mm(b - a)] += 1
            content = Counter(v["text"].strip() for v in spans)
            if dimensions - content:
                raise ValueError((label, dimensions - content))
            if any(not page.rect.contains(pdf.Rect(v["bbox"])) for v in spans):
                raise ValueError("Overflow " + label)
            assert len(boxes) == len(plan["rooms"])
            count = 0
            for k, v in boxes.items():
                for value in v["lines"]:
                    if "×" in value:
                        assert value == " × ".join(data["room_mm"][k])
                        assert value in text
                        count += 1
                    if value.endswith("m²"):
                        assert value == f"{data['room_usable_m2'][k]:.1f} m²"
            for a, b in combinations(boxes.values(), 2):
                if pdf.Rect(a["box"]).intersects(pdf.Rect(b["box"])):
                    raise ValueError("Label overlap " + label)
            # Native glyph bounding boxes can have extra leading. Test the occupied centre of each run.
            overlaps = []

            def occupied(span):
                rect = pdf.Rect(span["bbox"])
                if rect.width > rect.height:
                    rect.y0 += 0.14 * rect.height
                    rect.y1 -= 0.14 * rect.height
                else:
                    rect.x0 += 0.14 * rect.width
                    rect.x1 -= 0.14 * rect.width
                return rect

            pairs = [(v["text"], occupied(v)) for v in spans if v["text"].strip()]
            for (t, a), (u, b) in combinations(pairs, 2):
                if a.x1 <= b.x0 or a.x0 >= b.x1 or a.y1 <= b.y0 or a.y0 >= b.y1:
                    continue
                if (a & b).get_area() > min(a.get_area(), b.get_area()) * 0.12:
                    overlaps.append([t, u])
            if overlaps:
                raise ValueError((label, overlaps[:8]))
            output["sheets"][label] = {
                "rooms": len(boxes),
                "room_pairs": count,
                "perimeter": sum(dimensions.values()),
                "min_font": round(min(v["size"] for v in boxes.values()), 2),
                "overlaps": len(overlaps),
            }
    write(BASE / "verified.json", output)
    print(
        output["pages"],
        len(output["sheets"]),
        [sum(v[k] for v in output["sheets"].values()) for k in ("rooms", "room_pairs", "perimeter")],
    )


if __name__ == "__main__":
    verify()
