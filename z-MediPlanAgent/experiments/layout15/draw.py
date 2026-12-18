"""Print-size vector floor plans, with room data and dimension chains from final geometry."""

from itertools import pairwise

import pymupdf as pdf
import shapely as sh

from experiments.layout10.draw import (
    BASE,
    FONT,
    GREY,
    INK,
    PALE,
    SEA,
    Canvas,
    View,
    hue,
    symbol,
)
from experiments.layout12.draw import keyplan, north
from experiments.layout12.draw_symbols import fixture, marker, obstacle_boxes, portals
from experiments.layout14.draw_dims import dimension, measurements, mm
from tools.layout15.measure import schedule, zone

from .audit import issued

COLORS = {
    "门诊诊室": "D6EBE6",
    "治疗与医技": "F7DCC6",
    "分科候诊": "FFF0BD",
    "分诊护理": "ACD9CB",
    "药事服务": "E8DEEF",
    "公共服务": "F5D1CC",
    "医护工作": "D5DFEF",
    "后勤设备": "E5E6DF",
    "门厅与集散": "D4E9F5",
    "公共交通": "EAF3F8",
    "后场通道": "F4F2ED",
    "垂直交通": "CED5D7",
}
ACCENT = "A04F33"
HAIR = "7C8D96"
WIDTH = 2304


class Board(Canvas):
    def __init__(self, doc, title, code, note, height=1520):
        self.page = doc.new_page(width=WIDTH, height=height)
        self.shape = self.page.new_shape()
        for key, font in FONT.items():
            self.page.insert_font(fontname=key, fontbuffer=font.buffer)
        self.height = height
        self.text(54, 47, "MEDIPLAN    /    LAYOUT  15        +        门诊建筑首层研究", 19, SEA, True)
        self.text(51, 107, title, 43, INK, True, limit=1680)
        self.text(2250, 48, f"建筑方案研究      /      {len(doc):02}", 19, GREY, False, 1)
        self.text(2250, 103, code, 32, SEA, True, 1)
        self.line((53, 137), (2250, 137), SEA, 1.8)
        self.line((53, height - 78), (2250, height - 78), PALE, 1.7)
        self.text(53, height - 34, note, 20, INK, True, limit=1650)
        self.text(2250, height - 34, "研究方案   /   未做医疗工艺、结构及规范合规审查", 17, GREY, False, 1)


def draw_base(g, p, f, *, marks=True):
    for r in p["rooms"]:
        f.rect(g, r["box"], COLORS[zone(r)])
    for row in p["furniture"]:
        fixture(g, f, row)
    for poly in sh.get_parts(sh.geometry.shape(p["solid"])):
        for ring in (poly.exterior, *poly.interiors):
            g.shape.draw_polyline([f(t) for t in ring.coords])
        g.shape.finish(fill=hue("203239"), color=None, even_odd=True)
    for d in p["doors"]:
        symbol(g, d, f)
        if d["kind"] == "window":
            g.line(*map(f, d["segment"]), "A14162", max(2.1, f.s * 0.12))
    for c in p.get("grid", {}).get("columns", []):
        f.rect(g, c["box"], "172125")
    court = [r for r in p["rooms"] if r["id"] in ("court:w", "court:e")]
    if len(court) == 2:
        hull = sh.union_all([sh.box(*r["box"]) for r in court]).convex_hull
        void = hull - sh.union_all([sh.box(*r["box"]) for r in court])
        if void.area > 1:
            f.rect(g, void.buffer(-0.22).bounds, "F2F7EF")
            x, y = f(void.centroid.coords[0])
            g.text(x, y + 5, "庭   院", min(22, f.s * 0.85), "62855F", True, 0.5)
    if marks:
        for entry in portals(p):
            marker(g, f, entry, True)


def room_name(r):
    name = r["name"]
    if r["kind"] not in {"hall", "lobby"}:
        name = name.removeprefix(r["group"]) or name
    if r["kind"] == "corridor" and ":" in r["id"]:
        name = name.removeprefix(r["id"].split(":")[0]) or name
    return name.replace("普通诊室", "诊室")


def selected(p):
    # One representative per use, plus each local hall, never repeat arrays of dimensions.
    keys = set()
    seen = set()
    for r in p["rooms"]:
        use = r.get("use", r["kind"])
        if (
            r["kind"] in {"lobby", "hall", "vestibule"}
            or r["id"] == "pickup"
            or use not in seen
            and use
            in {
                "ordinary",
                "specialist",
                "expert",
                "imaging",
                "dispensing",
                "therapy",
                "nursing",
                "draw",
                "counter",
                "registration",
                "lab",
                "medicine_store",
                "weak_current",
            }
        ):
            keys.add(r["id"])
        seen.add(use)
    return keys


