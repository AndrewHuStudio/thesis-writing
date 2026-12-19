"""Print plans use the final metric geometry, including door cutouts and facade glazing."""

from math import cos, pi, sin

from experiments.layout10.draw import (
    BASE,
    FONT,
    GREY,
    INK,
    PALE,
    SEA,
    Canvas,
    View,
)
from experiments.layout12.draw import keyplan
from experiments.layout12.draw_symbols import portals
from experiments.layout14.draw_dims import measurements, mm
from experiments.layout15.draw import fit_labels, perimeter
from experiments.layout16.draw import PALETTE, ROLE, base, tint
from tools.layout15.measure import extents, schedule

from .analysis import issued


class Board(Canvas):
    def __init__(self, doc, title, tag, note, height=1620):
        self.page = doc.new_page(width=2304, height=height)
        self.shape = self.page.new_shape()
        for k, font in FONT.items():
            self.page.insert_font(fontname=k, fontbuffer=font.buffer)
        self.height = height
        self.rect(54, 30, 67, 44, SEA)
        self.text(81, 45, "MEDIPLAN    /    LAYOUT 17       医疗建筑首层平面", 19, SEA, True)
        self.text(52, 108, title, 43, INK, True, limit=1640)
        self.text(2250, 45, f"建筑方案     /     {len(doc):02}", 18, GREY, False, 1)
        self.text(2250, 105, tag, 28, SEA, True, 1)
        self.line((54, 137), (2250, 137), SEA, 1.7)
        self.line((54, height - 78), (2250, height - 78), PALE, 1.6)
        self.text(54, height - 34, note, 20, INK, True, limit=1640)
        self.text(2250, height - 34, "研究方案    /    未经医疗工艺、结构及规范合规审查", 17, GREY, False, 1)


def arrow(g, r, x, y):
    # Drawings use a local orthogonal basis. Keep the original site north visible.
    angle = r["case"].get("basis", {}).get("ccw_deg", 0) * pi / 180
    dx, dy = sin(angle), -cos(angle)
    g.dot((x, y), 16, BASE, "AEC0BD")
    g.path(
        [
            (x + 16 * dx, y + 16 * dy),
            (x - 10 * dx + 6 * dy, y - 10 * dy - 6 * dx),
            (x, y),
            (x - 10 * dx - 6 * dy, y - 10 * dy + 6 * dx),
        ],
        INK,
        1.1,
        BASE,
        True,
    )
    g.path(
        [(x + 16 * dx, y + 16 * dy), (x - 10 * dx + 6 * dy, y - 10 * dy - 6 * dx), (x, y)], INK, 1, INK, True
    )
    g.text(x + 31 * dx, y + 31 * dy + 5, "N", 16, INK, True, 0.5)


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
    arrow(g, r, right - 25, 270)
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
    band(y, "墙内净距", "图面横向 × 纵向    /    mm")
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
    metrics = r["facts"]
    g.text(
        left,
        y + 24,
        f"室内往返  {metrics['walks_m']:.1f} m     /     交通净面积占比  {metrics['circulation']:.1%}",
        16,
        SEA,
        True,
        limit=435,
    )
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
    return plan_sheet(doc, issued(name), title, note)


def plan_sheet(doc, r, title, note):
    p = r["plan"]
    info = measurements(p)
    data = schedule(p)
    x, y, u, v = info["bounds_m"]
    height = max(
        1890 + 29 * (len(portals(p)) - 6) + 30 * len(data["units"]),
        min(2660, round(1460 * (v - y) / (u - x) + 510)),
    )
    tag = f"{len(r['case']['departments'])} 科   /   {r['facts']['clinic_count']} 间诊室"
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
