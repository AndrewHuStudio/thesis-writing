"""Paired plates and enlarged fragments, with preserved world scale for controlled comparisons."""

import pymupdf as pdf
from shapely.geometry import shape

from core.workspace import ROOT
from experiments.layout10.draw import GREY, INK, PALE, SEA, View

from .draw import bar, heading, legend, north, paint, scale_for
from .draw_symbols import portals


def aligned_views(plans, frames):
    """Never rotate or rescale one member of an experiment independently."""
    views = [scale_for(plan, frame, pad=38, turn=False) for plan, frame in zip(plans, frames, strict=True)]
    scale = min(f.s for f in views)
    for frame, f in zip(frames, views, strict=True):
        x, y, u, v = frame
        f.x = (x + u) / 2 + (f.x - (x + u) / 2) * scale / f.s
        f.y = (y + v) / 2 + (f.y - (y + v) / 2) * scale / f.s
        f.s = scale
    return views


def color_key(g, x, y):
    for i, (name, col) in enumerate([("公共大厅", "FFD994"), ("候诊", "FCEAC3"), ("服务", "FACFC2"),
                                     ("诊疗", "D8ECE6"), ("医技", "D7E7F9"), ("工作廊", "E9ECF3")]):
        i = x + i * 86
        g.rect(i, y - 12, i + 14, y + 1, col, "CED4D3", .6)
        g.text(i + 20, y, name, 13, GREY)


def caption(g, x, h1, h2):
    g.text(x, 139, h1, 21, SEA, True, limit=778)
    g.line((x, 914), (x + 776, 914), PALE)
    g.text(x, 961, h2, 18, INK, True, limit=778)


def facts(p):
    data = p["metrics"]
    room = f"{data['rooms']} 间实体房"
    wait = f"{sum(r['kind'] == 'hall' for r in p['rooms'])} 处候诊"
    typ = [a.target for a in portals(p) if a.role == "patient"]
    first = "、".join(typ) or "未接入"
    return f"{room}，{wait}。患者首先进入{first}。"


def comparison(doc, older, new, code, *, title, note):
    g = heading(doc, "同题对照    /    两图同向、同比例", title, code, note)
    plans = [older, new]
    frames = [(40, 150, 821, 907), (896, 150, 1677, 907)]
    views = aligned_views(plans, frames)
    for label, x, p, f in zip(["Layout 11", "Layout 12"], (40, 896), plans, views, strict=True):
        caption(g, x, label, facts(p))
        paint(g, p, f, numbered=False)
        north(g, f, x + 747, 1015)
        bar(g, f, x, 1026, 144)
        color_key(g, x + 160, 1026)
    g.line((860, 120), (860, 1030), PALE)
    g.finish()
    return views[0].s


def real(doc, p, key, code, *, title, left, right, note, clip=None, turn=0):
    """Real buildings retain original image coordinates, never fabricated metres."""
    src = next(ROOT.parent.glob("p-*/标注试样/" + key + "_*/*原图*"))
    name = src.stem.split("_")[1]
    g = heading(doc, "真实案例对读    /    不同比例", title, key + "  /  " + code, note)
    caption(g, 40, key + "    " + name + ("（局部）" if clip else ""), left)
    caption(g, 895, "Layout 12    /    " + code, right)
    with pdf.open(src) as image, pdf.open(stream=image.convert_to_pdf(), filetype="pdf") as raster:
        region = raster[0].rect
        if clip:
            pix = pdf.Pixmap(src)
            region = pdf.Rect(clip) * pdf.Matrix(region.width / pix.width, region.height / pix.height)
        g.page.show_pdf_page(pdf.Rect(40, 166, 820, 890), raster, 0, clip=region, rotate=turn)
    f = scale_for(p, (890, 151, 1682, 906), 28, False)
    paint(g, p, f, numbered=False)
    north(g, f, 1641, 1015)
    bar(g, f, 893, 1026, 144)
    color_key(g, 1054, 1026)
    g.text(40, 1024, "图源    /    标注试样原图 " + key + "。实际项目与试验委托的规模和功能不同。", 15, GREY)
    g.line((860, 120), (860, 1029), PALE)
    g.finish()


def focus(plan, kind, width):
    """Keep the selected object whole, subject to the overall building envelope."""
    rows = [r for r in plan["rooms"] if r["kind"] == kind or r["id"] == kind]
    r = max(rows, key=lambda v: v["net"])
    x, y, u, v = r["box"]
    a, b, c, d = shape(plan["solid"]).bounds
    ratio = 1260 / 868
    w = max(width, u - x + 8, (v - y + 8) * ratio)
    w = min(w, max(c - a, (d - b) * ratio) * .90)
    h = w / ratio
    x = min(max(a - 1, (x + u - w) / 2), c + 1 - w) if w <= c - a else (a + c - w) / 2
    y = min(max(b - 1, (y + v - h) / 2), d + 1 - h) if h <= d - b else (b + d - h) / 2
    return r, (x, y, x + w, y + h)


def zoom(doc, p, code, *, kind="lobby", title="", width=33, note=""):
    r, bounds = focus(p, kind, width)
    g = heading(doc, "重点区域    /    上北", title or r["name"] + "及相邻空间", code,
                note or "图中面积按房间净边界计算，门扇开启弧与家具位置来自生成方案。")
    frame = pdf.Rect(40, 118, 1300, 986)
    f = View(bounds, tuple(frame))
    # Crop an embedded vector page. Do not rasterise the zoom or recompute doors.
    with pdf.open() as src:
        from experiments.layout10.draw import Canvas
        drawing = Canvas(src)
        paint(drawing, p, f, areas=True, numbered=True, clip=frame)
        drawing.finish()
        g.page.show_pdf_page(frame, src, 0, clip=frame)
    g.rect(*frame, None, "AAB8BB", .7)
    g.text(1345, 141, "局部索引", 19, SEA, True)
    overview = scale_for(p, (1350, 173, 1677, 403), 12, False)
    for q in p["rooms"]:
        overview.rect(g, q["box"], "B9C6CA", "B9C6CA", .35)
    overview.rect(g, bounds, None, "B44A35", 1.8)
    g.text(1345, 449, "红框标明主图范围。", 14, GREY)
    g.line((1345, 484), (1677, 484), PALE)
    g.text(1345, 525, "功能图例", 19, SEA, True)
    legend(g, p, 1345, 571, 768)
    g.line((1345, 794), (1677, 794), PALE)
    g.text(1345, 840, "局部详读", 19, SEA, True)
    for i, (label, color) in enumerate([("导诊台", "B44A35"), ("自助机", "287B74"), ("服务窗口", "695184")]):
        h = 886 + 38 * i
        g.rect(1345, h - 9, 1366, h - 4 if i == 2 else h + 1, color)
        g.text(1380, h, label, 15)
    bar(g, f, 40, 1030)
    north(g, f, 1252, 1022)
    g.finish()
    return bounds
