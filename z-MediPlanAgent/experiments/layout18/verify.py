"""Read back the final PDF, measure printed chains, and render every sheet for review."""

from collections import Counter
from hashlib import sha256
from itertools import combinations, pairwise
from pathlib import Path
import shutil
import subprocess

import pymupdf as pdf
import shapely as sh

from experiments.layout14.batch import read, write
from experiments.layout14.draw_dims import measurements, mm

from .drawing import ART, PDF, issued, witness


def required(condition, reason):
    if not condition:
        raise ValueError(reason)


def occupied(span):
    # Ignore extra font leading, following the Layout17 text collision criterion.
    rect = pdf.Rect(span["bbox"])
    if rect.width > rect.height:
        rect.y0 += 0.14 * rect.height
        rect.y1 -= 0.14 * rect.height
    else:
        rect.x0 += 0.14 * rect.width
        rect.x1 -= 0.14 * rect.width
    return rect


def check_page(page, title):
    n = page.number + 1
    required(not page.get_images(), ("Raster content", n))
    spans = [
        s
        for block in page.get_text("dict", flags=0, clip=pdf.INFINITE_RECT())["blocks"]
        for line in block.get("lines", [])
        for s in line["spans"]
        if s["text"].strip()
    ]
    bad = [(s["text"], s["bbox"]) for s in spans if not page.rect.contains(pdf.Rect(s["bbox"]))]
    required(not bad, ("Run outside page", n, bad[:4]))
    # DengXian uses the same glyph for ASCII hyphen and the Unicode hyphen.
    required(title in page.get_text().replace("\u2010", "-"), ("Unmatched title", n, title))
    required(not any("\ufffd" in s["text"] for s in spans), ("Missing glyph", n))
    pairs = [(s["text"], occupied(s)) for s in spans]
    overlaps = []
    for (t, a), (u, b) in combinations(pairs, 2):
        if a.x1 <= b.x0 or a.x0 >= b.x1 or a.y1 <= b.y0 or a.y0 >= b.y1:
            continue
        if (a & b).get_area() > min(a.get_area(), b.get_area()) * 0.12:
            overlaps.append([t, u])
    required(not overlaps, ("Printed text overlap", n, overlaps[:8]))
    required(not page.get_pixmap(matrix=pdf.Matrix(0.2, 0.2)).is_monochrome, ("Blank plate", n))
    return Counter(s["text"].strip() for s in spans)


def check_room_labels(plan, boxes, text):
    data = measurements(plan)
    dimensions = 0
    areas = 0
    for key, label in boxes.items():
        for value in label["lines"]:
            required(value in text, ("Unprinted room label", key, value))
            if "×" in value:
                required(value == " × ".join(data["room_mm"][key]), ("Incorrect dimension", key))
                dimensions += 1
            if value.endswith("m²"):
                required(value == f'{data["room_usable_m2"][key]:.1f} m²', ("Incorrect area", key))
                areas += 1
    for a, b in combinations(boxes.values(), 2):
        required(not pdf.Rect(a["box"]).intersects(pdf.Rect(b["box"])), "Room labels overlap")
    return dict(
        rooms=len(boxes),
        room_pairs=dimensions,
        areas=areas,
        min_font=round(min(b["size"] for b in boxes.values()), 2),
    )


def check_plan(ref, detail, content, text):
    p = issued(ref)["plan"]
    labels = detail["labels"]
    required(set(labels) == {r["id"] for r in p["rooms"]}, ("Unlabelled rooms", ref))
    result = check_room_labels(p, labels, text)
    values = measurements(p)
    dims = Counter()
    for i, (axis, chains) in enumerate(detail["chains"].items()):
        required(chains["outside"] == list(values["bounds_m"][i::2]), ("Outer dimension", ref))
        required(set(chains["axes"]) <= set(values["axes_m"][axis].values()), ("Grid mismatch", ref))
        for k in ("outside", "groups", "axes"):
            for a, b in pairwise(chains[k]):
                dims[mm(b - a)] += 1
    required(not (dims - content), ("Missing perimeter labels", ref, dims - content))
    return dict(result, perimeter=sum(dims.values()), overlaps=0)


