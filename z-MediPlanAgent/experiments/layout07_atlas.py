"""Architectural atlas drawn directly from formal polygons, verified openings and furniture."""

import sys
from functools import lru_cache
import pymupdf as pdf
from shapely import box, union_all, Polygon
from core.workspace import ROOT as SOURCE
from experiments.layout07_review import ROOT, records, get, check
from tools.layout_design import polygon

OUT = SOURCE / "../docs/layout/layout07A"
INK = "1F3341"
MUTE = "566D78"
FAINT = "CBD4D6"
TEAL = "006F69"
RED = "C3472C"
WHITE = "FFFFFF"
SAND = "F7F4ED"
ZONE = {"A": "D7ECE6", "B": "DDEAF8", "C": "F7E3D7"}
ACCENTS = {"A": "257966", "B": "406898", "C": "AB5938"}
FACES = ["C:/Windows/Fonts/Deng.ttf", "C:/Windows/Fonts/Dengb.ttf"]
FONTS = [pdf.Font(fontfile=f) for f in FACES]
DESCRIPTION = {"gate": "穿厅", "mixed": "厅边接诊", "bypass": "旁路", "cross": "横向入厅"}
SITES = {
    "M": "南入口  /  110 × 84 m",
    "N": "西入口  /  L 形可建区与固定庭院",
    "H": "北入口  /  固定庭院与增量任务",
}


@lru_cache(None)
def rgb(color):
    return tuple(int(color[i : i + 2], 16) / 255 for i in (0, 2, 4))


class Sheet:
    def __init__(self, doc):
        self.p = doc.new_page(width=1500, height=1000)
        for i, font in enumerate(FACES):
            self.p.insert_font(fontname="deng" + str(i), fontfile=font)

    def text(self, x, y, txt, size=14, col=INK, b=False, align=0, w=None):
        txt = str(txt)
        length = FONTS[int(b)].text_length(txt, fontsize=size)
        if w and length > w:
            size *= w / length
            length = w
        self.p.insert_text(
            (x - align * length, y), txt, fontsize=size, fontname="deng" + str(int(b)), color=rgb(col)
        )

    def line(self, points, col=INK, w=1):
        self.p.draw_polyline(points, color=rgb(col), width=w, lineJoin=1)

    def rect(self, x, y, u, v, fill, col=None, w=1):
        self.p.draw_rect(pdf.Rect(x, y, u, v), fill=rgb(fill), color=rgb(col) if col else None, width=w)

    def poly(self, p, mapper, fill, col=INK, w=1):
        pts = [mapper(*z) for z in p.exterior.coords]
        self.p.draw_polyline(pts, fill=rgb(fill) if fill else None, color=rgb(col), width=w, closePath=True)

    def dot(self, point, r, color):
        self.p.draw_circle(point, r, fill=rgb(color), color=None)


def transform(shape, x, y, w, h):
    a, b, c, d = shape.bounds
    s = min(w / (c - a), h / (d - b))
    return s, lambda u, v: (x + w / 2 + (u - (a + c) / 2) * s, y + h / 2 - (v - (b + d) / 2) * s)


def fill(row):
    kind = row["type"]
    if kind == "hall":
        return "F8D791"
    if kind == "corridor":
        return SAND
    if kind == "entrance":
        return "CCE5CE"
    if kind in ("registration", "pharmacy", "pharmacy_counter"):
        return "E8DDF2"
    return ZONE.get(row["group_id"], "F0F2F4")


def room_name(z):
    raw = z["name"]
    if z["type"] == "entrance":
        return "入口"
    if z["type"] == "corridor":
        return raw.replace("公共交通", "主廊")
    if z["type"] == "hall":
        return raw
    title = raw
    for g in ("全科", "内科", "妇儿"):
        title = title.removeprefix(g)
    if z["type"] == "consultation":
        return z["group_id"] + ("初" if title.startswith("初") else "诊") + z["id"].split(":")[-1]
    return title.replace("取药窗口区", "取药").replace("门诊药房", "药房")


