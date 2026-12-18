"""Vector plates. No changes to adopted geometry, openings or witnesses."""

from functools import lru_cache
from shapely import union_all, Polygon
from experiments.layout07_atlas import Sheet, transform, TEAL, MUTE, FAINT
from experiments.layout07bf.drawing import north, site, scale_bar, ROLES
from experiments.layout07bf.run import get
from experiments.layout08.atlas import plan, HEADER, RED, WALL, WAIT, SERVICE
from tools.layout_design import polygon
from tools.layout09.integrity import slots
from . import OUT

WARM = "F8E7CE"
CUT = "E98069"
GREY = "F2F5F4"
DARK = "163C45"
FOOT = "合成委托   /   单层净空间，未计墙厚、结构和设备管井。青色短线为实测开口，紫线为服务窗口。"


class Plate(Sheet):
    def text(self, x, y, txt, *args, **kwargs):
        if txt != "院":
            super().text(x, y, txt, *args, **kwargs)

    def poly(self, p, mapper, fill, *args, **kwargs):
        super().poly(p, mapper, "E8E4DA" if fill == "E3ECD8" else fill, *args, **kwargs)

    def head(self, tag, title, desc, footer=FOOT, chapter="整 体 生 成"):
        self.rect(0, 0, 1500, 6, TEAL)
        self.text(44, 44, "MEDIPLAN      /      LAYOUT 09        +        " + chapter, 14, TEAL, True)
        self.text(44, 90, title, 33, HEADER, True, w=1130)
        self.text(44, 125, desc, 16, MUTE, w=1400)
        self.text(1456, 54, tag, 24, HEADER, True, 1)
        self.text(1456, 90, f"建筑整体性      /      {self.p.number + 1:02}", 14, MUTE, False, 1)
        for y in (145, 945):
            self.line([(44, y), (1456, y)], FAINT, 1)
        self.text(44, 975, footer, 13, MUTE, w=1220)
        self.text(1456, 975, "空间研究      /      2026.12", 13, TEAL, True, 1)


@lru_cache(50)
def read(k, v):
    root = OUT / ("fresh" if k.startswith("Y") else "known") / k / v
    if k == "X08-B":
        root = OUT / "sensitivity" / "X08" / v
    if not (root / "r01.json").exists():
        return None
    c = get(root / "input.json")
    r = get(root / "r01.json")
    d = get(root / "drawing.json")
    audit = get(root / "audit.json")
    return (c, r["floor"], r["metrics"], d["assessment"], d["service"], d["paths"], audit["independent"])


def outline(bundle):
    return union_all([polygon(z) for z in bundle[1]["spaces"]])


def render(sh, bundle, frame, mode, shadow=False):
    mass = outline(bundle)
    sc, pt = transform(mass, *frame)
    if shadow:
        sh.poly(mass.convex_hull, pt, WARM, "D5AA76", 0.8)
        for g in slots(mass, 8):
            sh.poly(g, pt, CUT, RED, 0.8)
        for g in slots(mass, 4):
            sh.poly(g, pt, "C84931", "A53220", 1.15)
    plan(sh, bundle, frame, mode)
    for ring in mass.interiors:
        hole = Polygon(ring)
        for item in bundle[0]["project"].get("fixed_objects", []):
            g = polygon(item)
            if hole.covers(g):
                sh.poly(g, pt, "C0D7BE", "689570", 0.9)
                sh.text(*pt(*g.centroid.coords[0]), "固定物", 10, DARK, True, 0.5)
    return sc, mass


