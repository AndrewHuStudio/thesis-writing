"""Auditable external contours. Source lengths are drawing units, never surveyed metres."""

import json
from hashlib import sha256
from math import sqrt

from shapely import LineString, Point, Polygon, box
from shapely.affinity import rotate, translate
from shapely.affinity import scale as stretch
from shapely.ops import nearest_points

from tools.medigraph import DATASETS
from core.workspace import ROOT

# Exterior traces read from the source image reduced to the stated reference width.
# x right / y down. End clinic footprints at the interface with the adjacent building.
OUTLINES = {
    "61": (520, [(3, 79), (517, 76), (517, 323), (437, 323), (437, 399), (155, 399)]),
    "105": (
        520,
        [
            (118, 34),
            (402, 34),
            (402, 267),
            (282, 267),
            (282, 222),
            (254, 222),
            (254, 193),
            (215, 193),
            (215, 222),
            (163, 222),
            (163, 193),
            (118, 193),
        ],
    ),
    "73": (
        660,
        [
            (30, 36),
            (572, 36),
            (572, 291),
            (618, 291),
            (618, 409),
            (563, 409),
            (563, 386),
            (543, 386),
            (543, 405),
            (510, 405),
            (510, 386),
            (487, 386),
            (487, 409),
            (76, 409),
            (76, 386),
            (30, 386),
        ],
    ),
    "18": (
        414,
        [
            (28, 159),
            (123, 159),
            (123, 94),
            (332, 94),
            (332, 86),
            (349, 78),
            (349, 94),
            (367, 94),
            (367, 401),
            (302, 401),
            (302, 409),
            (65, 409),
            (65, 292),
            (28, 292),
        ],
    ),
    "51": (390, [(56, 22), (198, 22), (198, 262), (179, 262), (179, 270), (147, 270), (147, 262), (56, 262)]),
    "21": (
        390,
        [
            (141, 37),
            (307, 37),
            (307, 66),
            (316, 66),
            (316, 93),
            (312, 93),
            (312, 177),
            (328, 177),
            (328, 315),
            (312, 315),
            (312, 427),
            (303, 427),
            (303, 457),
            (141, 457),
            (141, 292),
            (132, 292),
            (132, 206),
            (141, 206),
        ],
    ),
}
IMAGE_HASHES = {
    "61": "931845c8f24a31144ef726502ce9f1dcb8afa8d1bb908fd77bb1ff40d533e422",
    "105": "f4a3848aba8131681ccb550babf4025befae4960561465ee4b7d0339ce9b2f8a",
    "73": "652e65ff86cc58112e9b2abd2d13d3c60e0d24185e0a7b51184c38215124be37",
    "18": "9e614f9e9c7b7d38236c1a16acc3e6e973b2f77952ddca659bcce8c7e207ca53",
    "51": "8363ba40268f77fb99ac8be19660824c1a36695f4d4e8643d635d61fca8343af",
    "21": "0bd74d713bb28a76a7776697c28f2aa420e4f6527c85bc5581ec0bceedf53b30",
}
ENTRANCE_IDS = {
    "61": ("E001",),
    "105": ("E001", "E002"),
    "73": ("E001", "E002"),
    "18": ("E006",),
    "51": ("E001", "E004"),
    "21": ("E003", "E005"),
}


def source(sample):
    """Read only the evidence needed for the exterior, existing court and marked entries."""
    manifest = (DATASETS / "manifest.json").read_bytes()
    desc = next(s for s in json.loads(manifest)["samples"] if s["sample_id"] == sample)
    files = desc["files"]
    hashes = {}
    for key in ("image", "annotation", "note"):
        raw = (ROOT.parent / files[key]["path"]).read_bytes()
        hashes[key] = sha256(raw).hexdigest()
        if hashes[key] != files[key]["sha256"]:
            raise ValueError((sample, key, "source checksum changed"))
        if key == "annotation":
            annotation = json.loads(raw.decode("utf-8-sig"))
    if hashes["image"] != IMAGE_HASHES[sample]:
        raise ValueError((sample, "trace must be verified against the current image"))
    width, points = OUTLINES[sample]
    factor = width / annotation["image"]["width"]
    entries = {r["id"]: r for r in annotation["relations"] if r["type"] == "entrance"}
    selected = []
    for key in ENTRANCE_IDS[sample]:
        record = entries[key]
        selected.append({k: record[k] for k in ("id", "name", "entrance_type", "position_px")})
    courts = []
    if sample == "51":
        court = next(p for p in annotation["spaces"] if p["name"] == "采光天井")
        courts.append(stretch(Polygon(court["polygon_px"]), factor, factor, origin=(0, 0)))
    origin = {
        "sample": sample,
        "hashes": hashes,
        "survey_scale": None,
        "reference_width_px": width,
        "image_to_reference": factor,
        "entries": selected,
        "manifest": sha256(manifest).hexdigest(),
    }
    return Polygon(points), courts, origin


