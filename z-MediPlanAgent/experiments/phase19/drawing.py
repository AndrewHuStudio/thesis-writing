"""Measured vector drawing primitives for the landscape A3 research atlas."""

from math import cos, sin, pi, dist
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as fonts
from reportlab.pdfbase.ttfonts import TTFont
from shapely import box, union_all
from .replay import REPORT

W, H = landscape(A3)
INK = "#112F38"
MUTE = "#496470"
GRAY = "#8FA3A7"
PALE = "#D6E2E1"
MIST = "#F1F6F5"
TEAL = "#007969"
CLAY = "#BA502C"
GOLD = "#C48A36"
WHITE = "#FFFFFF"
WALK = "#F1F5F4"
TINT = {
    "公共服务": "#FFE2BA",
    "便民服务": "#FFE2BA",
    "全科": "#C6E6DF",
    "儿科": "#DCE6FB",
    "检验中心": "#E2DAF0",
    "药房": "#F6D2C8",
    "保障": "#D8E0E4",
}
ROLES = {
    "patient": CLAY,
    "staff": "#1669A0",
    "waste": "#AD3371",
    "logistics": "#007969",
    "family": "#8F588D",
    "upper": "#C5841A",
    "main_counter": "#A65527",
    "diagnosis": "#6A5AA7",
}
CN = {
    "main_counter": "现场挂号",
    "patient": "预约就诊",
    "upper": "上楼",
    "family": "亲子及便民",
    "diagnosis": "检查采样",
    "staff": "医护",
    "logistics": "洁物后勤",
    "waste": "污物",
}


def setup(path=REPORT.with_name("MediPlan-Phase1.9.pdf")):
    path.parent.mkdir(parents=True, exist_ok=True)
    for key, name in [("R", "msyh.ttc"), ("B", "msyhbd.ttc")]:
        fonts.registerFont(TTFont(key, str(Path("C:/Windows/Fonts") / name)))
    c = Canvas(str(path), pagesize=(W, H), pageCompression=1)
    c.setTitle("MediPlan 1.9  |  门诊首层的组团与通行")
    c.setAuthor("MediPlan V2  /  Phase 1.9")
    return c


def line(c, x, y, u, v, color=PALE, lw=0.6, dash=None):
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(lw)
    c.setDash(dash or [])
    c.line(x, y, u, v)
    c.setDash([])


def rect(c, x, y, w, h, fill=None, stroke=None, width=0.6):
    c.setLineWidth(width)
    if fill:
        c.setFillColor(HexColor(fill))
    if stroke:
        c.setStrokeColor(HexColor(stroke))
    c.rect(x, y, w, h, fill=int(bool(fill)), stroke=int(bool(stroke)))


def dot(c, x, y, r, fill, stroke=None, lw=0.5):
    c.setFillColor(HexColor(fill))
    c.setLineWidth(lw)
    if stroke:
        c.setStrokeColor(HexColor(stroke))
    c.circle(x, y, r, fill=1, stroke=int(bool(stroke)))


def text(c, x, y, content, size=11, color=INK, b=False, align="l", width=None, rot=0):
    content = str(content)
    font = "B" if b else "R"
    if width:
        size = min(size, width * size / max(1, fonts.stringWidth(content, font, size)))
    c.saveState()
    c.translate(x, y)
    c.rotate(rot)
    c.setFont(font, size)
    c.setFillColor(HexColor(color))
    {"l": c.drawString, "c": c.drawCentredString, "r": c.drawRightString}[align](0, 0, content)
    c.restoreState()


def para(c, x, y, content, width, size=11, leading=18, color=MUTE, bold=False):
    buf = ""
    for ch in content:
        if ch == "\n" or (
            fonts.stringWidth(buf + ch, "B" if bold else "R", size) > width and ch not in "，。、）】）"
        ):
            text(c, x, y, buf, size, color, bold)
            y -= leading
            buf = ""
        if ch != "\n":
            buf += ch
    if buf:
        text(c, x, y, buf, size, color, bold)
        y -= leading
    return y


def page(c, part, title, caption):
    rect(c, 34, H - 49, 21, 19, TEAL)
    rect(c, 43, H - 47, 3, 15, WHITE)
    rect(c, 37, H - 41, 15, 3, WHITE)
    text(c, 67, H - 44, "MediPlan    /    " + getattr(c,"phase","1.9"), 11, INK, True)
    text(c, 196, H - 44, part, 10, TEAL, True)
    text(c, W - 35, H - 44, "医院首层平面生成研究     /     中型综合门诊   B", 10, MUTE, False, "r")
    line(c, 35, H - 60, W - 35, H - 60, INK, 1)
    text(c, 35, H - 97, title, 24, INK, True, width=630)
    text(c, W - 35, H - 94, caption, 10.5, MUTE, False, "r", 466)
    line(c, 35, 35, W - 35, 35, INK, 0.7)
    text(
        c,
        35,
        15,
        "门诊建筑概念研究     /     面积单位 m²     距离单位 m     /     未经专项合规审查",
        8.7,
        MUTE,
    )
    text(c, W - 35, 14, f"{c.getPageNumber():02d}", 11, TEAL, True, "r")


