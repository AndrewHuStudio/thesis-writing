"""Vector plan sheets for Layout12. All positions and scale bars use the issued metric geometry."""

from pathlib import Path

import pymupdf as pdf
from shapely import get_parts
from shapely.geometry import shape

from experiments.layout10.draw import (
    BASE,
    GREY,
    INK,
    PALE,
    SEA,
    VIOLET,
    WIDTH,
    Canvas,
    View,
    hue,
    symbol,
)

from .draw_symbols import (
    ZONES,
    fixture,
    marker,
    obstacle_boxes,
    portals,
    room_label,
    zone,
)

FRAME = (40, 106, 1364, 994)
MOSS = "54826A"


def heading(doc, tag, title, code="", note=""):
    g = Canvas(doc)
    g.text(40, 34, "MEDIPLAN    /    12         " + tag, 14, SEA, True, limit=800)
    g.text(39, 78, title, 33, INK, True, limit=1000)
    g.text(1680, 34, "医院首层平面研究       /       " + f"{g.page.number + 1:02}", 14, GREY, True, 1)
    g.text(1680, 78, code, 28, SEA, True, 1, 600)
    g.line((40, 96), (1680, 96), SEA, 1.4)
    g.line((40, 1050), (1680, 1050), PALE, 1.4)
    g.text(40, 1090, note, 17, INK, True, limit=1180)
    g.text(1680, 1090, "概念研究图    /    未作施工及规范合规判定", 15, GREY, False, 1)
    return g


def north(g, f, x, y):
    dx, dy = (1, 0) if f.turn else (0, -1)
    g.path([(x + 15 * dx, y + 15 * dy), (x - 8 * dx + 7 * dy, y - 8 * dy - 7 * dx),
            (x, y), (x - 8 * dx - 7 * dy, y - 8 * dy + 7 * dx)], INK, 1.1, BASE, True)
    g.path([(x + 15 * dx, y + 15 * dy), (x - 8 * dx + 7 * dy, y - 8 * dy - 7 * dx),
            (x, y)], INK, 1, INK, True)
    g.text(x + 29 * dx, y + 29 * dy + 4, "N", 14, INK, True, .5)


def bar(g, f, x, y, width=180):
    n = next(d for d in (50, 20, 10, 5, 2, 1, .5, .2, .1, .05, .02, .01) if f.s * d < width)
    for i in range(4):
        g.rect(x + n * f.s * i / 4, y - 5, x + n * f.s * (i + 1) / 4, y,
               INK if i % 2 == 0 else BASE, INK, 0.65)
    g.text(x, y - 10, "0", 12, GREY)
    g.text(x + n * f.s, y - 10, f"{n} m", 12, GREY, False, 1)


def scale_for(plan, frame, pad=40, turn=None):
    bounds = shape(plan["solid"]).bounds
    if turn is None:
        turn = bounds[2] - bounds[0] < (bounds[3] - bounds[1]) * .94
    return View(bounds, frame, pad, turn)


def _site_shape(g, f, poly, color, fill, line=.85):
    for ring in (poly["exterior"], *poly.get("holes", [])):
        g.shape.draw_polyline([f(v) for v in (*ring, ring[0])])
    g.shape.finish(fill=hue(fill), color=hue(color), width=line, even_odd=True)


def paint(g, plan, f, *, project=None, names=True, marks=True, areas=False, numbered=True, clip=None, route=None):
    project = project or plan.get("project") or {}
    for item in project.get("fixed_objects", []):
        poly = item["polygon"]
        if item["kind"] == "court" and clip is None:
            x0, y0, x1, y1 = shape(plan["solid"]).bounds
            if all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in poly["exterior"]):
                _site_shape(g, f, poly, MOSS, "D8EBCC")
    for r in plan["rooms"]:
        f.rect(g, r["box"], ZONES[zone(r)])
    for row in plan["furniture"]:
        fixture(g, f, row)
    for p in get_parts(shape(plan["solid"])):
        for ring in (p.exterior, *p.interiors):
            g.shape.draw_polyline([f(t) for t in ring.coords])
        g.shape.finish(fill=hue(INK), color=None, even_odd=True)
    for d in plan["doors"]:
        symbol(g, d, f)
        if d["kind"] == "window":
            g.line(*map(f, d["segment"]), VIOLET, max(2.1, f.s * .12))
    if names:
        obstacles = obstacle_boxes(plan, f, route)
        for r in plan["rooms"]:
            room_label(g, f, r, obstacles[r["id"]], areas, clip)
    if marks:
        for a in portals(plan, project):
            marker(g, f, a, numbered)