def edge_points(red, rng, count):
    """Draw distinct access anchors on the south and north boundaries, even on irregular sites."""
    x, y, u, v = red.bounds
    ratios = [rng.uniform(0.39, 0.59), rng.uniform(0.16, 0.33), rng.uniform(0.64, 0.82)]
    points = []
    for i, f in enumerate(ratios[:count]):
        a = x + (u - x) * f
        chord = red.intersection(LineString([(a, y - 1), (a, v + 1)]))
        b = chord.bounds[1 if i == 0 else 3]
        points.append([a, b])
    return points


def from_image(sample, target_area, margin, derived, rng):
    face, courts, origin = source(sample)
    factor = sqrt(target_area / face.area)
    k = rng.uniform(0.88, 1.12) if derived else 1
    angle = (90 if sample in ("51", "21") else rng.choice([0, 180])) if derived else 0
    axes = [(-1 if derived else 1) * factor * k, -factor / k]
    origin.update(
        reference_m_per_px=factor,
        axes_m_per_px=axes,
        turn_deg=angle,
        experiment="mirrored and resized" if derived else "uniformly scaled trace",
    )

    def convert(geom):
        return rotate(stretch(geom, *axes, origin=(0, 0)), angle, origin=(0, 0))

    raw = convert(face)
    dx, dy = (margin - value for value in raw.bounds[:2])
    origin["translation_m"] = [dx, dy]

    def mapped(geom):
        return translate(convert(geom), dx, dy)

    build = mapped(face)
    # Preserve the traced face. The offset creates a *hypothetical* red line around it.
    land = build.buffer(margin, join_style="round", quad_segs=5)
    fixed = [("court", mapped(court)) for court in courts]
    if derived:
        points = edge_points(land, rng, 3)
        origin["entries"] = []
    else:
        points = []
        for r in origin["entries"]:
            xy = mapped(Point([v * origin["image_to_reference"] for v in r["position_px"]]))
            anchor = nearest_points(land.exterior, xy)[0]
            r.update(mapped_m=list(xy.coords[0]), projection_m=anchor.distance(xy))
            points.append(list(anchor.coords[0]))
    return land, build, points, fixed, origin


def synthetic(form, w, h, margin, rng):
    """Construct challenge parcels before applying the setback, with reserved land kept separate."""
    land = box(0, 0, w, h)
    fixed = []
    if form == "L":
        land -= box(0.66 * w, 0.57 * h, w, h)
    elif form == "T":
        land -= box(0, 0, 0.17 * w, 0.42 * h)
        land -= box(0.81 * w, 0, w, 0.42 * h)
    elif form == "notch":
        land -= box(0, 0.77 * h, 0.22 * w, h)
    elif form == "skew":
        land = Polygon([(0, 0), (w, 0), (0.86 * w, h), (0.07 * w, h)])
    elif form == "arc":
        land = stretch(Point(w / 2, h / 2).buffer(1, quad_segs=24), w / 2, h / 2)
    elif form == "polygon":
        land = Polygon(
            [
                (0, 0.12 * h),
                (0.18 * w, 0),
                (w, 0),
                (0.89 * w, 0.68 * h),
                (0.73 * w, h),
                (0.22 * w, h),
                (0, 0.76 * h),
            ]
        )
    elif form == "courts":
        fixed = [
            ("court", box(a * w - 4, b * h - 6, a * w + 4, b * h + 6))
            for a, b in ((0.25, 0.72), (0.73, 0.77))
        ]
    elif form == "urban":
        land = Polygon(
            [
                (0, 0),
                (0.65 * w, 0),
                (w, 0.2 * h),
                (0.92 * w, h),
                (0.33 * w, h),
                (0.33 * w, 0.84 * h),
                (0, 0.84 * h),
            ]
        )
        fixed = [
            ("core", box(0.23 * w, 0.55 * h, 0.23 * w + 8, 0.55 * h + 9)),
            ("landscape", Point(0.72 * w, 0.73 * h).buffer(7)),
        ]
    elif form != "rectangle":
        raise ValueError(form)
    envelope = land.buffer(-margin, join_style="mitre")
    return land, envelope, edge_points(land, rng, 3), fixed


