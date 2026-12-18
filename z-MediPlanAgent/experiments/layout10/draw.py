"""Measured architectural plates. All geometry in the input is east/north in metres."""

import pymupdf as pdf
from shapely import get_parts
from shapely.geometry import shape

from tools.layout10.doors import STAFF
from tools.layout_design import polygon

WIDTH, HEIGHT = 1720, 1120
INK = "172F39"
GREY = "526770"
SEA = "006D68"
RED = "C54A2F"
VIOLET = "695184"
PALE = "E3EBEB"
SAND = "F8F7F2"
BASE = "FFFFFF"
COLORS = {
    "候诊": "FEE0A4",
    "诊疗": "D6EBE9",
    "检查": "DDE8F5",
    "窗口": "F4DAD1",
    "医务": "E6E4F0",
    "辅助": "ECEEE6",
    "交通": "FBFBF6",
}
FONT = {k: pdf.Font(fontfile="C:/Windows/Fonts/" + f) for k, f in [("CN", "Deng.ttf"), ("CB", "Dengb.ttf")]}


def hue(code):
    return tuple(n / 255 for n in bytes.fromhex(code))


class Canvas:
    def __init__(self, doc):
        self.page = doc.new_page(width=WIDTH, height=HEIGHT)
        self.shape = self.page.new_shape()
        for k, f in FONT.items():
            self.page.insert_font(fontname=k, fontbuffer=f.buffer)

    def text(self, x, y, s, size=16, c=INK, bold=False, anchor=0, limit=0):
        k = "CB" if bold else "CN"
        s = str(s)
        w = FONT[k].text_length(s, fontsize=1)
        if limit and size * w > limit:
            size = limit / w
        self.shape.insert_text((x - anchor * w * size, y), s, fontname=k, fontsize=size, color=hue(c))

    def line(self, p, q, c=INK, t=1):
        self.shape.draw_line(p, q)
        self.shape.finish(color=hue(c), width=t, closePath=False)

    def path(self, points, c=INK, t=1, fill=None, closed=False):
        self.shape.draw_polyline(points)
        self.shape.finish(
            color=hue(c) if c else None,
            width=t,
            fill=hue(fill) if fill else None,
            closePath=closed,
            lineJoin=1,
        )

    def rect(self, a, b, x, y, fill, c=None, t=1):
        self.shape.draw_rect(pdf.Rect(a, b, x, y))
        self.shape.finish(fill=hue(fill) if fill else None, color=hue(c) if c else None, width=t)

    def dot(self, p, r, color, edge=None):
        self.shape.draw_circle(p, r)
        self.shape.finish(fill=hue(color), color=hue(edge) if edge else None, width=0.8)

    def finish(self):
        self.shape.commit()


def header(g, tag, title, sub, code):
    g.rect(0, 0, WIDTH, 7, SEA)
    g.text(48, 43, "MEDIPLAN     /     LAYOUT  10       •       " + tag, 17, SEA, True)
    g.text(46, 95, title, 40, INK, True, limit=1260)
    g.text(48, 131, sub, 18, GREY, limit=1320)
    g.text(1670, 87, code, 39, SEA, True, 1, 265)
    g.text(1670, 130, f"研究图     /     {g.page.number + 1:02d}", 17, GREY, False, 1)
    g.line((48, 151), (1672, 151), PALE, 1.5)
    g.line((48, 1054), (1672, 1054), PALE, 1.5)
    g.text(48, 1091, "单层概念设计     /     尺寸以米计     /     不作为施工、消防或无障碍合规依据", 16, GREY)
    g.text(1672, 1091, "MEDIPLAN     +     2026.12", 16, SEA, True, 1)


class View:
    def __init__(self, bounds, area, pad=0, turn=False):
        x, y, u, v = bounds
        self.turn = turn
        if turn:
            x, y, u, v = y, -u, v, -x
        i, j, k, l = area
        self.s = min((k - i - 2 * pad) / (u - x), (l - j - 2 * pad) / (v - y))
        self.x = (i + k - self.s * (x + u)) / 2
        self.y = (j + l + self.s * (y + v)) / 2

    def __call__(self, p):
        if self.turn:
            p = (p[1], -p[0])
        return self.x + p[0] * self.s, self.y - p[1] * self.s

    def rect(self, g, b, fill, c=None, t=1):
        x, y, u, v = b
        i, j = self((x, v))
        k, l = self((u, y))
        g.rect(min(i, k), min(j, l), max(i, k), max(j, l), fill, c, t)