def diagram(sh, data, frame, small=False):
    f, t, p, a, s = data
    shapes = {r["id"]: polygon(r) for r in f["spaces"]}
    mass = union_all(list(shapes.values()))
    sc, pt = transform(mass, *frame)
    rmap = {r["id"]: r for r in a["audit"]["spaces"]}
    for k, g in shapes.items():
        sh.poly(g, pt, fill(rmap[k]), INK, 0.48 if small else 0.94)
    sh.poly(mass, pt, None, INK, 1.1 if small else 2)
    for inner in mass.interiors:
        yard = Polygon(inner)
        sh.poly(yard, pt, "DEEDD6" if yard.area > 30 else WHITE, INK, 1.2)
        if not small and yard.area > 30:
            x, y = pt(yard.centroid.x, yard.centroid.y)
            sh.text(x, y - 4, "露天庭院", 14, TEAL, True, 0.5)
            sh.text(x, y + 15, f"{yard.area:.1f} m²", 13, TEAL, False, 0.5)
    if not small:
        for k, d in a["furniture"].items():
            for itm in [*d["items"].values(), d["zones"]["basin"]]:
                sh.poly(box(*itm), pt, "F8FBFA", "749392", 0.53)
        for d in a["waiting"].values():
            for itm in d["seats"]:
                sh.poly(box(*itm), pt, "FFF9E9", "B78134", 0.66)
    for door in a["audit"]["openings"]:
        pts = [pt(*z) for z in door["segment_m"]]
        if not small:
            sh.line(pts, WHITE, 3.5)
            sh.line(pts, TEAL, 1.7)
        if door["to_id"] is None:
            (x, y), (u, v) = pts
            sh.dot(((x + u) / 2, (y + v) / 2), 3.2 if small else 5, RED)
    longest = max(s["records"], key=lambda r: r["length_m"])
    if not small:
        for leg in longest["legs"][:2]:
            pts = [pt(*z) for z in leg["points"]]
            if len(pts) > 1:
                sh.line(pts, RED, 1.65)
        for leg in longest["legs"][:2]:
            sh.dot(pt(*leg["points"][-1]), 3, RED)
        for k, g in shapes.items():
            row = rmap[k]
            x, y = pt(*row["label_point_m"])
            u, v, i, j = g.bounds
            w = (i - u) * sc
            h = (j - v) * sc
            title = room_name(row)
            size = min(14, sc * 0.79)
            clinical = row["type"] == "consultation"
            common = row["type"] in ("hall", "corridor", "entrance")
            if k in (longest["clinic"], longest["hall"]):
                if clinical:
                    y -= size * 0.9
                elif w >= h:
                    y -= size * 1.28
                else:
                    x += size * 1.22
            if common:
                if not g.equals(g.envelope):
                    continue
                size = min(size * 1.14, 16)
                if w < h and w < 6 * size:
                    for index, char in enumerate(title):
                        base = y + (index - len(title) / 2 + 0.84) * size * 1.08
                        sh.text(x, base, char, size, INK, True, 0.5)
                    continue
            color = ACCENTS.get(row["group_id"], INK) if clinical else INK
            if clinical or common:
                sh.text(x, y + size * 0.32, title, size, color, True, 0.5, w * 0.93)
            else:
                sh.text(x, y - 1, title, size, INK, True, 0.5, w * 0.90)
                sh.text(
                    x, y + size * 1.03, f'{row["area_m2"]:.0f}', size * 0.86, MUTE, False, 0.5, w * 0.90
                )
    return sc, mass


def site(sh, data, mass):
    _, _, p, a, _ = data
    site = p["layout_site"]
    boundary = polygon(site["boundary"])
    _, pt = transform(boundary, 1174, 184, 257, 191)
    sh.poly(boundary, pt, WHITE, RED, 1.05)
    for v in site["buildable_areas"]:
        sh.poly(polygon(v), pt, "E8EEEA", "95A7A1", 0.8)
    for v in p["fixed_objects"]:
        sh.poly(polygon(v), pt, "ADCDAB", "7AAD7D", 0.85)
    sh.poly(mass, pt, TEAL, TEAL, 0.6)
    for inner in mass.interiors:
        sh.poly(Polygon(inner), pt, "C4DDB8", TEAL, 0.65)
    for d in a["audit"]["openings"]:
        if d.get("approach"):
            pts = [pt(*z) for z in d["approach"]["points_m"]]
            sh.line(pts, RED, 2.2)
            sh.dot(pts[0], 4, RED)
    sh.text(1440, 188, "N", 15, INK, True, 0.5)
    sh.line([(1440, 226), (1440, 197), (1434, 209), (1440, 205), (1446, 209), (1440, 197)], INK, 1.45)


def scale_bar(sh, s):
    x = 54
    sh.text(x, 881, "0", 13)
    for i in range(2):
        sh.rect(x + i * 5 * s, 890, x + (i + 1) * 5 * s, 895, INK if not i else WHITE, INK, 1)
        sh.text(x + (i + 1) * 5 * s, 881, "5" if not i else "10 m", 13, INK, False, 0.5)


def legend(sh, y):
    x = 52
    for col, label in [
        *zip(ZONE.values(), ["A  全科", "B  内科", "C  妇儿"]),
        ("E8DDF2", "挂号与药房"),
        ("F8D791", "候诊"),
        (SAND, "公共交通"),
    ]:
        sh.rect(x, y - 12, x + 19, y + 2, col, FAINT, 0.6)
        sh.text(x + 27, y, label, 14, INK, True)
        x += len(label) * 12 + 63


