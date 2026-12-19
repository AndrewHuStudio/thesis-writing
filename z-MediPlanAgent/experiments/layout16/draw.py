"""Print plans use the final metric geometry, including door cutouts and facade glazing."""

from math import cos, dist, pi, sin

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
from experiments.layout12.draw_symbols import fixture, marker, portals
from experiments.layout14.batch import read
from experiments.layout14.draw_dims import measurements, mm
from experiments.layout15.draw import fit_labels, perimeter
from tools.layout15.measure import extents, schedule, zone

from .survey import BASE as FOLDER

PALETTE = {
    "门诊诊疗": "D5EAE2",
    "候诊与分诊": "FCE7AF",
    "急诊中心": "F6CAB8",
    "医学影像": "C8DCEF",
    "检验中心": "D7D6F0",
    "药房": "EED1E0",
    "住院联系": "E1E8BC",
    "便民服务": "F8E2CA",
    "医护工作": "D5E1EA",
    "后勤运维": "E7E5DE",
    "公共交通": "EEF4F8",
    "后场通道": "F5F2EB",
    "大厅门厅": "D5E8F4",
    "垂直交通": "CCD3D7",
}
ROLE = {"emergency": "急诊", "ambulance": "急救", "inpatient": "住院联系"}
FORM = {
    "cross": "入口双翼",
    "ring": "围院分区",
    "bridge": "庭院连桥",
    "court": "折廊双院",
    "twin": "内候诊双院",
    "linked": "后场串联",
}


def issued(name):
    return read(FOLDER / "issued" / (name + ".json"))


class Board(Canvas):
    def __init__(self, doc, title, tag, note, height=1620):
        self.page = doc.new_page(width=2304, height=height)
        self.shape = self.page.new_shape()
        for k, font in FONT.items():
            self.page.insert_font(fontname=k, fontbuffer=font.buffer)
        self.height = height
        self.rect(54, 30, 67, 44, SEA)
        self.text(81, 45, "MEDIPLAN    /    LAYOUT 16       综合医院首层研究", 19, SEA, True)
        self.text(52, 108, title, 43, INK, True, limit=1640)
        self.text(2250, 45, f"建筑方案     /     {len(doc):02}", 18, GREY, False, 1)
        self.text(2250, 105, tag, 28, SEA, True, 1)
        self.line((54, 137), (2250, 137), SEA, 1.7)
        self.line((54, height - 78), (2250, height - 78), PALE, 1.6)
        self.text(54, height - 34, note, 20, INK, True, limit=1640)
        self.text(2250, height - 34, "研究方案    /    未经医疗工艺、结构及规范合规审查", 17, GREY, False, 1)


def tint(r):
    g = r["group"]
    if g in ("急诊中心", "医学影像", "检验中心", "住院联系", "药房"):
        return g
    t = zone(r)
    if t in PALETTE:
        return t
    if t in ("分科候诊", "分诊护理"):
        return "候诊与分诊"
    if t in ("公共服务", "门厅与集散"):
        return "便民服务" if t == "公共服务" else "大厅门厅"
    if t == "后勤设备":
        return "后勤运维"
    if t == "治疗与医技" and g == "共享医技":
        return "医学影像"
    return "门诊诊疗"


def garden(g, p, f, labels):
    envelope = sh.union_all([sh.box(*r["box"]) for r in p["rooms"]])
    for ring in envelope.interiors:
        fill = sh.Polygon(ring).buffer(-0.32, join_style="mitre")
        if fill.area < 26 or fill.geom_type != "Polygon":
            continue
        g.path([f(pt) for pt in fill.exterior.coords], "CADACD", 0.6, "F0F5EF", True)
        x, y, u, v = fill.bounds
        for i, (a, b) in enumerate(
            [(0.17, 0.45), (0.26, 0.68), (0.77, 0.35), (0.84, 0.67), (0.69, 0.71), (0.27, 0.26)]
        ):
            ctr = x + (u - x) * a, y + (v - y) * b
            radius = min(1.9, 0.16 * (v - y), 0.12 * (u - x)) * (1 + 0.12 * cos(i * 4))
            if not fill.covers(sh.Point(ctr).buffer(radius)):
                continue
            cx, cy = f(ctr)
            leaves = []
            for j in range(40):
                t = 2 * pi * j / 40
                size = radius * f.s * (0.92 + 0.075 * sin(8 * t + i))
                leaves.append((cx + size * cos(t), cy + size * sin(t)))
            g.path(leaves, "A4BDA5", 0.68, ["DBEAD6", "E4EFDB", "D0E4D6"][i % 3], True)
            g.dot((cx, cy), 0.055 * radius * f.s, "82A68D")
        if labels:
            cx, cy = f(fill.representative_point().coords[0])
            g.text(cx, cy + 4, "内  庭", min(20, f.s * 0.84), "507E65", True, 0.5)


