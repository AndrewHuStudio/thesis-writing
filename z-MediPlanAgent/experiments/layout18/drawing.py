"""Vector plates from issued geometry, with explicit drawing references for replay."""

from functools import lru_cache
from hashlib import sha256
from math import dist

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout10.draw import BASE, FONT, GREY, INK, SEA, Canvas, View, hue
from experiments.layout12.draw import _site_shape
from experiments.layout12.draw_symbols import portals
from experiments.layout14.batch import read, write
from experiments.layout14.draw_dims import measurements
from experiments.layout15.draw import fit_labels, perimeter
from experiments.layout16.draw import base
from experiments.layout17.draw import sidebar
from tools.layout15.measure import extents, schedule

FOLDER = ACCEPTANCE / "layout18"
ART = FOLDER / "artwork"
PDF = ROOT / "../docs/layout/layout18/Layout18.pdf"
CORAL = "B2472D"
LINE = "CEDBDA"
BLUE = "365E95"
WINE = "A53565"
MOSS = "157662"
WIDTH = 2304


def source(ref):
    """A reference names a specific drawing, never the most recently modified file."""
    batch, key = ref.split("/", 1)
    if key.startswith("candidates/"):
        return FOLDER / batch / (key + ".json")
    return FOLDER / batch / "issued" / (key + ".json")


@lru_cache(maxsize=8)
def issued(ref):
    result = read(source(ref))
    if not result["ok"] or not all(result[k]["ok"] for k in ("check", "clearance", "review", "report")):
        raise ValueError(("Cannot issue unchecked geometry", ref))
    return result


def witness(ref):
    path = source(ref)
    return dict(
        json=path.relative_to(FOLDER).as_posix(),
        sha256=sha256(path.read_bytes()).hexdigest(),
        digest=issued(ref)["plan"]["digest"],
    )


def approach(r):
    return next(e["approach"] for e in r["clearance"]["entries"].values() if e["primary"])


def run_length(path):
    return sum(dist(a, b) for a, b in zip(path, path[1:]))


def bound(r, site=False):
    if site:
        x, y = zip(*r["plan"]["project"]["layout_site"]["boundary"]["polygon"]["exterior"])
        return min(x), min(y), max(x), max(y)
    return measurements(r["plan"])["bounds_m"]


def reframe(bounds, panel, scale=None, pad=0):
    """Centre a view at the coarsest common scale for a comparison pair."""
    f = View(bounds, panel, pad)
    if scale is None:
        return f
    if scale > f.s + 1e-5:
        raise ValueError("Insufficient drawing area")
    left, top, right, bottom = panel
    x, y, u, v = bounds
    f.s = scale
    f.x = (left + right - (x + u) * scale) / 2
    f.y = (top + bottom + (y + v) * scale) / 2
    return f


def scalebar(g, f, x, y, width=185):
    d = next(k for k in (100, 50, 20, 10, 5, 2, 1, 0.5) if k * f.s <= width)
    w = d * f.s
    for i in range(4):
        g.rect(x + w * i / 4, y - 6, x + w * (i + 1) / 4, y, INK if i % 2 == 0 else BASE, INK, 0.9)
    g.text(x, y - 13, "0", 16, GREY)
    g.text(x + w, y - 13, f"{d} m", 16, INK, True, 1)


def legend(g, y, keys, x=54, gap=302):
    for j, (color, label) in enumerate(keys):
        a = x + j * gap
        g.line((a, y - 7), (a + 46, y - 7), color, 6)
        g.text(a + 64, y, label, 21, INK, True, limit=gap - 77)


class Board(Canvas):
    def __init__(self, doc, section, title, note, tag="", height=1620, width=WIDTH):
        right = width - 54
        self.page = doc.new_page(width=width, height=height)
        self.shape = self.page.new_shape()
        for key, font in FONT.items():
            self.page.insert_font(fontname=key, fontbuffer=font.buffer)
        self.height = height
        self.rect(54, 31, 76, 51, SEA)
        self.rect(65, 23, 69, 31, SEA)
        self.rect(65, 39, 76, 43, BASE)
        self.text(92, 48, "MEDIPLAN    /    LAYOUT 18", 21, SEA, True)
        self.text(406, 48, section, 20, GREY, True)
        self.text(right - 76, 48, "医院首层设计研究", 18, GREY, anchor=1)
        self.text(right, 51, f"{len(doc):02d}", 31, SEA, True, 1)
        self.text(51, 111, title, 46, INK, True, limit=right - 620)
        self.text(right, 109, tag, 25, SEA, True, 1, 507)
        self.line((54, 138), (right, 138), SEA, 2.0)
        self.line((54, height - 81), (right, height - 81), LINE, 1.6)
        self.text(54, height - 35, note, 21, INK, True, limit=right - 490)
        self.text(right, height - 35, "概念方案    /    未经医疗工艺、结构与合规审查", 17, GREY, anchor=1)