def path(c, pts, color, lw, closed=False, fill=False):
    if len(pts) < 2:
        return
    q = c.beginPath()
    q.moveTo(*pts[0])
    for point in pts[1:]:
        q.lineTo(*point)
    if closed:
        q.close()
    c.setStrokeColor(HexColor(color))
    c.setFillColor(HexColor(color))
    c.setLineWidth(lw)
    c.drawPath(q, fill=int(fill), stroke=1)


def arrow(c, p, q, color=INK, size=4):
    r = dist(p, q)
    if r < 1e-6:
        return
    vx = (q[0] - p[0]) * size / r
    vy = (q[1] - p[1]) * size / r
    x, y = q
    path(
        c,
        [q, (x - vx + vy * 0.48, y - vy - vx * 0.48), (x - vx - vy * 0.48, y - vy + vx * 0.48)],
        color,
        0.3,
        True,
        True,
    )


def north(c, x, y):
    text(c, x, y + 16, "N", 9, INK, True, "c")
    path(c, [(x - 5, y - 12), (x, y + 11), (x + 5, y - 12), (x, y - 8)], INK, 0.8, True)
    path(c, [(x, y - 8), (x, y + 11), (x + 5, y - 12)], INK, 0.6, True, True)


def legend(c, x, y, colors, delta=85):
    for name, color in colors:
        rect(c, x, y - 2, 12, 10, color, GRAY, 0.25)
        text(c, x + 17, y, name, 9, MUTE)
        x += delta


def extent(boxes):
    return tuple(op(b[i] for b in boxes) for i, op in enumerate((min, min, max, max)))