def base(g, p, f, marks=True, quiet=False):
    garden(g, p, f, marks)
    for r in p["rooms"]:
        f.rect(
            g, r["box"], PALETTE[tint(r)] if not quiet else "F2F5F6" if r["kind"] == "corridor" else "FCFBF8"
        )
    if not quiet:
        for row in p["furniture"]:
            fixture(g, f, row)
            if row.get("device") in ("ct", "mr"):
                a, b, c, d = row["box"]
                g.dot(f(((a + c) / 2, (b + d) / 2)), min(c - a, d - b) * f.s * 0.3, "F6FAFC", "607D96")
    for poly in sh.get_parts(sh.geometry.shape(p["solid"])):
        for ring in (poly.exterior, *poly.interiors):
            g.shape.draw_polyline([f(t) for t in ring.coords])
        g.shape.finish(fill=hue("1D3139" if not quiet else "88979D"), color=None, even_odd=True)
    for d in p["doors"]:
        if not quiet:
            symbol(g, d, f)
        if d["kind"] == "window":
            g.line(*map(f, d["segment"]), "AB3A55", max(1.6, f.s * 0.13))
    for w in p.get("windows", []):
        a, b = map(f, w["segment"])
        g.line(a, b, BASE, 0.27 * f.s)
        for k in [-0.09, 0, 0.09]:
            dx, dy = (k * f.s, 0) if a[0] == b[0] else (0, k * f.s)
            g.line((a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), "315B69", max(0.32, f.s * 0.034))
    for c in p["grid"]["columns"]:
        f.rect(g, c["box"], "112127" if not quiet else "546A70")
    if marks:
        entries = portals(p)

        def offset(e, n):
            x, y = f(e.pos)
            dx, dy = e.normal
            return x - dx * n, y + dy * n

        positions = [offset(e, 27) for e in entries]
        for i, e in enumerate(entries):
            if all(j == i or dist(positions[i], q) > 23 for j, q in enumerate(positions)):
                marker(g, f, e, True)
                continue
            # A re-entrant corner can put two tags in the very same location.
            marker(g, f, e, False)
            tag = offset(e, 46)
            g.line(offset(e, 11), tag, e.color, 1.1)
            g.dot(tag, 10.5, e.color, BASE)
            g.text(tag[0], tag[1] + 3.9, e.code, 10.8, BASE, True, 0.5)