def fit_labels(g, f, p, info, detail=False):
    avoid = obstacle_boxes(p, f)
    show = selected(p)
    labels = {}
    for r in p["rooms"]:
        k = r["id"]
        x, y, u, v = r["clear"]
        a, b = f((x, v))
        c, d = f((u, y))
        w, h = c - a, d - b
        broad = r["kind"] in {"lobby", "hall", "vestibule"} or k == "pickup"
        corridor = r["kind"] == "corridor" and k != "pickup"
        name = room_name(r)
        color = GREY if corridor else INK
        primary = min(28 if detail else 20, f.s * (0.71 if broad else 0.57))
        if corridor:
            primary = min(16, primary)
        horizontal = w >= 0.6 * h
        if corridor and not horizontal and len(name) * primary * 1.18 < h * 0.9:
            words = list(name)
        elif len(name) >= 4 and w < primary * len(name) * 1.08 and h > primary * 3.2:
            j = (len(name) + 1) // 2
            words = [name[:j], name[j:]]
        else:
            words = [name]
        rows = [(s, 1, True, color) for s in words]
        if k in show and not corridor:
            rows.append((" × ".join(info["room_mm"][k]), 0.80, True, SEA))
        if not corridor and (broad or detail or min(w, h) > 48 or k in show):
            rows.append((f"{info['room_usable_m2'][k]:.1f} m²", 0.78, False, GREY))
        margin = min(2, 0.045 * min(w, h))
        obstacles = list(avoid[k])
        for i, j, o, l in info["columns_m"].values():
            if o > x and i < u and l > y and j < v:
                obstacles.append((*f((i, l)), *f((o, j))))
        # Candidate boxes stay in the finished room and avoid occupied footprints where possible.
        while True:
            glyph = max(FONT["CB" if bold else "CN"].text_length(t, fontsize=z) for t, z, bold, _ in rows)
            high = sum(1.28 * z for _, z, _, _ in rows)
            size = min(primary, (w - 2 * margin) / glyph, (h - 2 * margin) / high)
            if size >= min(10, primary * 0.74) or len(rows) <= len(words):
                break
            rows.pop()
        candidates = []
        for shrink in [1, 0.92, 0.82]:
            rw, rh = glyph * size * shrink, high * size * shrink
            for i in [0, 0.24, -0.24, 0.47, -0.47]:
                for j in [0, -0.24, 0.24, -0.47, 0.47]:
                    cx = (a + c) / 2 + i * (w - rw - 2 * margin)
                    cy = (b + d) / 2 + j * (h - rh - 2 * margin)
                    box = (cx - rw / 2, cy - rh / 2, cx + rw / 2, cy + rh / 2)
                    cover = sum(
                        max(0, min(o, box[2]) - max(m, box[0])) * max(0, min(l, box[3]) - max(n, box[1]))
                        for m, n, o, l in obstacles
                    )
                    cost = cover / (rw * rh) + 0.016 * (i * i + j * j) + 0.095 * (1 - shrink)
                    candidates.append((cost, cx, cy, box, size * shrink))
        _, cx, cy, box, size = min(candidates)
        yy = box[1]
        for t, z, bold, tone in rows:
            g.text(cx, yy + 0.98 * z * size, t, size * z, tone, bold, 0.5)
            yy += 1.28 * size * z
        labels[k] = {"box": list(box), "lines": [t for t, *_ in rows], "size": size}
    return labels


def spaced(values, dist):
    points = sorted(set(values))
    if len(points) < 2:
        return points
    chosen = [points[0]]
    for point in points[1:-1]:
        if point - chosen[-1] >= dist and points[-1] - point >= dist:
            chosen.append(point)
    return chosen + [points[-1]]


def perimeter(g, f, p, info, units):
    x, y, u, v = info["bounds_m"]
    a, b = f((x, v))
    c, d = f((u, y))
    chains = {}
    for axis in (0, 1):
        vert = axis == 1
        key = "xy"[axis]

        def project(z, vert=vert):
            return f((0, z))[1] if vert else f((z, 0))[0]

        start = a if vert else b
        last = c if vert else d
        full = [y, v] if vert else [x, u]
        # Only project actual group endpoints and major traffic changes.
        values = [
            r["box"][i]
            for r in p["rooms"]
            if r["kind"] == "lobby" or r["name"] == "医疗主街"
            for i in (axis, axis + 2)
        ]
        values.extend(rect[i] for rect in units.values() for i in (axis, axis + 2))
        coords = spaced(values, 57 / f.s)
        axes = info["axes_m"][key]
        ids = {v: k for k, v in axes.items()}
        grid = spaced(ids, 59 / f.s)
        chains[key] = {"outside": full, "groups": coords, "axes": grid}

        def chain(seq, at, origin, strong=False, bubble=False, vert=vert, ids=ids, project=project):
            def pair(pos, edge):
                return (edge, pos) if vert else (pos, edge)

            for p1, p2 in pairwise(seq):
                i, j = sorted([project(p1), project(p2)])
                dimension(g, i, j, at, mm(p2 - p1), vert, bold=strong, tone=INK if strong else GREY)
            for z in seq:
                value = project(z)
                sign = 1 if at > origin else -1
                g.line(pair(value, origin), pair(value, at + sign * 9), HAIR, 0.65)
                if bubble:
                    g.line(pair(value, at + 9), pair(value, at + 18), HAIR, 0.7)
                    i, j = pair(value, at + 32)
                    g.dot((i, j), 14, BASE, INK)
                    g.text(i, j + 5, ids[z], 14, INK, True, 0.5)

        chain(full, start - 92, start - 78, True)
        chain(coords, start - 52, start - 38)
        chain(grid, last + 67, last + 44, bubble=True)
    return chains


