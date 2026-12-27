"""Plot a single checked snapshot. No reference data or generator is consulted."""

import argparse
from hashlib import sha256
import json
from itertools import product
from math import atan2, degrees

from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from shapely import Point, union_all

from check import check, shapes
from scenario import OUT

INK = "#223748"
SLATE = "#485D6C"
LINE = "#87A0A9"
TEAL = "#0C6967"
RUST = "#B94724"
VIOLET = "#675995"
PAPER = "#FFFFFF"
TINT = {
    "public": "#FAEFDA",
    "consult": "#D9F0EA",
    "staff": "#E1E9F5",
    "core": "#E7E5EE",
    "support": "#EEF2F6",
    "pending": "#F2F2F0",
}
for name, suffix in [("CN", ""), ("Strong", "bd")]:
    pdfmetrics.registerFont(TTFont(name, "C:/Windows/Fonts/msyh" + suffix + ".ttc", subfontIndex=0))


def plot(path, folder=OUT):
    saved = folder / "locked.json"
    assert (
        sha256(saved.read_bytes()).hexdigest()
        == json.loads((folder / "lock-digest.json").read_text())["sha256"]
    )
    data = json.loads(saved.read_text(encoding="utf8"))
    brief, p, a = data["brief"], data["plan"], data["audit"]
    assert check(brief, p, data["base"]) == a
    rooms = brief["rooms"]
    metric = data.get("design")
    proposed = sum(room.get("source") == "Analyst" for room in rooms.values())
    if metric:
        from dimension_sheet import chains, arrival, labels
        from dimensions import review

        values = review(brief, p, metric)
        assert values == data["metrics"]
    polygons = shapes(p)
    whole = union_all(list(polygons.values()))
    _, _, w, h = p["plate"]
    scale = 1540 / w
    ox, oy = 126, 173
    if metric:
        ox, oy = 188, 199
    right, top = ox + w * scale, oy + h * scale
    W, H = right + 168, top + 172
    if metric:
        H += 100
    c = Canvas(str(path), pagesize=(W, H), invariant=True)
    c.setTitle("口腔医院一层平面研究 | 110 号模拟任务")
    c.setAuthor("MediPlan · Layout")

    def fill(col):
        c.setFillColor(HexColor(col))

    def pen(col, thick):
        c.setStrokeColor(HexColor(col))
        c.setLineWidth(thick)

    def text(x, y, s, size, color=INK, bold=False, align="center"):
        fill(color)
        c.setFont("Strong" if bold else "CN", size)
        fun = {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align]
        fun(x, y - size * 0.36, s)

    def line(x, y, x1, y1, col=INK, thickness=1):
        pen(col, thickness)
        c.line(x, y, x1, y1)

    def trace(points, color=None, edge=None, width=1):
        path = c.beginPath()
        path.moveTo(*points[0])
        for v in points[1:]:
            path.lineTo(*v)
        path.close()
        if color:
            fill(color)
        if edge:
            pen(edge, width)
        c.drawPath(path, fill=int(bool(color)), stroke=int(bool(edge)))

    def xy(x, y):
        return ox + x * scale, oy + y * scale

    def path(poly):
        return [xy(*v) for v in poly.exterior.coords]

    def ink(k):
        kind = rooms[k]["kind"]
        if kind == "unknown":
            return "pending"
        if kind in ("consultation", "discussion", "imaging", "pediatric", "procedure") or (
            rooms[k]["name"] == "牙科诊疗通道"
        ):
            return "consult"
        if kind in ("vertical_core", "vestibule"):
            return "core"
        if (
            kind in ("office", "staff_support", "building_services", "storage")
            or rooms[k]["name"] == "办公门厅"
        ):
            return "staff"
        if kind in ("registration", "pharmacy", "toilet"):
            return "support"
        return "public"

    text(60, H - 54, "口腔医院一层平面研究", 35, INK, True, "left")
    caption = "110 号模拟任务   /   离线概念方案"
    text(
        452,
        H - 58,
        caption if metric else "110 号模拟任务     /     离线概念方案",
        19,
        SLATE,
        False,
        "left",
    )
    if metric:
        text(900, H - 58, "设计假设尺度    ·    单位 m", 19, RUST, True, "left")
    stats = "40 个标注空间     ·     15 间牙科诊室"
    if proposed:
        clinics = sum(v["kind"] == "consultation" for v in rooms.values())
        stats = f"{len(rooms)} 个空间   ·   {clinics} 间牙科诊室   ·   {proposed} 间补充策划"
    text(W - 137, H - 55, stats, 19, INK, False, "right")
    nx, ny = W - 85, H - 53
    trace([(nx, ny + 20), (nx - 10, ny - 9), (nx, ny - 4)], INK)
    trace([(nx, ny + 20), (nx + 10, ny - 9), (nx, ny - 4)], None, INK, 1.3)
    text(nx, ny - 20, "N", 13, INK, True)
    line(60, H - 95, W - 60, H - 95, INK, 1.6)
    for k, g in polygons.items():
        trace(path(g), TINT[ink(k)])
        if ink(k) == "pending":
            x, y, x1, y1 = g.bounds
            x, y = xy(x, y)
            x1, y1 = xy(x1, y1)
            c.saveState()
            clip = c.beginPath()
            clip.rect(x, y, x1 - x, y1 - y)
            c.clipPath(clip, stroke=0)
            sx = x - (y1 - y)
            while sx < x1:
                line(sx, y, sx + y1 - y, y1, "#D8DFDF", 0.62)
                sx += 13
            c.restoreState()
    if metric:
        chains(c, xy, p, metric, text, line)
        arrival(c, xy, p, metric, values, text, line)
    # The axes and support marks use the solved coordinates.
    for axis, ticks in enumerate(p["grid"]):
        for n, v in enumerate(ticks):
            x, y = xy(v, 0) if not axis else xy(0, v)
            bx, by = (x, top + 38) if not axis else (ox - 38, y)
            c.setDash([12, 4, 2, 4])
            if not axis:
                line(x, y - 13, x, by - 14, LINE, 0.87)
            else:
                line(bx + 14, y, right + 13, y, LINE, 0.87)
            c.setDash()
            pen(SLATE, 1.25)
            c.circle(bx, by, 13.5, fill=0, stroke=1)
            text(bx, by, chr(65 + n) if axis else str(n + 1), 15, SLATE)
    for g in polygons.values():
        trace(path(g), None, INK, 3.1 if metric else 2.0)
    trace(path(whole), None, INK, 4.7)
    posts = [pt for pt in product(*p["grid"]) if whole.covers(Point(pt))]
    for u, v in posts:
        x, y = xy(u, v)
        d = scale * (metric["post"] / metric["metres_per_unit"] / 2 if metric else 0.32)
        fill(INK)
        c.rect(x - d, y - d, d * 2, d * 2, stroke=0, fill=1)

    def opening(d):
        u, v = d["point"]
        i = d["axis"]
        x, y = xy(u, v)
        width = d["width"] * scale
        mode = d["mode"]
        target = polygons[d["b"] or d["a"]]
        step = Point(u + 0.03 * (1 - i), v + 0.03 * i)
        side = 1 if target.contains(step) else -1
        c.saveState()
        c.translate(x, y)
        c.rotate(0 if i else -90)
        l, r = -width / 2, width / 2
        line(l, 0, r, 0, PAPER, 5.3 if d["b"] is None else (3.9 if metric else 2.8))
        if mode == "counter":
            for q in (-1.9, 1.9):
                line(l, q, r, q, RUST, 2.2)
        elif mode == "pending":
            c.setDash([3, 2])
            line(l, 0, r, 0, SLATE, 1.7)
            c.setDash()
        elif metric and mode == "main":
            for sign in (-1, 1):
                line(sign * width * 0.5, 0, sign * width * 0.23, 0, TEAL, 2.4)
                line(sign * width * 0.5, 3, sign * width * 0.21, 3, TEAL, 1.0)
                line(0, 0, sign * width * 0.25, 0, TEAL, 1.0)
                line(sign * width * 0.20, 4, sign * width * 0.25, 0, TEAL, 1.1)
                line(sign * width * 0.20, -4, sign * width * 0.25, 0, TEAL, 1.1)
        elif mode in ("main", "office", "public"):
            for q in (-1.6, 1.6):
                line(l, q, 1, q, TEAL, 1.0)
                line(-1, -q, r, -q, TEAL, 1.0)
        else:
            tone = VIOLET if mode in ("staff", "controlled", "service") else TEAL
            line(l, 0, l, side * width, tone, 1.45)
            pen(tone, 0.93)
            c.arc(l - width, -width, l + width, width, 0, side * 90)
            if tone == VIOLET:
                line(l, 0, r, 0, tone, 2.3)
        for xx in (l, r):
            line(xx, -2.6, xx, 2.6, INK, 1.4)
        c.restoreState()
        if d["b"] is None:
            dx, dy = (1 - i) * side, i * side
            c.saveState()
            c.translate(x, y)
            c.rotate(degrees(atan2(dy, dx)))
            trace([(-5, 0), (-28, 10), (-28, -10)], TEAL)
            c.restoreState()
            name = "门诊主入口" if mode == "main" else "办公入口"
            text(x - 80 * dx, y - 47 * dy, name, 20, TEAL, True)
            if metric:
                text(
                    x - 80 * dx,
                    y - 47 * dy - 23,
                    f"开口 {d['width']*metric['metres_per_unit']:.2f}",
                    15,
                    SLATE,
                )

    for d in p["doors"]:
        opening(d)

    def numbering(kind):
        def order(k):
            x, y, x1, y1 = polygons[k].bounds
            return (-y1, x)

        ids = sorted([k for k, v in rooms.items() if v["kind"] == kind], key=order)
        return {k: f"{idx:02d}" for idx, k in enumerate(ids, 1)}

    dental = numbering("consultation")
    pending = numbering("unknown")
    if metric:
        labels(c, xy, text, ink, TINT, brief, p, metric, values, dental, pending, posts, scale)
    # Design annotations on a shared wall. They do not cut it or authorize transit.
    for mark in data.get("handoff_notes", []):
        pt = Point(mark["point"])
        assert all(polygons[k].boundary.covers(pt) for k in mark["rooms"])
        x, y = xy(*mark["point"])
        fill(PAPER)
        pen(mark["color"], 1.35)
        c.circle(x, y, 11.5, fill=1, stroke=1)
        text(x, y, mark["label"], 14, mark["color"], True)
    for k, g in ({} if metric else polygons).items():
        r = max(p["parts"][k], key=lambda v: (v[2] - v[0]) * (v[3] - v[1]))
        x, y = xy((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        rw, rh = (r[2] - r[0]) * scale, (r[3] - r[1]) * scale
        label = rooms[k]["name"]
        color = SLATE if k in pending else (TEAL if k in dental else INK)
        if k in dental:
            text(x, y + 9, label, min(15, rw * 0.207), color, True)
            text(x, y - 10, dental[k], 14, color)
            continue
        if k in pending:
            label = "待核 " + pending[k]
        major = rooms[k]["level"] == "open_space" and min(rw, rh) > 150
        fs = min(30 if major else 19, (rw - 12) / len(label), rh * 0.54)
        detail = rh > 80 and rw > 90
        height = fs * 1.5 if detail else fs
        length = max(fs * len(label), 54 if detail else 0)
        avoid = [xy(*pt) for pt in posts]
        choices = sorted(product(range(-5, 6), repeat=2), key=lambda pair: pair[0] ** 2 + pair[1] ** 2)
        for dx, dy in choices:
            X, Y = x + dx * 8, y + dy * 8
            if length + abs(dx) * 16 + 6 > rw or height + abs(dy) * 16 + 6 > rh:
                continue
            if all(abs(X - a0) > length / 2 + 10 or abs(Y - b0) > height / 2 + 12 for a0, b0 in avoid):
                x, y = X, Y
                break
        fill(TINT[ink(k)])
        c.rect(x - length / 2 - 2, y - height / 2 - 4, length + 4, height + 8, fill=1, stroke=0)
        text(x, y + (fs * 0.5 if detail else 0), label, fs, color, k not in pending)
        if detail:
            text(x, y - fs * 0.73, f"{a['shares'][k]:.2f}%", 17 if major else 13.8, SLATE)
    line(60, 94, W - 60, 94, LINE, 1.2)
    xx = 63
    for name, color in [
        ("公共空间", "public"),
        ("牙科诊疗", "consult"),
        ("医护及办公", "staff"),
        ("交通核及前室", "core"),
        ("公共服务", "support"),
        ("用途待核", "pending"),
    ]:
        if color == "pending" and not pending:
            continue
        fill(TINT[color])
        pen(LINE, 0.8)
        c.rect(xx, 53, 24, 16, fill=1, stroke=1)
        text(xx + 33, 61, name, 16, SLATE, False, "left")
        xx += len(name) * 16 + 69
    for name, col in [("受控门", VIOLET), ("服务窗口", RUST)]:
        line(xx, 61, xx + 24, 61, col, 3)
        text(xx + 32, 61, name, 16, SLATE, False, "left")
        xx += len(name) * 16 + 68
    if proposed:
        text(xx, 61, "棕色房名为本轮拟定用途", 16, "#993F1B", True, "left")
    if metric:
        text(W - 60, 61, "总尺寸与柱距按轴线标注   ·   房间按墙中线标注", 16, SLATE, False, "right")
    else:
        text(W - 60, 61, "百分比为方案面积占比  ·  无米制比例", 16, SLATE, False, "right")
    note = "虚线表示预留接面，入口集散区为开放空间。"
    if proposed and not pending:
        note = "入口集散区计入门诊大厅。器械交接与洁污运输路径仍需专项核实。"
    if data.get("handoff_notes"):
        note = "圈内洁、污表示拟议交接位置，未开洞。消毒、手术缓冲与影像防护均待专项设计。"
    text(
        63,
        26,
        (
            f"假设每单位 {metric['metres_per_unit']:.2f} m，墙厚 {metric['wall']:.2f} m，方柱边长 {metric['post']:.2f} m。净宽扣除墙柱，不含门扇、家具与设备。{note}"
            if metric
            else "轴网与房间均由原型生成。入口方位为模拟条件，门扇示意开启方向，待核空间虚线仅表示预留接面。"
        ),
        14,
        SLATE,
        False,
        "left",
    )
    text(W - 60, 26, "MediPlan     /     Layout     ·     2026.12.27", 14, SLATE, False, "right")
    c.showPage()
    c.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    plot(parser.parse_args().path)