def plan_sheet(doc, ref, section, title, note):
    r = issued(ref)
    p = r["plan"]
    info = measurements(p)
    data = schedule(p)
    x, y, u, v = info["bounds_m"]
    height = max(
        1934
        + 29 * (len(portals(p)) - 6)
        + 30 * len(data["units"])
        + 30 * max(0, len(r["case"]["vertical"]) - 3),
        min(2770, round(1455 * (v - y) / (u - x) + 512)),
    )
    tag = f'首层   /   {len(r["case"]["vertical"]["1"])} 科   /   {r["facts"]["clinic_count"]} 间诊室'
    extra = max(0, min(1030, round((height - 550) * (u - x) / (v - y) - 1455)))
    g = Board(doc, section + "    /    " + ref.split("/")[-1], title, note, tag, height, WIDTH + extra)
    f = View((x, y, u, v), (175, 279, 1630 + extra, height - 233))
    base(g, p, f)
    labels = fit_labels(g, f, p, info, detail=True)
    groups = dict(data["units"])
    for key in ("急诊中心", "医学影像", "住院联系", "检验中心", "后勤运维", "药房"):
        block = [a for a in p["rooms"] if a["group"] == key]
        if block:
            groups[key] = extents(block)
    chains = perimeter(g, f, p, info, groups)
    guide_axes(g, f, chains, info, labels)
    g.finish()
    g.shape = g.page.new_shape()
    sidebar(g, r, f, info, data)
    g.finish()
    if extra:
        # Keep the audited Layout17 sidebar at its original size on wide sheets.
        stream = g.page.get_contents()[-1]
        shift = f"q 1 0 0 1 {extra} 0 cm\n".encode()
        doc.update_stream(stream, shift + doc.xref_stream(stream) + b"\nQ\n")
    return dict(labels=labels, chains=chains, scale=f.s, page=len(doc), **witness(ref))


def guide_axes(g, f, chains, info, labels):
    """Show the projected axes as fine construction lines, stopping at room captions."""
    x, y, u, v = info["bounds_m"]
    a, b = f((x, v))
    c, d = f((u, y))
    for i, key in enumerate(("x", "y")):
        for value in chains[key]["axes"]:
            coord = f((value, value))[i]
            t = (b, a)[i]
            end = (d, c)[i] + 44
            spans = sorted(
                (box[1 - i] - 2, box[3 - i] + 2)
                for label in labels.values()
                if (box := label["box"])[i] - 1 < coord < box[i + 2] + 1
            )
            for low, high in [*spans, (end, end)]:
                if t < low:
                    g.shape.draw_line(
                        (coord, t) if i == 0 else (t, coord), (coord, low) if i == 0 else (low, coord)
                    )
                    g.shape.finish(
                        color=hue("496B77"),
                        width=0.5,
                        stroke_opacity=0.33,
                        dashes="[12 4 2 4] 0",
                        closePath=False,
                    )
                t = max(t, high)


def site_plan(g, r, f, roles=("patient", "emergency"), quiet=False):
    p = r["plan"]
    site = p["project"]["layout_site"]
    _site_shape(g, f, site["boundary"]["polygon"], CORAL, "FCF5F1", 2.2)
    for group in site["buildable_areas"]:
        _site_shape(g, f, group["polygon"], "729A81", "ECF2EA", 1.5)
    base(g, p, f, marks=False, quiet=quiet)
    proposed = set(r["organization"]["proposed"])
    for k, e in r["clearance"]["entries"].items():
        if e["role"] not in roles or k in proposed:
            continue
        if e["role"] == "patient" and not e["primary"]:
            continue
        path = [f(t) for t in e["approach"]]
        color = CORAL if e["primary"] else BLUE
        g.path(path, color, 4.2)
        g.dot(path[0], 8, BASE, color)
        g.dot(path[-1], 5, color)


def publish(doc, records, target=PDF, folder=ART):
    folder.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    pages = [[1, record["title"], i] for i, record in enumerate(records, 1)]
    if len(doc) != len(pages):
        raise ValueError("Plate index mismatch")
    doc.set_metadata({"title": "MediPlan Layout18  /  医院首层的组织与改案", "author": "MediPlan V2"})
    doc.set_toc(pages)
    doc.subset_fonts()
    doc.save(target, garbage=4, deflate=True)
    refs = sorted({ref for record in records for ref in record["refs"]})
    write(folder / "drawings.json", {"pages": records, "sources": {k: witness(k) for k in refs}})
