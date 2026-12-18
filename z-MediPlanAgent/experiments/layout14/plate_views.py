"""Vector fragments and paired plans. Dimensions remain in world millimetres."""

import pymupdf as pdf

from experiments.layout10.draw import GREY, INK, PALE, SEA, View
from experiments.layout12.draw import bar, legend, north
from experiments.layout12.draw_symbols import ZONES, fixture, zone

from .draw import Board, interior, start
from .draw_dims import GRID_MODES, PIER, axes, dimension, measurements, view_bounds


def bounded_focus(plan, key, width, frame):
    rows = [r for r in plan["rooms"] if r["id"] == key or r["kind"] == key]
    if not rows:
        raise ValueError(f"No detail at {key}")
    r = max(rows, key=lambda v: v["net"])
    x, y, u, v = r["box"]
    a, b, c, d = view_bounds(plan, False)
    ratio = frame.width / frame.height
    w = max(width, u - x + 5, (v - y + 5) * ratio)
    h = w / ratio
    x = (x + u - w) / 2
    y = (y + v - h) / 2
    x = min(max(a - 1, x), c + 1 - w) if w <= c - a else (a + c - w) / 2
    y = min(max(b - 1, y), d + 1 - h) if h <= d - b else (b + d - h) / 2
    return r, (x, y, x + w, y + h)


def room_diagram(g, plan, room, data):
    x, y, u, v = room["clear"]
    f = View((x, y, u, v), (1941, 595, 2194, 849), 6)
    f.rect(g, room["clear"], ZONES[zone(room)], INK, 1.3)
    for row in plan["furniture"]:
        if row["room_id"] == room["id"]:
            fixture(g, f, row)
    for a, b, c, d in data["columns_m"].values():
        if c > x and a < u and b < v and d > y:
            f.rect(g, (max(x, a), max(y, b), min(c, u), min(d, v)), PIER)
    a, b = f((x, v))
    c, d = f((u, y))
    w, h = data["room_mm"][room["id"]]
    for i in [a, c]:
        g.line((i, d + 4), (i, d + 42), GREY, 0.6)
    for j in [b, d]:
        g.line((c + 4, j), (c + 49, j), GREY, 0.6)
    dimension(g, a, c, d + 36, w, False)
    dimension(g, b, d, c + 39, h, True)


def detail(doc, p, *, code, title, focus, width, note, grid=False):
    frame = pdf.Rect(154, 178, 1810, 1282)
    r, bounds = bounded_focus(p, focus, width, frame)
    f = View(bounds, tuple(frame))
    data = measurements(p)
    g = start(doc, title, "局部放大    /    上北", code, note)
    with pdf.open() as fragment:
        source = Board(fragment)
        interior(source, p, f, data, clip=frame, numbered=False)
        source.finish()
        g.page.show_pdf_page(frame, fragment, 0, clip=frame)
    if grid:
        axes(g, f, data, frame, clip=True)
    g.rect(*frame, None, "9AAEB5", 1)
    g.line((1881, 147), (1881, 1403), PALE, 1.3)
    g.text(1923, 184, "局部索引", 22, SEA, True)
    a, b, c, d = view_bounds(p, False)
    x, y, u, v = bounds
    overview = View((min(a, x), min(b, y), max(c, u), max(d, v)), (1925, 210, 2255, 453), 8)
    for room in p["rooms"]:
        overview.rect(g, room["box"], "BECBCD", "BECBCD", 0.3)
    overview.rect(g, bounds, None, PIER, 1.8)
    overview.rect(g, r["box"], PIER)
    g.text(1923, 483, "框线为放大范围，色块为下图房间。", 16, GREY)
    g.line((1923, 511), (2250, 511), PALE)
    g.text(1923, 555, r["name"] + "    /    净尺寸", 21, SEA, True, limit=327)
    room_diagram(g, p, r, data)
    g.text(1923, 941, f"扣柱后面积    {data['room_usable_m2'][r['id']]:.2f} m²", 19, INK, True)
    g.text(1923, 978, "净距为墙内面间距，单位为毫米。", 16, GREY)
    g.text(1923, 1014, "单间小图为室内占位，门见左图。", 16, GREY)
    g.line((1923, 1045), (2250, 1045), PALE)
    g.text(1923, 1085, "功能分区", 21, SEA, True)
    legend(g, p, 1923, 1131, 1314)
    if data["columns_m"]:
        g.rect(1923, 1344, 1939, 1360, PIER)
        g.text(1953, 1359, "柱截面", 16)
    bar(g, f, 1924 if grid else 52, 1409, 210)
    north(g, f, 1832, 1393)
    g.finish()
    return {"bounds_m": bounds, "room": r["id"], "points_per_m": f.s}


def paired_views(plans, frames):
    bounds = [view_bounds(p, False) for p in plans]
    views = [View(b, frame, 30) for b, frame in zip(bounds, frames, strict=True)]
    scale = min(f.s for f in views)
    for f, (a, b, c, d), (x, y, u, v) in zip(views, bounds, frames, strict=True):
        f.s = scale
        f.x = (x + u - scale * (a + c)) / 2
        f.y = (y + v + scale * (b + d)) / 2
    return views


def pair(doc, plans, *, code, title, captions, remarks, note):
    g = start(doc, title, "同题对照    /    上北、同比例", code, note)
    frames = [(45, 224, 1112, 1176), (1192, 224, 2259, 1176)]
    views = paired_views(plans, frames)
    for p, f, frame, caption, remark in zip(plans, views, frames, captions, remarks, strict=True):
        x, _, u, _ = frame
        data = measurements(p)
        g.text(x, 192, caption, 28, SEA, True, limit=814)
        g.text(u, 192, GRID_MODES[data["mode"]], 19, GREY, True, 1)
        interior(g, p, f, data, simple=True, numbered=False)
        g.line((x, 1210), (u, 1210), PALE)
        g.text(x, 1260, remark, 22, INK, True, limit=1056)
        w, h = data["outside_mm"]
        g.text(x, 1310, f"外廓   {w} × {h} mm      /      实体柱   {len(data['columns_m'])} 处", 17, GREY)
        bar(g, f, x, 1396, 162)
        north(g, f, u - 26, 1388)
        for i, key in enumerate(["公共大厅", "诊区候诊", "综合服务", "诊疗", "医技", "内部交通"]):
            at = x + 214 + 121 * i
            g.rect(at, 1373, at + 18, 1390, ZONES[key], "B8C5C6", 0.6)
            g.text(at + 24, 1388, key, 15, GREY)
    g.line((1152, 156), (1152, 1400), PALE, 1.5)
    g.finish()
    return {"points_per_m": views[0].s}