def label(r):
    kind = r["kind"]
    if kind == "hall":
        return "候诊"
    if kind in ("registration", "pharmacy", "pharmacy_counter"):
        return "窗口"
    if kind in STAFF:
        return "医务"
    if kind in ("examination", "imaging", "laboratory"):
        return "检查"
    if kind in ("consultation", "treatment", "nurse_station", "observation"):
        return "诊疗"
    if kind == "corridor":
        return "交通"
    return "辅助"


def symbol(g, d, f):
    s = f.s
    w = max(0.6, s * 0.042)
    for pts in d["frame"]:
        g.path([f(q) for q in pts], INK, 0.4, INK, True)
    for leaf in d["leaves"]:
        a, b = f(leaf["hinge"]), f(leaf["tip"])
        g.line(a, b, SEA, w)
        g.dot(a, max(w * 0.8, 0.7), SEA)
        g.path([f(q) for q in leaf["arc"]], SEA, max(w * 0.43, 0.46))
    if d["kind"] == "window":
        a, b = map(f, d["segment"])
        g.line(a, b, VIOLET, w * 2)
    for panel in d["sliders"]:
        a, b = map(f, panel["travel"])
        g.line(a, b, SEA, w * 0.48)
        p, q = map(f, panel["panel"])
        g.line(p, q, SEA, w * 1.5)
        dx, dy = (q[0] - p[0]) * 0.25, (q[1] - p[1]) * 0.25
        g.path(
            [
                (q[0] - dx + dy * 0.57, q[1] - dy - dx * 0.57),
                q,
                (q[0] - dx - dy * 0.57, q[1] - dy + dx * 0.57),
            ],
            SEA,
            w * 0.7,
        )
    if d["kind"] == "automatic":
        a, b = map(f, d["segment"])
        g.dot(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), max(1.4, w * 1.5), RED)


def bars(g, f, x, y):
    n = next(d for d in [10, 5, 2, 1, 0.5] if f.s * d < 242)
    for i in range(4):
        g.rect(
            x + n * f.s * i / 4, y - 5, x + n * f.s * (i + 1) / 4, y, INK if i % 2 == 0 else BASE, INK, 0.65
        )
    g.text(x, y - 11, "0", 12, GREY)
    g.text(x + n * f.s, y - 11, f"{n} m", 12, GREY, False, 1)


def furniture(g, f, fixture):
    b = fixture["box"]
    x, y, u, v = b
    shade = "FDFCF9"
    edge = "889998"
    item = fixture["kind"]
    f.rect(g, b, shade, edge, max(0.38, f.s * 0.018))
    if item in ("desk", "equipment", "cabinet"):
        g.line(f((x, y)), f((u, v)), edge, 0.4)
    elif item in ("seat", "chair"):
        g.line(f((x + 0.04, y + 0.08)), f((u - 0.04, y + 0.08)), edge, 0.65)


def plan_view(g, plan, area, text=True, marks=True, extra=False):
    solid = shape(plan["solid"])
    x0, y0, x1, y1 = solid.bounds
    f = View(solid.bounds, area, 20, turn=(x1 - x0) < 0.87 * (y1 - y0))
    for r in plan["rooms"]:
        f.rect(g, r["box"], COLORS[label(r)])
    for fixture in plan["furniture"]:
        furniture(g, f, fixture)
    for poly in get_parts(solid):
        for ring in (poly.exterior, *poly.interiors):
            g.shape.draw_polyline([f(p) for p in ring.coords])
        g.shape.finish(fill=hue(INK), color=None, even_odd=True)
    for d in plan["doors"]:
        symbol(g, d, f)
    for d in plan["doors"]:
        if not marks or not d["id"].startswith("E-"):
            continue
        x, y = f([sum(q) / 2 for q in zip(*d["segment"])])
        col = {"patient": RED, "staff": "3368AA", "logistics": VIOLET}[d["role"]]
        wall = next(w for w in plan["walls"] if w["id"] == d["wall_id"])
        dx, dy = wall["normal"]
        if f.turn:
            dx, dy = dy, -dx
        dy = -dy
        g.path(
            [
                (x - 2 * dx, y - 2 * dy),
                (x - 15 * dx + dy * 6, y - 15 * dy - dx * 6),
                (x - 15 * dx - dy * 6, y - 15 * dy + dx * 6),
            ],
            col,
            0.8,
            col,
            True,
        )
    if text:
        for r in plan["rooms"]:
            x, y, u, v = r["box"]
            span, rise = (v - y, u - x) if f.turn else (u - x, v - y)
            if r["kind"] == "corridor" and (rise > span or span * f.s < 64):
                continue
            a, b = f(((x + u) * 0.5, (y + v) * 0.5))
            if r.get("through"):
                if span > rise:
                    b -= rise * f.s * 0.25
                else:
                    a -= span * f.s * 0.25
            name = r["name"]
            if name in ("诊室", "候诊厅", "检查室", "分诊台") and len(r["group"]) <= 4:
                name = r["group"] + name
            s = min(15, f.s * 0.53)
            w = (span - 0.24) * f.s * (0.47 if r.get("through") and span < rise else 1)
            if extra and r["target"] and f.s > 16 and not r.get("through") and rise > 3.4:
                g.text(a, b - 1, name, s, INK, True, 0.5, w * 0.91)
                g.text(a, b + s * 0.96, f"{r['net']:.1f} m²", s * 0.83, GREY, False, 0.5, w * 0.8)
            else:
                g.text(
                    a,
                    b + s * 0.31,
                    name,
                    s,
                    GREY if r["kind"] == "corridor" else INK,
                    r["kind"] != "corridor",
                    0.5,
                    w * 0.91,
                )
    return f


