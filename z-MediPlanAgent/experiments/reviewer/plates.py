"""Vector drawing primitives. The projection is applied once, after review."""

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

INK, DIM, SEA, RED = "#183433", "#516969", "#007365", "#bd492b"
EDGE, PALE, WHITE = "#d3dfdc", "#f5f8f7", "#ffffff"
FLOW = {
    "patient": ("门诊患者", SEA), "staff": ("医护", "#285eb1"), "logistics": ("净物流", "#42821f"),
    "waste": ("污物", "#a23d80"), "emergency": ("急诊", "#cf3e2c"), "inpatient": ("住院", "#926122"),
    "upper": ("上楼", "#6951ac"), "family": ("家庭服务", "#ad5924"),
    "diagnosis": ("医技", "#407995"), "main_counter": ("集中柜台对照", "#68504b"),
}
ZONE = dict(zip(["Z%02d" % i for i in range(1, 15)], [
    "#80649f", "#407aa4", "#37847b", "#b06056", "#a2783e", "#ab4265", "#5d773b",
    "#4568ad", "#3d7f9a", "#885451", "#86649c", "#758546", "#887456", "#596f84",
]))
HEAT = ["#f4f5f5", "#dce9ed", "#a7d3d4", "#f6cf85", "#ef905c", "#b83c28"]
W, H = 1200, 850


def mix(hex_color, weight):
    return "#" + "".join("%02x" % round(255 + (int(hex_color[i:i+2], 16) - 255) * weight)
                          for i in (1, 3, 5))


def bound(points, pad=0):
    x, y = zip(*points)
    return min(x) - pad, min(y) - pad, max(x) + pad, max(y) + pad