def full(doc, k, title, caption, mode="rooms"):
    bundle = read(k, "09")
    if not bundle:
        return
    c, f, m, a, s, paths, r = bundle
    sh = Plate(doc)
    sh.head(f"{k}     /     {r['rooms']} 间", title, caption)
    sc, mass = render(sh, bundle, (46, 165, 1072, 718), mode)
    scale_bar(sh, 48, 919, sc)
    north(sh, 1098, 897)
    sh.rect(1156, 161, 1456, 931, GREY)
    site(sh, c, (1184, 178, 244, 179), a["audit"]["openings"], mass)
    sh.text(1306, 383, "红线   /   退界   /   建筑与室外接近线", 12, MUTE, False, 0.5)
    rows = [
        ("任务书房间   /   总空间", f"{r['rooms']}   /   {m['instances']}"),
        ("诊室试摆   /   总候诊席", f"{m['fit']}   /   {sum(m['seats'])}"),
        ("外侧 6 m 无遮挡诊室", f"{r['clear6']}  间"),
        ("最长同线   /   纯诊室", f"{r['longest']}   /   {r['clinic_longest']}  间"),
        ("凸包覆盖率", f"{r['hull_fill']:.1%}"),
        ("跨区共界占比", f"{r['interface_ratio']:.1%}"),
        ("8 m 内对向槽", f"{r['slit8']:.2f}  m²"),
        ("交通面积占比", f"{m['traffic_share']:.1%}"),
        ("普通往返中位", f"{m['median_m']:.1f}  m"),
        ("普通最远往返", f"{m['longest_m']:.1f}  m"),
        ("加挂号取药最长", f"{m['extended']['longest_m']:.1f}  m" if m.get("extended") else "未测"),
    ]
    for i, (key, value) in enumerate(rows):
        y = 425 + i * 31
        if i in (0, 4, 8):
            sh.line([(1179, y - 22), (1433, y - 22)], "D2DCD9", 0.8)
        sh.text(1179, y, key, 14, MUTE)
        sh.text(1433, y, value, 15, TEAL if i in (4, 5, 6) else DARK, True, 1)
    legends = [
        (WAIT, "候诊与可摆席位"),
        (SERVICE, "挂号、药房、取药"),
        ("C8D3DF", "员工、后勤及受控通道"),
        ("E8E4DA", "内孔，绿色部分为固定物"),
    ]
    if mode == "route":
        legends = [
            (RED, "最远患者去程"),
            (ROLES["staff"], "最长员工单程"),
            (ROLES["logistics"], "最长后勤单程"),
        ]
    sh.line([(1179, 760), (1433, 760)], FAINT, 0.8)
    for i, (color, key) in enumerate(legends):
        sh.rect(1181, 781 + i * 30, 1198, 793 + i * 30, color)
        sh.text(1210, 793 + i * 30, key, 13, WALL)
    sh.text(
        1180,
        913,
        "另选案，不计入首案对照。" if k == "X08-B" else "尺寸与测距均为米，按发布首案绘制。",
        12,
        MUTE,
    )


def compare(doc, k, title, explain):
    sh = Plate(doc)
    sh.head(
        k + "     /     08 → 09",
        title,
        explain,
        "同题同尺   /   沙色为凸包与外轮廓的差，浅红为净宽 4 至 8 m 的对向槽，深红为 4 m 以内。灰褐为内孔，绿色为其中的固定物。",
        "同 题 对 照",
    )
    choices = [read(k, v) for v in ("08", "09")]
    s = min(transform(outline(b), 0, 0, 653, 485)[0] for b in choices if b)
    sh.line([(750, 168), (750, 924)], FAINT, 0.85)
    for i, b in enumerate(choices):
        x = 46 + i * 722
        sh.text(
            x,
            193,
            ["08    /    局部组团优先", "09    /    共界与容量联立"][i],
            21,
            TEAL if i else MUTE,
            True,
        )
        if not b:
            sh.text(x + 20, 435, "没有通过发布的候选", 20, RED, True)
            continue
        r = b[-1]
        m = b[2]
        sh.text(x + 667, 191, f"{r['rooms']} 间房    ·    {m['clinics']} 间诊室", 15, MUTE, False, 1)
        a, c, d, e = outline(b).bounds
        w, h = (d - a) * s, (e - c) * s
        render(sh, b, (x + 334 - w / 2, 463 - h / 2, w, h), "rooms", True)
        scale_bar(sh, x + 5, 737, s)
        north(sh, x + 648, 718)
        sh.rect(x, 762, x + 674, 927, "F6F6F2" if i == 0 else "EEF5F2")
        rows = [
            ("4 m 内槽   /   8 m 内槽", f"{r['slit4']:.2f}   /   {r['slit8']:.2f} m²"),
            ("外凹   /   内孔", f"{r['open']:.1f}   /   {r['inside']:.1f} m²"),
            ("凸包覆盖   /   增周", f"{r['hull_fill']:.1%}   /   {r['excess']:.1%}"),
            ("跨区共界占比", f"{r['interface_ratio']:.1%}"),
            ("交通占比   /   同线四间以上", f"{m['traffic_share']:.1%}   /   {r['row4']:.1%}"),
            ("6 m 无遮挡   /   全部诊室", f"{r['clear6']}   /   {m['clinics']}"),
            ("往返中位   /   最远", f"{m['median_m']:.1f}   /   {m['longest_m']:.1f} m"),
            ("厅边分诊   /   直连诊室", f"{r['nurses']}   /   {m['direct_hall']}"),
        ]
        for j, (name, val) in enumerate(rows):
            p = x + 15 + 335 * (j // 4)
            y = 793 + 37 * (j % 4)
            sh.text(p, y, name, 13.3, MUTE)
            sh.text(p + 307, y, val, 14, RED if j == 0 and r["slit8"] else DARK, True, 1)