def reference_sheet():
    """Pure vector traces and marked entries from six sources, no sampled test parcels."""
    titles = [
        "多摩家庭诊所",
        "宇坂诊所",
        "哈灵顿医院门诊医疗楼",
        "东营市人民医院",
        "塔什库尔干县人民医院",
        "海军总医院外科医疗大楼",
    ]
    ink, blue, green, red, grey = "#1a3542", "#1d5f9c", "#19857e", "#ce5427", "#506575"
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1536" height="1072" viewBox="0 0 1536 1072">',
        "<title>六张医疗平面的外缘与入口</title>",
        '<rect width="1536" height="1072" fill="#faf9f5"/>',
        '<g font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif">',
    ]

    def label(x, y, value, size=20, color=ink, bold=400):
        lines.append(
            f'<text x="{x}" y="{y}" font-weight="{bold}" font-size="{size}" fill="{color}">{value}</text>'
        )

    def dot(x, y, color):
        lines.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="7" fill="{color}" stroke="white" stroke-width="2"/>'
        )

    def divider(y):
        lines.append(f'<path d="M54 {y}H1482" stroke="#b1bdc2"/>')

    label(54, 48, "MEDIPLAN    /    LAYOUT 10    ·    D", 18, green, 700)
    label(54, 108, "六张医疗平面的外缘与入口", 40, ink, 700)
    label(55, 149, "逐图等比缩放，保留原图朝向。图间不比较实际尺寸。", 20, grey)
    for x, text, color in [(952, "公共入口", blue), (1130, "员工入口", red), (1308, "采光天井", green)]:
        if color == green:
            lines.append(f'<rect x="{x - 8}" y="130" width="16" height="16" fill="{color}"/>')
        else:
            dot(x, 138, color)
        label(x + 20, 145, text, 19)
    for i, sample in enumerate(OUTLINES):
        face, courts, origin = source(sample)
        x, y = 54 + (i % 3) * 480, 181 + (i // 3) * 389
        if i % 3 == 0:
            divider(y)
        label(x, y + 41, sample, 21, green, 700)
        label(x + 58, y + 41, titles[i], 22, ink, 700)
        x0, y0, x1, y1 = face.bounds
        size = min(365 / (x1 - x0), 233 / (y1 - y0))

        def fit(a, b, x=x, y=y, size=size, x0=x0, x1=x1, y0=y0, y1=y1):
            return x + 225 + size * (a - (x0 + x1) / 2), y + 192 + size * (b - (y0 + y1) / 2)

        def trace(g, fill, stroke):
            coords = " ".join("{:.2f},{:.2f}".format(*fit(a, b)) for a, b in g.exterior.coords)
            lines.append(f'<polygon points="{coords}" stroke="{stroke}" stroke-width="2.5" fill="{fill}"/>')

        trace(face, "#e6eeee", ink)
        for court in courts:
            trace(court, green, green)
        notes = []
        for k, entry in enumerate(origin["entries"]):
            xy = [v * origin["image_to_reference"] for v in entry["position_px"]]
            dot(*fit(*xy), red if k else blue)
            notes.append(entry["id"] + " " + entry["name"])
        label(x, y + 353, "    /    ".join(notes), 17, grey)
    divider(958)
    label(54, 1004, "图中只保留用于实验的外缘、入口和天井。入口点取自标注，外缘按原图手工描读。", 20)
    label(54, 1040, "样本号对应本地平面清单。实验红线、退界和米制尺度另行构造，未在图中表示。", 18, grey)
    return "\n".join(lines + ["</g></svg>"]) + "\n"