class Atlas:
    def __init__(self, path, font_dir=Path("C:/Windows/Fonts")):
        for name, file in (("Ya", "msyh.ttc"), ("Bold", "msyhbd.ttc")):
            pdfmetrics.registerFont(TTFont(name, str(font_dir / file)))
        self.c = Canvas(str(path), pagesize=(W, H), invariant=True)
        self.c.setAuthor("MediPlan V2")
        self.c.setTitle("门诊首层审查 | 流线、空间使用与方案对比")
        self.page = 0

    def line(self, points, ink, width=1, fill=None, dash=()):
        c = self.c
        p = c.beginPath()
        p.moveTo(*points[0])
        for pt in points[1:]:
            p.lineTo(*pt)
        c.setStrokeColor(HexColor(ink))
        c.setLineWidth(width)
        c.setDash(list(dash))
        if fill:
            p.close()
            c.setFillColor(HexColor(fill))
        c.drawPath(p, fill=bool(fill), stroke=bool(width))
        c.setDash()

    def text(self, x, y, value, size=12, color=INK, bold=False, align="left", limit=None):
        c = self.c
        font = "Bold" if bold else "Ya"
        value = str(value)
        if limit:
            size = min(size, size * limit / max(1, pdfmetrics.stringWidth(value, font, size)))
        c.setFont(font, size)
        c.setFillColor(HexColor(color))
        {"right": c.drawRightString, "center": c.drawCentredString, "left": c.drawString}[align](x, y, value)

    def rect(self, x, y, w, h, color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x, y, w, h, fill=1, stroke=0)

    def dot(self, pt, radius=4, fill=WHITE, line=RED, weight=1.7):
        self.c.setLineWidth(weight)
        self.c.setFillColor(HexColor(fill))
        self.c.setStrokeColor(HexColor(line))
        self.c.circle(*pt, radius, fill=1, stroke=1)

    def start(self, label, title, intro, source="Layout18  /  Medium     ·     首层     /     单位  m"):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.c.setLineCap(1)
        self.c.setLineJoin(1)
        self.c.bookmarkPage(str(self.page))
        self.c.addOutlineEntry(title, str(self.page))
        self.rect(44, 804, 24, 5, SEA)
        self.text(80, 802, "MediPlan    /    REVIEWER                                      " + label, 12, SEA, True)
        self.text(1156, 802, source, 11, DIM, align="right")
        self.text(43, 748, title, 30, INK, True)
        self.text(45, 714, intro, 14, DIM)
        self.line([(44, 693), (1156, 693)], EDGE)
        self.line([(44, 52), (1156, 52)], EDGE)
        self.text(44, 27, "MediPlan V2     /     门诊首层审查图册                 研究试排   ·   几何与路径复核，未作医疗工艺或规范合规判定", 10, DIM)
        self.text(1156, 26, "%02d" % self.page, 13, SEA, True, "right")

    def plan(self, data, panel, *, bounds=None, layer="plan", routes=(), selected=None,
             issues=(), ghost=None, doors=True, bar=False, labels=(), indoor=False):
        x, y, w, h = panel
        site = data["frame"]["boundary"]
        if not bounds:
            bounds = bound(site["exterior"], 3)
        a, b, u, v = bounds
        k = min(w / (u - a), h / (v - b))

        def pt(p):
            return (x + w / 2 + (p[0] - (a + u) / 2) * k, y + h / 2 + (p[1] - (b + v) / 2) * k)

        def draw(points, *args):
            self.line(list(map(pt, points)), *args)

        self.c.saveState()
        clip = self.c.beginPath()
        clip.rect(x, y, w, h)
        self.c.clipPath(clip, stroke=0)
        self.rect(x, y, w, h, PALE)
        if not indoor:
            draw(site["exterior"], "#819a93", .9, WHITE)
            for hole in site["holes"]:
                draw(hole, EDGE, .7, PALE)
            for shape in data["frame"]["buildable"]:
                for outline in [shape["exterior"], *shape["holes"]]:
                    draw(outline, "#bfcfca", .55, None, (3, 3))
        highlights = {key for finding in issues for key in finding["roomIds"]}
        for room in data["rooms"]:
            fill = "#e8efee" if room["zone"] == "Z14" else "#fafbf9"
            if layer == "heat":
                fill = HEAT[sum(room["heat"] >= n for n in (1, 5, 10, 20, 50))]
            if layer == "zone":
                fill = mix(ZONE[room["zone"]], .66)
            if room["id"] in highlights:
                fill = "#ffe6c1"
            draw(room["points"], "#6b8784", max(.35, min(.85, k * .105)), fill)
        if doors:
            for op in data["openings"]:
                draw(op["points"], "#35668a" if op["kind"] == "window" else WHITE, max(.58, min(2, k * .23)))
            for window in data["windows"]:
                draw(window["points"], "#387b91", max(.6, min(2, k * .23)))
        if ghost:
            for room in ghost["rooms"]:
                draw(room["points"], "#bf6743", .8, None, (4, 3))
        for dataset, is_ghost in ([(ghost, True)] if ghost else []) + [(data, False)]:
            for t in dataset["routes"]:
                if t["role"] not in routes and t["id"] not in (selected or ()):
                    continue
                color = RED if is_ghost else FLOW[t["role"]][1]
                path = t["points" if indoor else "fullPoints"]
                width = 1.55 if k > 3.3 else 1.08
                draw(path, color, width, None, (4, 3) if is_ghost else ())
                self.dot(pt(path[-1 if t["role"] == "waste" else 0]), 3.5, WHITE, color, 1.5)
        for issue in issues:
            for g in issue["geometry"]:
                if g["type"] == "Point":
                    self.dot(pt(g["points"][0]), 6, WHITE, RED, 2.5)
                else:
                    draw(g["points"], RED, 3)
        for key, value in labels:
            room = next(r for r in data["rooms"] if r["id"] == key)
            x0, y0, x1, y1 = bound(room["points"])
            l, m = pt(((x0 + x1) / 2, (y0 + y1) / 2))
            self.rect(l - 10, m - 8, 20, 16, INK)
            self.text(l, m - 4, value, 10, WHITE, True, "center")
        self.c.restoreState()
        if bar:
            length = 10 if k < 12 else 2
            self.rect(x + 6, y + 5, k * length + 45, 20, WHITE)
            self.line([(x + 11, y + 15), (x + 11 + k * length, y + 15)], INK, 2)
            self.text(x + 16 + k * length, y + 12, str(length) + " m", 9)
        return pt