def side(g, p, info, data, f):
    left, right = 1815, 2249
    g.line((1780, 162), (1780, g.height - 105), PALE, 1.8)
    g.text(left, 200, "场地与入口", 25, INK, True)
    g.text(right, 200, "首层    /    北向上", 17, GREY, False, 1)
    entries = portals(p)
    keyplan(g, p, p["project"], (left, 226, right - 50, 424), entries)
    north(g, f, right - 24, 303)
    for i, e in enumerate(entries):
        y = 464 + 30 * i
        g.text(left, y, e.code + "    " + e.label, 17, e.color, True, limit=204)
        g.text(right, y, e.target, 17, INK, False, 1, 210)
    y += 45
    g.line((left, y - 23), (right, y - 23), PALE, 1.4)
    g.text(left, y + 11, "功能分区", 23, INK, True)
    for i, (label, color) in enumerate(COLORS.items()):
        a = left + (i % 2) * 223
        b = y + 52 + (i // 2) * 31
        g.rect(a, b - 14, a + 29, b + 1, color, HAIR, 0.45)
        g.text(a + 43, b, label, 17, INK)
    y += 258
    g.text(left, y, "墙内净距", 22, INK, True)
    g.text(right, y, "东西 × 南北    /    mm", 16, GREY, False, 1)
    lookup = {r["id"]: r for r in p["rooms"]}
    items = [k for k in ("lobby", "windlock", "pickup") if k in lookup]
    chosen = set()
    for r in p["rooms"]:
        if r["kind"] == "corridor" and r["id"] != "pickup":
            use = r["id"].split(":")[-1] if r["name"] != "医疗主街" else "主街"
            if use in {"主街", "side", "branch", "rail"} and use not in chosen:
                items.append(r["id"])
                chosen.add(use)
    for k in items:
        y += 32
        g.text(left, y, lookup[k]["name"], 17, GREY, limit=198)
        g.text(right, y, " × ".join(info["room_mm"][k]), 18, SEA, True, 1)
    y += 57
    g.text(left, y, "组团范围", 22, INK, True)
    g.text(right, y, "外侧墙轴包络    /    mm", 16, GREY, False, 1)
    for group, (x0, y0, x1, y1) in data["units"].items():
        y += 29
        g.text(left, y, group, 17, GREY)
        g.text(right, y, mm(x1 - x0) + " × " + mm(y1 - y0), 17, INK, True, 1)
    y += 55
    g.line((left, y - 24), (right, y - 24), PALE, 1.4)
    for line in (
        "总尺寸量至外墙外缘，内圈标示组团和厅街分段。",
        "下方与右侧标主要定位轴，轴号可间隔选取。",
        "房间以墙内面量距，面积扣除柱脚。",
    ):
        g.text(left, y, line, 16, GREY, limit=430)
        y += 27
    if y > g.height - 67:
        raise ValueError("Sidebar overflow")
    length = next(d for d in [20000, 10000, 5000, 2000] if d / 1000 * f.s < 330)
    for i in range(4):
        g.rect(
            left + i * length * f.s / 4000,
            y + 25,
            left + (i + 1) * length * f.s / 4000,
            y + 30,
            INK if i % 2 == 0 else BASE,
            INK,
            0.6,
        )
    g.text(left, y + 19, "0", 13, GREY)
    g.text(left + length / 1000 * f.s, y + 19, str(length) + " mm", 14, GREY, False, 1)


def sheet(doc, label, title, code, note):
    p = issued(label)["plan"]
    return issue_sheet(doc, p, title, code, note)


def issue_sheet(doc, p, title, code, note):
    info = measurements(p)
    data = schedule(p)
    x, y, u, v = info["bounds_m"]
    height = max(1670 + max(0, len(data["units"]) - 5) * 29, min(2460, round(1460 * (v - y) / (u - x) + 486)))
    g = Board(doc, title, code, note, height)
    f = View((x, y, u, v), (168, 271, 1632, height - 229))
    draw_base(g, p, f)
    labels = fit_labels(g, f, p, info)
    edges = perimeter(g, f, p, info, data["units"])
    side(g, p, info, data, f)
    g.finish()
    return {"labels": labels, "chains": edges, "scale": f.s}


def export(plan, path):
    with pdf.open() as doc:
        issue_sheet(doc, plan, "门诊首层平面", "功能与尺寸", "尺寸单位为毫米，面积单位为平方米。")
        doc.subset_fonts()
        doc.save(str(path), garbage=4, deflate=True)