def sidebar(g, r, f, info, data):
    p = r["plan"]
    view = r["review"]
    left, right = 1812, 2250
    g.line((1776, 162), (1776, g.height - 104), PALE, 1.5)

    def band(y, title, note=""):
        g.line((left, y - 34), (right, y - 34), PALE, 1.5)
        g.text(left, y, title, 23, INK, True)
        if note:
            g.text(right, y, note, 16, GREY, False, 1, 253)

    def row(y, title, note, color=GREY):
        g.text(left, y, title, 17, color, False, limit=206)
        g.text(right, y, note, 17, INK, True, 1, 216)

    g.text(left, 192, "场地与出入口", 24, INK, True)
    entries = portals(p)
    gates = p["project"]["layout_site"]["entrance_anchors"]
    g.text(
        right,
        192,
        f"{len({tuple(a['point']) for a in gates})} 个场地入口  /  {len(entries)} 道外门",
        16,
        GREY,
        False,
        1,
    )
    keyplan(g, p, p["project"], (left, 212, right - 48, 412), entries)
    north(g, f, right - 24, 264)
    proposed = set(r["organization"]["proposed"])
    y = 416
    for e in entries:
        y += 28
        row(
            y,
            e.code + "    " + ROLE.get(e.role, e.label) + ("  *" if e.key in proposed else ""),
            e.target,
            e.color,
        )
    y += 33
    g.text(left, y, "空心为场地入口，实心为建筑外门。* 为增设外门。", 15, GREY, limit=438)
    y += 66
    band(y, "功能分区", "黑色为柱，红线为交接窗")
    used = {tint(room) for room in p["rooms"]}
    for i, name in enumerate(k for k in PALETTE if k in used):
        a, b = left + i % 2 * 224, y + 40 + i // 2 * 30
        g.rect(a, b - 15, a + 28, b + 1, PALETTE[name], "A8B6B7", 0.55)
        g.text(a + 42, b, name, 17, INK)
    y = b + 66
    band(y, "首层任务", f"墙内扣柱净面积合计  {view['metrics']['area_m2']:,.0f} m²")
    for level, depts in view["vertical"].items():
        if not depts:
            continue
        y += 30
        row(
            y,
            f"{level}F   /   {'本图' if level == '1' else '需求分配'}",
            f"{len(depts)} 科    {sum(depts.values())} 间诊室",
        )
    y += 65
    band(y, "墙内净距", "东西 × 南北    /    mm")
    selected = [
        "lobby",
        "windlock",
        "pickup",
        "west:walk",
        "urgent:door",
        "diagnostic",
        "transfer:door",
        "sample:wait",
    ]
    for k in selected:
        if k not in data["rooms"]:
            continue
        y += 29
        row(y, data["rooms"][k]["name"], " × ".join(info["room_mm"][k]))
    y += 63
    band(y, "门诊组团", "外围墙轴包络    /    mm")
    for group, (x, a, u, b) in data["units"].items():
        y += 29
        row(y, group, mm(u - x) + " × " + mm(b - a))
    y += 51
    for s in (
        "总尺寸量至外墙，内圈为组团和厅街分段。",
        "下侧与右侧选标主要轴号及定位尺寸。",
        "图中尺寸以毫米计，房间面积扣除柱脚。",
    ):
        g.text(left, y, s, 16, GREY)
        y += 26
    if y > g.height - 125:
        raise ValueError(("sidebar", y, g.height))
    y = g.height - 114
    meters = next(k for k in (20, 10, 5, 2) if k * f.s < 354)
    for i in range(4):
        g.rect(
            left + i * meters * f.s / 4,
            y,
            left + (i + 1) * meters * f.s / 4,
            y + 6,
            INK if i % 2 == 0 else BASE,
            INK,
            0.7,
        )
    g.text(left, y - 7, "0", 14, GREY)
    g.text(left + meters * f.s, y - 7, f"{meters} m", 14, GREY, False, 1)


def sheet(doc, name, title, note):
    r = issued(name)
    p = r["plan"]
    info = measurements(p)
    data = schedule(p)
    x, y, u, v = info["bounds_m"]
    height = max(
        1810 + 26 * (len(portals(p)) - 6) + 30 * len(data["units"]),
        min(2660, round(1460 * (v - y) / (u - x) + 510)),
    )
    tag = FORM[p["params"]["form"]] if not r["case"]["compact"] else "独立诊区"
    g = Board(doc, title, f"01 F     /     {tag}", note, height)
    f = View((x, y, u, v), (175, 279, 1630, height - 233))
    base(g, p, f)
    labels = fit_labels(g, f, p, info, detail=True)
    groups = dict(data["units"])
    for key in ("急诊中心", "医学影像", "住院联系", "检验中心", "后勤运维", "药房"):
        block = [a for a in p["rooms"] if a["group"] == key]
        if block:
            groups[key] = extents(block)
    chains = perimeter(g, f, p, info, groups)
    sidebar(g, r, f, info, data)
    g.finish()
    return {"labels": labels, "chains": chains, "scale": f.s, "page": len(doc)}