def header(sh, number, title, caption):
    sh.text(50, 44, "MEDIPLAN     /     LAYOUT 07-A       +       综合门诊空间组织研究", 15, TEAL, True)
    sh.text(50, 94, title, 33, INK, True)
    sh.text(1448, 45, f"图版   {number:02}", 15, MUTE, True, 1)
    sh.text(1448, 92, caption, 17, MUTE, False, 1)
    sh.line([(50, 119), (1450, 119)], INK, 1.3)


def footer(sh):
    sh.line([(50, 928), (1450, 928)], FAINT)
    sh.text(
        50,
        962,
        "单层米制几何试验    /    构造任务    /    未计墙厚，未核门扇、规范、流量及医患与洁污分流",
        14,
        MUTE,
    )
    sh.text(1449, 962, "M E D I P L A N     ·     2026.12", 14, TEAL, True, 1)


def label_for(name, m):
    if name == "06-side":
        return "Layout06   旁接候诊"
    if name == "06-gate":
        return "Layout06   穿厅入区"
    code = f"Layout07-A   方案 {name[3:]}"
    parts = "/".join(DESCRIPTION[m["mode"][i]] for i in "ABC")
    return code + ("    围院    " if m.get("court_m2") else "     ") + parts


def plan(doc, number, key, name, r, data, kind):
    sh = Sheet(doc)
    m = r["metrics"]
    header(sh, number, key + "    " + label_for(name, m), kind)
    sc, mass = diagram(sh, data, (52, 163, 1042, 653))
    sh.line([(1124, 145), (1124, 901)], FAINT)
    sh.text(1160, 157, SITES[key], 17, TEAL, True)
    site(sh, data, mass)
    sh.text(1160, 407, "红线   /   可建区   /   占地   /   到达路径", 14, MUTE)
    sh.line([(1160, 431), (1450, 431)], FAINT)
    x = m["extended"]
    sh.text(1160, 467, "室内往返距离", 18, INK, True)
    sh.text(1449, 467, "中位  /  最长   m", 14, MUTE, False, 1)
    rows = [
        ("候诊、到诊", f'{m["median_m"]:.1f}  /  {m["longest_m"]:.1f}'),
        ("含挂号、取药", f'{x["median_m"]:.1f}  /  {x["longest_m"]:.1f}'),
        ("室外接近", f'{m["exterior_approach_m"]:.1f} m'),
        ("空间实例  /  占地", f'{len(data[0]["spaces"])}  /  {m["occupied"]:.1f} m²'),
        ("交通面积占比", f'{m["traffic_share"]:.1%}'),
        ("通行图独立环数", str(m["cycles"])),
        ("候诊试排  A / B / C", "  /  ".join(map(str, m["seats"]))),
        ("诊室家具通过", f'{m["fit"]}  /  {m["clinics"]}'),
        ("临外墙诊室", f'{m["external_clinics"]}  /  {m["clinics"]}'),
        ("设备试排通过", f'{m["equipment"]-m["equipment_failed"]}  /  {m["equipment"]}'),
    ]
    for i, (k, v) in enumerate(rows):
        y = 506 + i * 40
        sh.text(1160, y, k, 16, MUTE)
        sh.text(1449, y, v, 19, TEAL if i < 2 else INK, True, 1)
    scale_bar(sh, sc)
    legend(sh, 858)
    sh.text(
        280,
        893,
        "红线为最长普通往返的去程，圆点为入口及停靠点。绿色短线为实测门洞。诊室均为 18 m²，其余房间标注净面积。",
        14,
        MUTE,
        w=827,
    )
    footer(sh)


def overview(doc, no, plans):
    sh = Sheet(doc)
    header(sh, no, "同一任务，三种组织取舍", "M    南入口    /    60 个空间实例    /    19 间诊室")
    legend(sh, 161)
    for i, (name, title, detail) in enumerate(
        [
            ("06-side", "Layout06    旁接候诊", "挂号和取药随全科布置"),
            ("07-05", "Layout07-A    专业选案 05", "入口共享服务，内科与妇儿厅边接诊"),
            ("07-10", "Layout07-A    综合排序首位 10", "两组厅边接诊，妇儿厅与区廊可分流"),
        ]
    ):
        x = 50 + i * 478
        r, d = plans[("M", name)]
        m = r["metrics"]
        sh.text(x, 226, title, 23, TEAL if i == 1 else INK, True)
        sh.text(x, 262, detail, 16, MUTE)
        diagram(sh, d, (x, 290, 431, 322), True)
        sh.line([(x, 643), (x + 432, 643)], FAINT)
        for j, (label, val) in enumerate(
            [
                ("含挂号取药的中位往返", f'{m["extended"]["median_m"]:.1f} m'),
                ("普通中位 / 最长往返", f'{m["median_m"]:.1f} / {m["longest_m"]:.1f} m'),
                ("交通占比", f'{m["traffic_share"]:.1%}'),
                ("临外墙诊室", f'{m["external_clinics"]} / 19'),
            ]
        ):
            y = 690 + 46 * j
            sh.text(x, y, label, 17, MUTE)
            sh.text(x + 430, y, val, 23, TEAL if j == 0 else INK, True, 1)
    sh.text(
        51,
        895,
        "各图按占地范围缩放，红点为入口。专业选案来自真实 Topology 发布记录，综合排序计入了公共服务绕行。",
        16,
        MUTE,
    )
    footer(sh)