def keyplan(g, plan, project, area, entries):
    """North up, with boundary and setback. Plot only witnessed entrances, not estimated walks."""
    site = project["layout_site"]
    poly = site["boundary"]["polygon"]
    xs, ys = zip(*poly["exterior"])
    f = View((min(xs), min(ys), max(xs), max(ys)), area, 8)
    _site_shape(g, f, poly, "BB795D", "FFF5F0", 1.3)
    for r in site["buildable_areas"]:
        _site_shape(g, f, r["polygon"], MOSS, "E2EFE6")
    for r in plan["rooms"]:
        f.rect(g, r["box"], INK, INK, .28)
    for r in project.get("fixed_objects", []):
        _site_shape(g, f, r["polygon"], MOSS, "A6C994" if r["kind"] == "court" else "BFA795")
    at = {a["id"]: a for a in site.get("entrance_anchors", [])}
    for portal in entries:
        if portal.key in at:
            g.dot(f(at[portal.key]["point"]), 4.4, BASE, portal.color)
        g.dot(f(portal.pos), 3.3, portal.color, BASE)
    return f


def legend(g, plan, x, y, bottom):
    used = {zone(r) for r in plan["rooms"]}
    values = [(k, c) for k, c in ZONES.items() if k in used]
    for i, (name, col) in enumerate(values):
        j = y + (i // 2) * min(27, (bottom - y) / ((len(values) + 1) // 2))
        u = x + (i % 2) * 132
        g.rect(u, j - 12, u + 20, j + 1, col, "A9B8B9", .55)
        g.text(u + 29, j, name, 14, INK)


def panel(g, plan, project, f):
    x, right = 1400, 1677
    entries = portals(plan, project)
    g.line((1378, 118), (1378, 1028), PALE, 1)
    g.text(x, 141, "场地与到达", 18, SEA, True)
    if project.get("layout_site"):
        keyplan(g, plan, project, (x, 160, right, 354), entries)
        g.text(x, 379, "总图上北    /    红线、可建区及固定物", 13, GREY, limit=273)
        g.text(x, 403, "空心点为接近点，实心点为建筑外门。", 13, GREY)
    else:
        base = scale_for(plan, (x, 160, right, 354), 10, False)
        for r in plan["rooms"]:
            base.rect(g, r["box"], INK, INK, .3)
        g.text(x, 379, "建筑轮廓    /    上北", 14, GREY)
        g.text(x, 403, "本页未叠加用地边界。", 13, GREY)
    g.line((x, 426), (right, 426), PALE)
    g.text(x, 456, "建筑外门", 18, SEA, True)
    g.text(right, 456, "直接接入", 15, GREY, False, 1)
    gap = min(33, 255 / max(1, len(entries)))
    size = min(15, gap * .64)
    for i, a in enumerate(entries):
        y = 490 + i * gap
        g.text(x, y, a.code + "    " + a.label, size, a.color, True, 0, 139)
        g.text(right, y, a.target, size, INK, False, 1, 128)
    y = min(769, max(623, 500 + len(entries) * gap))
    g.line((x, y), (right, y), PALE)
    g.text(x, y + 32, "功能图例", 18, SEA, True)
    legend(g, plan, x, y + 62, 952)
    kinds = {v["kind"] for v in plan["furniture"]}
    for i, (k, label, col) in enumerate((("information", "导诊台", "B44A35"), ("kiosk", "自助机", "287B74"))):
        if k in kinds:
            a = x + i * 132
            g.rect(a, 965, a + (21 if not i else 10), 974, col)
            g.text(a + 29, 975, label, 14)
    g.line((x, 997), (x + 21, 997), VIOLET, 2)
    g.text(x + 29, 1002, "服务窗口", 14)
    g.line((x + 132, 997), (x + 153, 997), SEA, 1.5)
    g.text(x + 161, 1002, "门扇及开启弧", 14)
    g.text(x, 1027, "设备符号仅表示平面占位。", 13, GREY)
    bar(g, f, 45, 1030)
    north(g, f, 1317, 1021)


def sheet(doc, plan, *, project=None, code="", title="首层平面", note="", tag="建筑平面", areas=True):
    g = heading(doc, tag, title, code, note)
    project = project or plan.get("project") or {}
    f = scale_for(plan, FRAME)
    paint(g, plan, f, project=project, areas=areas)
    panel(g, plan, project, f)
    g.finish()
    return g.page


def render(plan, output_png, *, width=1900, **kwargs):
    """Quick per-iteration proof, with identical linework to the vector sheet."""
    path = Path(output_png)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pdf.open() as doc:
        page = sheet(doc, plan, **kwargs)
        s = width / WIDTH
        page.get_pixmap(matrix=pdf.Matrix(s, s)).save(path)
    return path


def render_pdf(plan, output_pdf, **kwargs):
    path = Path(output_pdf)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pdf.open() as doc:
        sheet(doc, plan, **kwargs)
        doc.subset_fonts()
        doc.save(path, deflate=True, garbage=4)
    return path