def glazing(ref):
    p = issued(ref)["plan"]
    walls = {w["id"]: w for w in p["walls"]}
    avoid = sh.union_all(
        [sh.box(*c["box"]) for c in p["grid"]["columns"]]
        + [sh.LineString(d["segment"]) for d in p["doors"]]
    )
    rooms = {r["id"]: r for r in p["rooms"]}
    mass = sh.union_all([sh.box(*r["box"]) for r in rooms.values()])
    direct = set()
    free = set()
    for window in p["windows"]:
        wall = walls[window["wall"]]
        seg = sh.LineString(window["segment"])
        face = sh.LineString(wall["axis"]).buffer(0.00001)
        room = rooms[window["room"]]
        edge = sh.box(*room["box"]).boundary.buffer(0.00001)
        required(wall["kind"] == "exterior" and face.covers(seg), ("Window off elevation", ref, window))
        required(
            edge.covers(seg) and seg.disjoint(avoid), ("Window in wrong room or obstruction", ref, window)
        )
        if room["kind"] == "consultation":
            direct.add(room["id"])
            x, y, u, v = room["box"]
            cx, cy = seg.centroid.coords[0]
            dx = (1 if cx > (x + u) / 2 else -1) if abs(seg.bounds[0] - seg.bounds[2]) < 0.00001 else 0
            dy = (1 if cy > (y + v) / 2 else -1) if dx == 0 else 0
            if mass.disjoint(sh.LineString([(cx + 0.17 * dx, cy + 0.17 * dy), (cx + 6 * dx, cy + 6 * dy)])):
                free.add(room["id"])
    return dict(
        exterior_windows=len(p["windows"]),
        service_windows=sum(d["kind"] == "window" for d in p["doors"]),
        glazed_consultations=sorted(direct),
        open_consultations=sorted(free),
        consultations=sum(r["kind"] == "consultation" for r in p["rooms"]),
    )


def previews(path, folder):
    dest = folder / "previews"
    dest.mkdir(exist_ok=True)
    runtime = (
        Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin"
    )
    executable = shutil.which("pdftoppm") or runtime / "pdftoppm.exe"
    if Path(executable).exists():
        subprocess.run(
            [executable, "-png", "-scale-to", "1280", str(path), str(dest / "page")],
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return "Poppler"
    with pdf.open(path) as doc:
        for p in doc:
            p.get_pixmap(matrix=pdf.Matrix(0.55, 0.55)).save(dest / f"page-{p.number+1:02d}.png")
    return "MuPDF"


def verify(path=PDF, folder=ART, *, render=True):
    index = read(folder / "drawings.json")
    result = dict(pdf_sha256=sha256(path.read_bytes()).hexdigest(), sheets={}, details=[], sources={})
    for ref, record in index["sources"].items():
        required(record == witness(ref), ("Source geometry changed", ref))
        result["sources"][ref] = glazing(ref)
    with pdf.open(path) as doc:
        result["pages"] = len(doc)
        required(len(doc.get_toc()) == len(doc), "Incomplete bookmarks")
        for page, record in zip(doc, index["pages"], strict=True):
            content = check_page(page, record["title"])
            text = page.get_text()
            refs = record["refs"]
            if "detail" in record:
                required(record["detail"]["page"] == page.number + 1, "Mismatched page")
                result["sheets"][refs[0]] = check_plan(refs[0], record["detail"], content, text)
            if "windows" in record:
                for ref, windows in zip(refs, record["windows"], strict=True):
                    checked = result["sources"][ref]
                    required(
                        sorted(windows["direct"]) == checked["glazed_consultations"], ("Glazing count", ref)
                    )
                    required(windows["open"] == len(checked["open_consultations"]), ("Clear rays", ref))
            if "parts" in record:
                for ref, item in zip(refs, record["parts"], strict=True):
                    labels = check_room_labels(issued(ref)["plan"], item["labels"], text)
                    result["details"].append(dict(labels, page=page.number + 1, ref=ref))
    if render:
        result["rendered"] = previews(path, folder)
    write(folder / "verified.json", result)
    print(
        result["pages"],
        len(result["sheets"]),
        len(result["details"]),
        {
            key: sum(v[key] for v in result["sheets"].values())
            for key in ("rooms", "room_pairs", "perimeter", "areas")
        },
    )


if __name__ == "__main__":
    verify()