def forms(doc, plans):
    sh = Sheet(doc)
    header(
        sh,
        2,
        "平行诊疗翼、三向分流与围院环廊",
        "同一南入口任务    /    三组完整平面    /    图中均为上北下南",
    )
    legend(sh, 161)
    for i, (name, title, detail) in enumerate(
        [
            ("07-08", "08    平行诊疗翼", "三组沿入口横廊排列，内侧诊室较多"),
            ("07-10", "10    三向分流", "全科退居北侧，内科与妇儿分列东西"),
            ("07-11", "11    围院环廊", "两侧接横向诊疗带，环廊围合露天庭院"),
        ]
    ):
        x = 50 + i * 478
        r, d = plans[("M", name)]
        m = r["metrics"]
        sh.text(x, 226, title, 23, TEAL, True)
        sh.text(x, 260, detail, 16, MUTE)
        diagram(sh, d, (x, 294, 431, 350), True)
        sh.line([(x, 679), (x + 432, 679)], FAINT)
        for j, (label, val) in enumerate(
            [
                ("占地 / 外包矩形", f'{m["fill"]:.1%}'),
                ("临外墙诊室", f'{m["external_clinics"]} / 19'),
                ("最长普通往返", f'{m["longest_m"]:.1f} m'),
            ]
        ):
            y = 727 + j * 46
            sh.text(x, y, label, 17, MUTE)
            sh.text(x + 430, y, val, 23, INK, True, 1)
    sh.text(
        51,
        895,
        "占地按空间并集计算。绿色留白为庭院，环廊内部绕行与房间通行图上的环分别统计。各图按占地范围缩放。",
        16,
        MUTE,
    )
    footer(sh)


def run(preview):
    OUT.mkdir(parents=True, exist_ok=True)
    doc = pdf.open()
    plans = {}
    for key in "M" if preview else "MNH":
        for name, r in records(ROOT, key):
            if preview and name not in ("06-side", "07-05", "07-10", "07-08", "07-11"):
                continue
            if key == "M" and name == "07-05":
                r = get(ROOT / "live2/recovery.json")
            data = check(ROOT, key, r)
            plans[key, name] = (r, data)
    overview(doc, 1, plans)
    forms(doc, plans)
    first = [
        ("M", "07-05"),
        ("M", "07-10"),
        ("M", "07-11"),
        ("M", "06-side"),
        ("M", "06-gate"),
        ("M", "07-02"),
        ("M", "07-01"),
        ("N", "07-10"),
        ("N", "07-11"),
        ("N", "06-side"),
        ("N", "06-gate"),
        ("H", "07-01"),
        ("H", "07-09"),
    ]
    order = list(dict.fromkeys(k for k in first + list(plans) if k in plans))
    for i, (key, name) in enumerate(order, 3):
        r, d = plans[key, name]
        kind = (
            "同任务对照"
            if name.startswith("06")
            else (
                "Topology 选案 · 正式工具补完"
                if (key, name) == ("M", "07-05")
                else "综合排序首位" if r["revision"] == 1 else "联合试排 · 复测通过"
            )
        )
        plan(doc, i, key, name, r, d, kind)
    dest = ROOT / "preview.pdf" if preview else OUT / "Layout07A.pdf"
    doc.subset_fonts()
    doc.save(str(dest), deflate=True, garbage=4)
    doc.close()
    with pdf.open(str(dest)) as check_pdf:
        assert len(check_pdf) == len(plans) + 2
        for i, p in enumerate(check_pdf):
            assert "综合门诊" in p.get_text()
            out = (
                OUT / ["compare.png", "forms.png", "M05.png"][i]
                if not preview and i < 3
                else ROOT / f"sheet{i+1:02}.png"
            )
            factor = 1.6 if not preview and i == 2 else 1 if i < 3 else 0.65
            p.get_pixmap(matrix=pdf.Matrix(factor, factor)).save(str(out))
        print(dest, len(check_pdf))


if __name__ == "__main__":
    run("--preview" in sys.argv)