def site_view(g, plan, project, area):
    site = project["layout_site"]
    bounds = polygon(site["boundary"]).bounds
    f = View(bounds, area, 6)
    for r, c, fill in [
        (site["boundary"], RED, "FCF5ED"),
        *[(p, SEA, "E7F0EB") for p in site["buildable_areas"]],
    ]:
        g.path(list(map(f, r["polygon"]["exterior"])), c, 0.85, fill, True)
    for r in plan["rooms"]:
        f.rect(g, r["box"], INK, INK, 0.32)
    for obj in project.get("fixed_objects", []):
        g.path(list(map(f, obj["polygon"]["exterior"])), SEA, 0.8, "8BC491", True)
    for item in site["entrance_anchors"]:
        d = next(d for d in plan["doors"] if item["id"] in d["spaces"])
        a, b = f(item["point"]), f([sum(q) / 2 for q in zip(*d["segment"])])
        color = {"patient": RED, "staff": "3368AA", "logistics": VIOLET}[d["role"]]
        g.line(a, b, color, 1.1)
        g.dot(a, 3.5, color)
        g.dot(b, 2.8, color)


def sidebar(g, p, c):
    g.rect(1324, 170, 1672, 1033, "F4F7F5")
    g.text(1346, 204, "场地与到达", 19, SEA, True)
    site_view(g, p, c["project"], (1348, 220, 1648, 416))
    g.text(1346, 445, "红线   /   可建区   /   建筑   /   固定物", 14, GREY)
    g.text(1346, 469, "连线表示入口对应关系，不表示步行路径。", 14, GREY)
    for i, (s, color) in enumerate(zip(("患者", "医护", "后勤"), (RED, "3368AA", VIOLET))):
        g.dot((1354 + 104 * i, 494), 4, color)
        g.text(1366 + 104 * i, 500, s, 15, color, True)
    m = p["metrics"]
    items = [
        ("实体房间 / 候诊厅", f"{m['rooms']} / {sum(r['kind'] == 'hall' for r in p['rooms'])}"),
        ("任务书净面积", f"{m['net_m2']:,.1f} m²"),
        ("含墙占地", f"{m['footprint_m2']:,.1f} m²"),
        ("墙体占地", f"{m['wall_m2']:,.2f} m²"),
        ("交通占比", f"{m['traffic_share']:.1%}"),
        ("开口 / 服务窗口", f"{m['doors']} / {m['windows']}"),
        ("实摆候诊席位", m["seats"]),
        ("公共环路", m["cycles"]),
        ("员工穿厅", m["staff_wait"]),
        ("患者往返中位", f"{m['patient_m']:.1f} m"),
        ("最远患者往返", f"{m['patient_max_m']:.1f} m"),
    ]
    for i, (k, v) in enumerate(items):
        y = 542 + 34 * i
        g.line((1346, y - 21), (1648, y - 21), "CFDCDB", 0.7)
        g.text(1346, y + 2, k, 16, GREY)
        g.text(1648, y + 2, v, 17, INK, True, 1)
    for i, (k, v) in enumerate(COLORS.items()):
        x = 1346 + i % 4 * 78
        y = 930 + (i // 4) * 33
        g.rect(x, y - 13, x + 15, y + 2, v, "AEBCBC", 0.55)
        g.text(x + 20, y, k, 14)
    g.text(1346, 1006, "开启弧按门扇实长绘制。紫线为服务窗口。", 14, GREY)