class Drawing:
    def __init__(self, c, v, area, scale=None, keys=None, site=False):
        self.c, self.v = c, v
        self.p = v["plan"]
        self.b = self.p["boxes"]
        self.rooms = v["problem"]["rooms"]
        self.use = list(self.b) if keys is None else list(keys)
        x, y, w, h = area
        self.extent = (0, 0, 60, 80) if site else extent([self.b[k] for k in self.use])
        a, b, u, t = self.extent
        self.s = 1000 * 72 / 25.4 / scale if scale else min(w / (u - a), h / (t - b))
        self.x = x + w / 2 - (a + u) * self.s / 2
        self.y = y + h / 2 - (b + t) * self.s / 2
        self.sides = area

    def pt(self, x, y):
        return self.x + x * self.s, self.y + y * self.s

    def scale(self, x, y, steps=2, length=5):
        s = self.s * length
        for i in range(steps):
            rect(self.c, x + i * s, y, s, 3, INK if i % 2 == 0 else WHITE, INK, 0.5)
            text(self.c, x + i * s, y + 7, str(i * length), 7, MUTE, False, "c")
        text(self.c, x + steps * s, y + 7, str(length * steps) + " m", 7, MUTE, False, "c")
        text(self.c, x + steps * s + 16, y, "1 / " + str(round(1000 * 72 / 25.4 / self.s)), 8, INK, True)

    def grid(self):
        c = self.c
        a, b, u, t = self.extent
        for j, coords in enumerate(self.p["grid"]):
            labels = [str(i + 1) if j == 0 else chr(i + 65) for i in range(len(coords))]
            prev = None
            for label, r in zip(labels, coords):
                if not ([a, b][j] - 0.01 <= r <= [u, t][j] + 0.01):
                    continue
                if j == 0:
                    x, y = self.pt(r, b)
                    top = self.pt(r, t)[1]
                    line(c, x, y - 15, x, top + 14, GRAY, 0.32, [5, 2, 1, 2])
                    dot(c, x, y - 19, 5.8, WHITE, MUTE)
                    text(c, x, y - 21.1, label, 6.8, MUTE, False, "c")
                    line(c, x - 1.8, top + 7, x + 1.8, top + 11, INK, 0.55)
                    if prev is not None:
                        px = self.pt(prev, b)[0]
                        line(c, px, top + 9, x, top + 9, INK, 0.46)
                        text(c, (x + px) / 2, top + 11.5, f"{r - prev:.2f}", 6.9, INK, False, "c")
                else:
                    x, y = self.pt(a, r)
                    right = self.pt(u, r)[0]
                    line(c, x - 14, y, right + 15, y, GRAY, 0.32, [5, 2, 1, 2])
                    dot(c, x - 19, y, 5.8, WHITE, MUTE)
                    text(c, x - 19, y - 2.1, label, 6.8, MUTE, False, "c")
                    line(c, right + 7, y - 2, right + 11, y + 2, INK, 0.55)
                    if prev is not None:
                        py = self.pt(a, prev)[1]
                        line(c, right + 9, py, right + 9, y, INK, 0.46)
                        text(c, right + 17, (y + py) / 2, f"{r - prev:.2f}", 6.9, INK, False, "c", rot=90)
                prev = r

    def door(self, d, swings=True):
        c = self.c
        s = self.s
        x, y = self.pt(*d["point"])
        h = d["width"] * s / 2
        dim = d["axis"]
        dx, dy = (0, 1) if dim == 0 else (1, 0)
        a, b = x - h * dx, y - h * dy
        u, t = x + h * dx, y + h * dy
        line(c, a, b, u, t, WHITE, max(2.1, s * 0.34))
        if d["kind"] == "window":
            for offset in (-0.07, 0.07):
                line(
                    c,
                    a + dy * s * offset,
                    b + dx * s * offset,
                    u + dy * s * offset,
                    t + dx * s * offset,
                    CLAY,
                    0.68,
                )
        elif d["kind"] == "entry":
            line(c, a, b, u, t, TEAL, 1.65)
        elif swings and d["kind"] != "open":
            dest = d["a"] if d["a"] in self.use else d["b"]
            r = self.b[dest]
            sign = 1 if (r[dim] + r[dim + 2]) / 2 > d["point"][dim] else -1
            nx, ny = dy * sign, dx * sign
            color = TEAL if d["kind"] == "direct" else INK
            line(c, a, b, a + nx * h * 2, b + ny * h * 2, color, 0.58)
            arc = []
            for j in range(14):
                phi = j / 13 * pi / 2
                arc.append(
                    (a + (dx * cos(phi) + nx * sin(phi)) * 2 * h, b + (dy * cos(phi) + ny * sin(phi)) * 2 * h)
                )
            path(c, arc, color, 0.33)

    def label(self, k, detail):
        c = self.c
        name = self.p["names"][k]
        a, b, u, t = self.b[k]
        x, y = self.pt((a + u) / 2, (b + t) / 2)
        w = (u - a) * self.s
        h = (t - b) * self.s
        if k not in self.rooms:
            if k.startswith(("$end:", "$rear:", "$last:", "$return:")) and not detail:
                return
            if k.startswith("$end:") and self.p["kinds"][k] == "cross":
                name = "分流"
            if len(name) > 10:
                name = name[:10]
            vertical = h > w * 1.35
            text(
                c,
                x + (2 if vertical else 0),
                y - (0 if vertical else 2),
                name,
                7.5 if not detail else 9.5,
                MUTE,
                False,
                "c",
                max(w, h) - 5,
                90 if vertical else 0,
            )
            return
        size = min(10.5 if detail else 7.4, (w - 4) / len(name), h * 0.27)
        # Keep room labels off columns and clear of the swing on narrow bays.
        if size >= 4.7 or h <= w * 1.22:
            points = [self.pt(*p) for p in self.p["columns"] if a <= p[0] <= u and b <= p[1] <= t]
            pad = max(0.18 * self.s + 1.2, 2)
            half = min((w - 4) / 2, max(len(name) * size / 2, 3.7 * size if detail else 1.3 * size))
            keepouts = [(px, py, pad, pad) for px, py in points]
            for d in self.p["doors"]:
                if d["a"] != k or d["kind"] in ("window", "open"):
                    continue
                px, py = self.pt(*d["point"])
                r = d["width"] * self.s / 2
                if d["axis"] == 0:
                    px += r if px < x else -r
                else:
                    py += r if py < y else -r
                keepouts.append((px, py, r + 0.6, r + 0.6))

            def offsets(span):
                return [0] + [q * j for j in range(2, int(span) + 1, 2) for q in (1, -1)]

            if keepouts:

                def cost(dx, dy):
                    clashes = sum(
                        1
                        for px, py, w0, h0 in keepouts
                        if abs(x + dx - px) < w0 + half and abs(y + dy - py) < size * 1.24 + h0
                    )
                    return 10000 * clashes + abs(dx) * 1.3 + abs(dy)

                dx, dy = min(
                    ((dx, dy) for dx in offsets(w / 2 - half - 2) for dy in offsets(h / 2 - size * 1.28 - 2)),
                    key=lambda pair: cost(*pair),
                )
                x += dx
                y += dy
        if size < 4.7 and h > w * 1.22:
            text(c, x - 1.3, y, name, 6.3, INK, True, "c", h - min(24, h * 0.45), 90)
            text(c, x + 6.4, y, f"{self.v['check']['clear'][k]:.1f} m²", 5.8, MUTE, False, "c", h - 15, 90)
            return
        text(c, x, y + 1, name, size, INK, True, "c", w - 3)
        value = f"{self.v['check']['clear'][k]:.1f}"
        if detail:
            value = k + "  /  " + value + " m²"
            if w < 62:
                value = k + "  " + str(round(self.v["check"]["clear"][k], 1))
        text(c, x, y - size * 1.13, value, min(9, size * 0.94), INK, False, "c", w - 4)

    def render(self, mode="color", labels=False, grid=False, detail=False, keys=None):
        c = self.c
        for k in self.use:
            a, b, u, t = self.b[k]
            x, y = self.pt(a, b)
            color = WALK if self.p["kinds"][k] == "staff" else WHITE
            if mode == "color" and k in self.rooms:
                color = TINT.get(self.rooms[k]["service"], PALE)
            if mode == "focus" and k in (keys or []):
                color = "#BCE1D8"
            if mode == "group":
                names = [g["name"] for g in self.v["intent"]["groups"]]
                if k in self.p["groups"]:
                    color = [
                        "#F4C595",
                        "#A6D9D2",
                        "#D7BBD9",
                        "#BAC9E6",
                        "#E5D49A",
                        "#B5D4B0",
                        "#E4A89C",
                        "#BDCFDA",
                    ][names.index(self.p["groups"][k])]
            rect(c, x, y, (u - a) * self.s, (t - b) * self.s, color)
        if grid:
            self.grid()
        shapes = [box(*self.b[k]) for k in self.use]
        for k in self.use:
            a, b, u, t = self.b[k]
            x, y = self.pt(a, b)
            rect(
                c,
                x,
                y,
                (u - a) * self.s,
                (t - b) * self.s,
                None,
                INK if mode != "routes" else GRAY,
                max(0.42, self.s * 0.095),
            )
        outline = union_all(shapes)
        for geom in getattr(outline, "geoms", [outline]):
            path(c, [self.pt(*p) for p in geom.exterior.coords], INK, max(0.85, self.s * 0.2))
        for d in self.p["doors"]:
            if d["a"] in self.use or d["b"] in self.use:
                self.door(d, labels)
        if mode != "routes":
            for a, b in self.p["columns"]:
                if any(x <= a <= u and y <= b <= t for x, y, u, t in (self.b[k] for k in self.use)):
                    r = max(0.82, 0.18 * self.s)
                    x, y = self.pt(a, b)
                    rect(c, x - r, y - r, 2 * r, 2 * r, INK)
        if labels:
            for k in self.use:
                self.label(k, detail)
        return self

    def entries(self, tags=True):
        for d in self.p["doors"]:
            if d["kind"] != "entry" or d["a"] not in self.use:
                continue
            x, y = self.pt(*d["point"])
            dim = d["axis"]
            side = 1 if self.b[d["a"]][dim] == d["point"][dim] else -1
            dx, dy = (side, 0) if dim == 0 else (0, side)
            label = d["b"][1:]
            color = (
                TEAL
                if label == "main" or label.startswith("split")
                else ROLES["waste" if label.startswith("waste") else "staff"]
            )
            arrow(self.c, (x - dx * 13, y - dy * 13), (x - dx * 1.5, y - dy * 1.5), color, 8 if tags else 5)
            if tags:
                name = (
                    "主"
                    if label == "main"
                    else ("医" if label == "staff" else ("污" if label.startswith("waste") else "分"))
                )
                at_edge = abs(d["point"][dim] - self.extent[dim if side > 0 else dim + 2]) < 0.01
                shift = (30 if dim == 0 else 26) if at_edge else 15
                if at_edge:
                    line(self.c, x - dx * 9, y - dy * 9, x - dx * shift, y - dy * shift, color, 0.75)
                dot(self.c, x - dx * shift, y - dy * shift, 6.8, color)
                text(self.c, x - dx * shift, y - dy * shift - 2.6, name, 7.4, WHITE, True, "c")

    def route(self, t, color=None, width=1.45, alpha=1, marks=True):
        c = self.c
        c.saveState()
        c.setStrokeAlpha(alpha)
        c.setFillAlpha(alpha)
        color = color or ROLES[t["role"]]
        points = [self.pt(*p) for p in t["points"]]
        c.setLineJoin(1)
        path(c, points, color, width)
        if marks:
            for a, b in zip(points, points[1:]):
                if dist(a, b) > 19:
                    arrow(c, a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), color, 4.8)
            for p in (points[0], points[-1]):
                dot(c, *p, 2.8, color, WHITE, 0.5)
        c.restoreState()
