"""Vector primitives for an auditable first-floor atlas. Coordinates in metres, north up."""

from math import atan2, degrees, hypot
from itertools import pairwise
from shapely import box, union_all, LineString, Point
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from layout_engine.site import domain, redline

W, H = 2384, 1684
INK = "#162f40"
DIM = "#496572"
TEAL = "#006f6d"
RED = "#c74643"
GOLD = "#996005"
WHITE = "#ffffff"
BG = "#eef3f3"
ZONE = {
    "Z01": ("#fce1a9", "公共服务与候诊"),
    "Z02": ("#c5e2f6", "门诊诊察"),
    "Z03": ("#b7e4dc", "检查检验与医技"),
    "Z04": ("#f5c9aa", "治疗处置与康复"),
    "Z05": ("#cae6b1", "药事服务"),
    "Z06": ("#f4acaf", "急诊急救"),
    "Z07": ("#e2c6e8", "感染疾病门诊"),
    "Z08": ("#d4edca", "健康管理与预防保健"),
    "Z09": ("#c5caf5", "住院服务与病区"),
    "Z10": ("#edaacf", "手术与介入诊疗"),
    "Z11": ("#dfdaed", "医护办公与行政"),
    "Z12": ("#d7dfe2", "医疗辅助与后勤"),
    "Z13": ("#c0cccf", "设备与运行"),
    "Z14": ("#ddcfb9", "交通与出入接口"),
}
for k, name in [("R", "msyh"), ("B", "msyhbd")]:
    pdfmetrics.registerFont(TTFont(k, f"C:/Windows/Fonts/{name}.ttc", subfontIndex=0))


class Pen:
    def __init__(self, canvas):
        self.c = canvas

    def text(self, x, y, msg, size=20, color=INK, bold=False, align="left", limit=None, angle=0):
        msg = str(msg)
        font = "B" if bold else "R"
        width = pdfmetrics.stringWidth(msg, font, size)
        if limit and width > limit:
            size *= limit / width
        c = self.c
        c.saveState()
        c.translate(x, y)
        c.rotate(angle)
        c.setFont(font, size)
        c.setFillColor(HexColor(color))
        {"left": c.drawString, "mid": c.drawCentredString, "right": c.drawRightString}[align](
            0, -size * 0.35, msg
        )
        c.restoreState()

    def path(self, points, color=INK, width=1, fill=None, dash=(), close=False):
        c = self.c
        c.saveState()
        c.setDash(dash)
        c.setLineWidth(width)
        c.setStrokeColor(HexColor(color))
        if fill:
            c.setFillColor(HexColor(fill))
        q = c.beginPath()
        q.moveTo(*points[0])
        for pt in points[1:]:
            q.lineTo(*pt)
        if close or fill:
            q.close()
        c.drawPath(q, fill=int(bool(fill)), stroke=int(width > 0))
        c.restoreState()

    def dot(self, x, y, r, color, outline=WHITE, weight=1):
        self.c.setFillColor(HexColor(color))
        self.c.setStrokeColor(HexColor(outline))
        self.c.setLineWidth(weight)
        self.c.circle(x, y, r, stroke=int(bool(weight)), fill=1)

    def rect(self, x, y, w, h, fill, color=INK, weight=0):
        self.path([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], color, weight, fill)


class Map(Pen):
    def __init__(self, c, data, region, frame):
        super().__init__(c)
        self.data = data
        self.p = data["project"]
        self.plan = data["plan"]
        self.cells = {k: box(*r) for k, r in self.plan["boxes"].items()}
        self.shape = union_all(list(self.cells.values()))
        x, y, u, v = region
        a, b, w, h = frame
        self.scale = min(w / (u - x), h / (v - y))
        self.offset = (a + w / 2 - (x + u) * self.scale / 2, b + h / 2 - (y + v) * self.scale / 2)

    def at(self, pt):
        return tuple(x * self.scale + t for x, t in zip(pt, self.offset))

    def chain(self, points, *args, **kwargs):
        self.path([self.at(pt) for pt in points], *args, **kwargs)

    def site(self):
        s = self.p["layout_site"]
        border = redline(self.p)
        edges = list(pairwise(border.exterior.coords))
        self.chain(border.exterior.coords, RED, 2.5, "#eff4ed")
        self.chain(domain(self.p).exterior.coords, TEAL, 2, WHITE, [10, 6])
        for road in s["roads"]:
            edge = LineString(edges[road["edge"]])
            line = edge.offset_curve(-road["width"] / 2)
            a, b = [self.at(p) for p in line.coords]
            self.path([a, b], "#e2e8ea", min(self.scale * road["width"] * 0.82, 74))
            self.path([a, b], "#b2c2ca", 1.5, dash=[16, 10])
            theta = degrees(atan2(b[1] - a[1], b[0] - a[0]))
            if abs(theta) > 90:
                theta += 180
            along = [
                line.project(Point(g["road_point"]), normalized=True)
                for g in s["entrance_anchors"]
                if g["edge"] == road["edge"]
            ]
            where = line.interpolate(
                max((0.25, 0.50, 0.75), key=lambda j: min([abs(j - t) for t in along] + [1])), normalized=True
            )
            self.text(
                *self.at(where.coords[0]),
                road["name"] + f"   {road['width']} m",
                17,
                DIM,
                True,
                "mid",
                line.length * self.scale * 0.40,
                theta,
            )
        for i, (a, b) in enumerate(edges):
            line = LineString([a, b]).offset_curve(s["setbacks"][i] * 0.55)
            if line.length * self.scale < 115:
                continue
            pt = self.at(line.interpolate(0.73, normalized=True).coords[0])
            self.text(*pt, f"退 {s['setbacks'][i]} m", 13, TEAL, align="mid")

    def clear_label(self, a, b, w, h, angle, font, name, value):
        """Place the two-line room tag clear of structural symbols where possible."""
        posts = []
        for pt in self.plan["columns"]:
            x, y = self.at(pt)
            dx, dy = (y - b, a - x) if angle else (x - a, y - b)
            if abs(dx) <= w / 2 and abs(dy) <= h / 2:
                posts.append((dx, dy))
        if posts:
            gap = max(0.96, self.scale * 0.18) + 1
            for f in (font, 0.9 * font, 0.8 * font):
                half = max(
                    min(0.445 * w, pdfmetrics.stringWidth(name, "B", f) / 2),
                    min(0.45 * w, pdfmetrics.stringWidth(value, "R", 0.8 * f) / 2),
                )
                for i in (0, 0.5, -0.5, 0.97, -0.97):
                    for j in (0, 0.5, -0.5, 0.97, -0.97):
                        u, v = j * (0.47 * w - half), i * (0.47 * h - 1.21 * f)
                        if all(abs(x - u) > half + gap or abs(y - v) > f * 1.2 + gap for x, y in posts):
                            return (a - v, b + u, f) if angle else (a + u, b + v, f)
        return a, b, font

    def floor(self, labels=True, grid=True, wing=None):
        scale = self.scale
        light = not labels
        self.chain(self.shape.exterior.coords, INK, min(6, max(2.5, scale * 0.29)), WHITE)
        for k, poly in self.cells.items():
            room = self.p["rooms"].get(k)
            fill = ZONE[room["zone"]][0] if room else ("#f6cf79" if k == "$hall" else "#faf4e6")
            if light:
                fill = "#eaf0f2" if room else "#fff5dd"
            self.chain(
                poly.exterior.coords,
                DIM if light else INK,
                0.65 if light else min(2.5, max(0.75, scale * 0.10)),
                fill,
            )
        if grid:
            x, y, u, v = self.shape.bounds
            for i, axes in enumerate(self.plan["grid"]):
                for a in axes:
                    self.chain(
                        [(a, y), (a, v)] if i == 0 else [(x, a), (u, a)], "#8fa5ad", 0.45, dash=[6, 4, 1, 4]
                    )
        for door in self.plan["doors"]:
            x, y = self.at(door["point"])
            half = door["width"] * scale / 2
            dx, dy = (half, 0) if door["axis"] else (0, half)
            line = [(x - dx, y - dy), (x + dx, y + dy)]
            self.path(line, WHITE, max(3, min(7, scale * 0.33)))
            if door["kind"] != "open":
                self.path(
                    line,
                    {"entry": RED, "staff": "#8a5194", "direct": "#224dcc", "window": "#d47500"}.get(
                        door["kind"], TEAL
                    ),
                    (
                        min(5, max(2.2, scale * 0.14))
                        if door["kind"] in ("direct", "window")
                        else min(3.4, max(0.7, scale * 0.08))
                    ),
                )
        if grid:
            for p in self.plan["columns"]:
                x, y = self.at(p)
                d = max(0.96, 0.18 * scale)
                self.rect(x - d, y - d, 2 * d, 2 * d, INK)
        if labels:
            for k, shape in self.cells.items():
                x, y, u, v = shape.bounds
                w, h = (u - x) * scale, (v - y) * scale
                a, b = self.at(((x + u) / 2, (y + v) / 2))
                angle = 90 if h > 1.35 * w else 0
                if angle:
                    w, h = h, w
                room = self.p["rooms"].get(k)
                if wing and room and not any(room["service"] in row for row in self.data["intent"][wing]):
                    continue
                name = self.plan["names"][k]
                if not room:
                    if k.startswith("$sp") and w < 65:
                        continue
                    self.text(a, b, name, min(20, h * 0.44), GOLD, True, "mid", w * 0.85, angle)
                    continue
                font = min(18, h * 0.33, w * 0.87 / max(3.5, len(name)))
                value = f"{k}   {self.data['clear'][k]:.1f}"
                tiny = (font < 6.2 or h < 19) and not getattr(self.c, "unit_book", False)
                if tiny:
                    self.text(a, b, k, min(h * 0.65, 10), INK, True, "mid", w * 0.81, angle)
                else:
                    if grid and getattr(self.c, "unit_book", False):
                        a, b, font = self.clear_label(a, b, w, h, angle, font, name, value)
                    delta = font * 0.67
                    dx, dy = (-delta, 0) if angle else (0, delta)
                    self.text(a + dx, b + dy, name, font, INK, True, "mid", w * 0.89, angle)
                    self.text(a - dx, b - dy, value, font * 0.8, DIM, False, "mid", w * 0.9, angle)

    def arrivals(self, links=True):
        entries = {d["anchor"]: d for d in self.plan["doors"] if d["kind"] == "entry"}
        for i, g in enumerate(self.p["layout_site"]["entrance_anchors"], 1):
            d = entries[g["id"]]
            color = RED if g["id"] == "emergency" else TEAL
            if links:
                self.chain([g["road_point"], *d["path"]], color, 2.4, dash=[8, 5])
                x, y = self.at(g["road_point"])
                self.dot(x, y, 5, WHITE, color, 2)
                self.dot(*self.at(g["point"]), 7, color)
            x, y = self.at(d["point"])
            a, b = self.at(d["path"][-2])
            t = hypot(a - x, b - y)
            dx, dy = (a - x) / t, (b - y) / t
            self.path(
                [
                    (x, y),
                    (x + dx * 13 - dy * 6, y + dy * 13 + dx * 6),
                    (x + dx * 13 + dy * 6, y + dy * 13 - dx * 6),
                ],
                WHITE,
                0.7,
                color,
            )
            x, y = x + dx * 25, y + dy * 25
            self.dot(x, y, 11, color)
            self.text(x, y, i, 14, WHITE, True, "mid")

    def route(self, walk, color):
        points = walk["points"]
        self.chain(points, WHITE, 8)
        self.chain(points, color, 4.5)
        for k in dict.fromkeys(walk["stops"][1:-1]):
            from layout_engine.journeys import endpoint

            x, y = self.at(endpoint(self.plan, k))
            self.dot(x, y, 5.6, color)
        x, y = self.at(points[0])
        self.dot(x, y, 11, color)
        self.text(x, y, "门", 13, WHITE, True, "mid")
