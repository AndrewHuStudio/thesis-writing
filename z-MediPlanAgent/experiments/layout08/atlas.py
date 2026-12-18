"""Draw publication geometry and furniture with vector paths, also usable for inspection."""

from functools import lru_cache
import pymupdf as pdf
from shapely import Polygon, box, union_all
from experiments.layout07_atlas import Sheet, transform, TEAL, WHITE, MUTE, FAINT
from experiments.layout07bf.drawing import site, north, scale_bar, ROLES, mark
from experiments.layout07bf.audit import recheck
from experiments.layout07bf.run import get
from tools.layout_design import polygon
from tools.layout_units import service_project
from .measure import measure
from . import DOC, OUT, TMP

WALL = "223945"
PAPER = "F7F6F0"
RED = "B74932"
OCHRE = "AD7119"
ZONE = [
    "CBE9DF",
    "D3E4F4",
    "F4DAC8",
    "EBE0F1",
    "DFEBC6",
    "F3E6BA",
    "C8E1E4",
    "EBD4DB",
    "D8DBEB",
    "F1DCCD",
]
WAIT = "F5CC80"
SUPPORT = "E2E7EE"
SERVICE = "E8DFF2"
HEADER = "183845"


@lru_cache(48)
def data(series, label, engine="08", rev=1):
    p = OUT / series / label / engine
    c = get(p / "input.json")
    r = get(p / f"r{rev:02}.json")
    a, s, paths = recheck(c, r)
    r["units"] = service_project(c["project"], c["brief"])["waiting_units"]
    independent = measure(c, r)
    return c, r["floor"], r["metrics"], a, s, paths, independent


def color(r, groups):
    t = r["type"]
    if t == "entrance":
        return "B9D7D1"
    if t == "hall":
        return WAIT
    if t == "corridor":
        return SUPPORT if r["node_id"].startswith(("work_", "returnway")) else PAPER
    if t in ("registration", "pharmacy", "pharmacy_counter"):
        return SERVICE
    if t in (
        "staff_support",
        "storage",
        "sterile_supply",
        "waste_handling",
        "office",
        "medication_preparation",
    ):
        return SUPPORT
    return ZONE[groups.get(r["room_id"], 0) % len(ZONE)]


def titles(sh, number, tag, title, caption):
    sh.rect(0, 0, 1500, 7, TEAL)
    sh.text(44, 44, "MEDIPLAN     /     LAYOUT 08       +       门诊建筑空间生成研究", 14, TEAL, True)
    sh.text(44, 91, title, 34, HEADER, True, w=1100)
    sh.text(44, 124, caption, 16, MUTE, w=1395)
    sh.text(1456, 54, tag, 27, HEADER, True, 1)
    sh.text(1456, 88, f"平面图册       /       {number:02}", 14, MUTE, False, 1)
    sh.line([(44, 145), (1456, 145)], FAINT, 1)
    sh.line([(44, 946), (1456, 946)], FAINT, 1)
    sh.text(
        44,
        975,
        "合成任务书   /   单层净空间   /   深色线为分隔示意，青色为实测开口，未计墙厚、结构与设备管井。",
        13,
        MUTE,
    )
    sh.text(1456, 975, "概念设计      /      单位  m", 13, TEAL, True, 1)


def tag_room(sh, r, g, pt, sc, obstacles=()):
    t = r["type"]
    name = r["name"]
    if t == "consultation":
        name = ("初诊" if "初诊" in name else "诊室") + r["id"].split(":")[-1]
    elif t not in ("hall", "entrance", "corridor"):
        for s in ("全科", "内科", "妇儿", "骨科", "外科", "眼科", "耳鼻喉", "心血管", "神经内科"):
            name = name.removeprefix(s)
    name = name.replace("取药窗口区", "取药").replace("门诊药房", "药房")
    a, b, c, d = g.bounds
    x, y = pt(*g.representative_point().coords[0])
    w, h = sc * (c - a), sc * (d - b)
    if t == "corridor" and not g.equals(g.envelope):
        # Label the uninterrupted horizontal/vertical section inside a concave polygon.
        from shapely import LineString, get_parts

        p = g.representative_point()
        u, v = p.coords[0]
        lens = []
        for line in [[(a - 1, v), (c + 1, v)], [(u, b - 1), (u, d + 1)]]:
            span = max(
                (seg for seg in get_parts(g & LineString(line)) if seg.distance(p) < 1e-7),
                key=lambda seg: seg.length,
            )
            lens.append(span)
        wide = 0 if lens[0].length >= lens[1].length else 1
        x, y = pt(*lens[wide].centroid.coords[0])
        w, h = (s.length * sc for s in lens)
        if wide:
            w = min(w, sc * 2)
        else:
            h = min(h, sc * 2)
    large = t in ("hall", "entrance", "corridor")
    size = min(15 if large else 12.5, sc * (0.82 if large else 0.69), h * 0.38)
    if t == "consultation":
        size = min(size, sc * 0.6)
    if t == "corridor" and w < 3 * size:
        name = "内廊" if name == "诊区内廊" else name
    if obstacles or t == "corridor":
        # Choose a free horizontal label rectangle within the actual walls.
        import numpy as np
        import shapely as geo
        from experiments.layout07_atlas import FONTS

        if t == "corridor" and not g.equals(g.envelope):
            xs, ys = np.meshgrid(np.linspace(a, c, 23), np.linspace(b, d, 23))
        else:
            xs, ys = np.meshgrid(np.linspace(a, c, 13), np.linspace(b, d, 13))
        xs, ys = xs.ravel(), ys.ravel()
        tx, ty = g.centroid.coords[0]
        cost = (xs - tx) ** 2 + (ys - ty) ** 2
        free = g.difference(union_all(obstacles))
        geo.prepare(free)
        for factor in (1, 0.92, 0.82, 0.70, 0.59, 0.48, 0.39):
            length = FONTS[1].text_length(name, fontsize=size * factor) / sc
            u = length / 2 + 0.07
            v = size * factor / sc * 0.58 + 0.045
            valid = np.flatnonzero(geo.covers(free, geo.box(xs - u, ys - v, xs + u, ys + v)))
            if len(valid):
                j = valid[np.argmin(cost[valid])]
                x, y = pt(xs[j], ys[j])
                size *= factor
                w = length * sc / 0.85
                break
    sh.text(x, y + size * 0.32, name, size, WALL, True, 0.5, w * 0.86)


def furniture(sh, pt, sc, a):
    for k, line in a["furniture"].items():
        for name, dims in {**line["items"], "basin": line["zones"]["basin"]}.items():
            u, v, c, d = dims
            col = "79908F"
            sh.poly(box(*dims), pt, "FCFDF9", col, 0.53)
            if name == "couch":
                p = (
                    box(u + 0.08, v + 0.08, c - 0.08, v + 0.4)
                    if c - u < d - v
                    else box(u + 0.08, v + 0.08, u + 0.4, d - 0.08)
                )
                sh.poly(p, pt, "E7F0ED", col, 0.38)
            if name == "basin":
                sh.dot(pt((u + c) / 2, (v + d) / 2), sc * 0.105, col)
    for line in a["waiting"].values():
        for u, v, c, d in line["seats"]:
            sh.poly(box(u, v, c, d), pt, "FFF2CF", "D69C40", 0.43)
            x, y = (u + c) / 2, (v + d) / 2
            sh.poly(box(x - 0.245, y - 0.245, x + 0.245, y + 0.245), pt, "FFFCF6", OCHRE, 0.48)


def plan(sh, bundle, frame, mode="rooms"):
    c, f, m, a, s, paths, metrics = bundle
    rooms = {z["id"]: polygon(z) for z in f["spaces"]}
    mass = union_all(list(rooms.values()))
    sc, pt = transform(mass, *frame)
    rows = {r["id"]: r for r in a["audit"]["spaces"]}
    groups = {r["id"]: ord(r["group_id"][0]) - 65 for r in c["brief"]["rooms"]}
    red = {k for run in metrics["runs"] if len(run) >= 4 for k in run}

    def paint(key):
        r = rows[key]
        if mode == "rows" and r["room_id"] and r["type"] != "hall":
            return "F7B7A7" if key in red else "E1EAE7"
        return color(r, groups)

    for k, g in rooms.items():
        sh.poly(g, pt, paint(k), WALL, 1.35 if sc > 13 else 0.94)
    sh.poly(mass, pt, None, WALL, 2.35 if sc > 13 else 1.55)
    for ring in mass.interiors:
        g = Polygon(ring)
        sh.poly(g, pt, "E3ECD8", WALL, 1.25)
        sh.text(*pt(*g.representative_point().coords[0]), "院", 13, TEAL, True, 0.5)
    if mode == "rooms":
        furniture(sh, pt, sc, a)
    for k, g in rooms.items():
        if mode == "rooms" or rows[k]["type"] in ("hall", "entrance"):
            avoid = []
            if k in a["waiting"]:
                avoid = [box(*r) for r in a["waiting"][k]["seats"]]
            if k in a["furniture"]:
                witness = a["furniture"][k]
                avoid = [box(*r) for r in [*witness["items"].values(), witness["zones"]["basin"]]]
            if mode == "route":
                from shapely import LineString

                longest = max(s["records"], key=lambda r: r["length_m"])
                routes = [leg["points"] for leg in longest["legs"][:2]]
                for role in ("staff", "logistics"):
                    subset = [p for p in paths if p["role"] == role]
                    if subset:
                        routes.append(max(subset, key=lambda p: p["length_m"])["points"])
                avoid = [LineString(path).buffer(0.34) for path in routes]
            tag_room(sh, rows[k], g, pt, sc, avoid)
    for r in a.get("interfaces", []):
        sh.line([pt(*p) for p in r["segment"]], "8C4F89", 3.4)
    roles = c["project"]["joint_program"].get("entrance_roles", {})
    for d in a["audit"]["openings"]:
        pts = [pt(*p) for p in d["segment_m"]]
        sh.line(pts, WHITE, 4.2)
        col = TEAL if d["to_id"] else ROLES[roles.get(d["from_id"], "patient")]
        sh.line(pts, col, 1.85 if d["to_id"] else 4.2)
        if d["to_id"]:
            for point in pts:
                sh.dot(point, 1.05, TEAL)
        if not d["to_id"]:
            sh.dot(pt(*d["midpoint_m"]), 4, col)
    if mode == "route":
        for role in ("staff", "logistics"):
            lines = [r for r in paths if r["role"] == role]
            if lines:
                mark(sh, pt, max(lines, key=lambda r: r["length_m"])["points"], ROLES[role])
        longest = max(s["records"], key=lambda r: r["length_m"])
        for leg in longest["legs"][:2]:
            mark(sh, pt, leg["points"], RED)
    return sc, mass


def draw(doc, bundle, tag, title, caption, mode="rooms"):
    sh = Sheet(doc)
    c, f, m, a, s, paths, r = bundle
    titles(sh, len(doc), tag, title, caption)
    sc, mass = plan(sh, bundle, (45, 170, 1080, 712), mode)
    scale_bar(sh, 48, 918, sc)
    north(sh, 1098, 896)
    sh.rect(1160, 160, 1456, 930, "F4F6F4")
    site(sh, c, (1185, 175, 246, 185), a["audit"]["openings"], mass)
    sh.text(1308, 384, "红线  /  退界  /  建筑  /  室外接近线", 12, MUTE, False, 0.5)
    metrics = [
        ("房间   /   含交通总空间", f"{r['rooms']}   /   {m['instances']}"),
        ("诊室   /   可摆候诊席", f"{m['fit']}   /   {sum(m['seats'])}"),
        ("四间及以上同线", f"{r['row4']:.1%}"),
        ("最长连续   /   纯诊室", f"{r['longest']}   /   {r['clinic_longest']} 间"),
        ("厅边分诊   /   直连诊室", f"{r['nurses']}   /   {m['direct_hall']}"),
        ("接触外墙的诊室", f"{m['external_clinics']} 间"),
        ("轮廓填充率", f"{r['density']:.1%}"),
        ("交通面积占比", f"{m['traffic_share']:.1%}"),
        ("普通往返中位", f"{m['median_m']:.1f} m"),
        ("普通最远往返", f"{m['longest_m']:.1f} m"),
        ("含挂号取药最长", f"{m['extended']['longest_m']:.1f} m" if m.get("extended") else "未测"),
    ]
    for j, (key, val) in enumerate(metrics):
        y = 426 + j * 31.5
        if j in (0, 2, 6, 8):
            sh.line([(1182, y - 22), (1434, y - 22)], "CFDAD6", 0.75)
        sh.text(1182, y, key, 14, MUTE)
        sh.text(1434, y, val, 15, TEAL if j in (2, 9) else HEADER, True, 1)
    sh.line([(1182, 766), (1434, 766)], "CFDAD6", 0.75)
    if mode == "route":
        legend = [
            (RED, "患者最远往返的去程"),
            (ROLES["staff"], "员工最长单程"),
            (ROLES["logistics"], "后勤最长单程"),
        ]
    elif mode == "rows":
        legend = [("F7B7A7", "同向连续四间及以上"), ("E1EAE7", "其余房间"), (WAIT, "候诊厅")]
    else:
        legend = [
            (WAIT, "候诊与实测席位"),
            (SERVICE, "挂号、药房、取药"),
            ("C9D3E0", "员工、后勤及受控通道"),
            (TEAL, "开口，紫线为服务窗口"),
        ]
    for i, (col, label) in enumerate(legend):
        sh.rect(1183, 789 + 29 * i, 1200, 800 + 29 * i, col)
        sh.text(1212, 800 + 29 * i, label, 13, WALL)
    sh.text(
        1183,
        914,
        "按房间科别着色，院落为浅绿。" if mode == "rooms" else "仅示意已测对象，指标取整显示。",
        12,
        MUTE,
    )
    sh.text(570, 921, "室内行程按开口和空间代表点测量，室外接近线单列。", 13, MUTE, False, 0.5)
    return sh


def comparison(doc, left, right, label, caption, mode="rooms"):
    sh = Sheet(doc)
    titles(
        sh,
        len(doc),
        label,
        "同一委托  /  两种生成路径" if mode == "rooms" else "同一把尺  /  门墙连续度",
        caption,
    )
    sh.line([(750, 171), (750, 914)], FAINT, 0.9)
    for i, datum in enumerate((left, right)):
        x = 42 + 732 * i
        m, r = datum[2], datum[-1]
        sh.text(x, 194, ["07 BF     旧版首案", "08     新版首案"][i], 21, TEAL if i else HEADER, True)
        sh.text(
            x + 673, 192, f"候选 {m['candidate']:02}      /      {r['rooms']} 间房", 15, MUTE, False, 1
        )
        scale, _ = plan(sh, datum, (x, 227, 673, 540), mode)
        scale_bar(sh, x, 807, scale)
        north(sh, x + 656, 783)
        sh.line([(x, 832), (x + 675, 832)], FAINT, 0.9)
        fields = [
            ("连续四间及以上", f"{r['row4']:.1%}"),
            ("轮廓填充", f"{r['density']:.1%}"),
            ("交通占比", f"{m['traffic_share']:.1%}"),
            ("最远往返", f"{m['longest_m']:.1f} m"),
        ]
        for j, (name, v) in enumerate(fields):
            sh.text(x + j * 176, 866, name, 15, MUTE)
            sh.text(x + j * 176, 907, v, 26, HEADER, True)


def assemble(series="final", validation="validation", demo=False):
    doc = pdf.open()
    a, b = [data(series, "F", e) for e in ("07", "08")]
    draw(
        doc,
        b,
        "F   /   08",
        "50 间房，三个候诊厅",
        "从门诊大厅向三个方向分流。左侧全科保留短排，北侧内科把初诊、分诊与心电检查放在候诊厅边。",
    )
    comparison(
        doc,
        a,
        b,
        "F   /   01",
        "同一份面积清单、三处入口和取药接口。两图分别适应图框，米制比例尺在各图下方。",
    )
    comparison(
        doc,
        a,
        b,
        "F   /   02",
        "红色房间的门在同一直线，朝向一致且连续至少四间。相邻房间门墙间断不超过 1.2 m，不按走廊名称分段。",
        "rows",
    )
    draw(
        doc,
        a,
        "F   /   07 BF",
        "三翼的代价与优势",
        "妇儿科沿纵向尽端布置，全科和内科分向两侧。所有诊室都接触外墙，但分诊台均未直接开向候诊厅。",
    )
    draw(
        doc,
        b,
        "F   /   08",
        "先经候诊，再到诊室",
        "红线显示最长普通行程的去程，蓝、紫线分别取员工与后勤最长单程。受控门允许工作人员进入内廊，患者依赖通行授权。",
        "route",
    )
    draw(
        doc,
        data(series, "F", "08", 5),
        "F   /   08",
        "另一种取舍  /  缩短同类房间连续面",
        "本页为同题第 5 顺位。纯诊室最长连续由新版首案的 5 间降至 3 间，接触外墙的诊室也减少。",
    )
    if not demo:
        for k, title, caption in [
            (
                "D",
                "缺角地块上的双组团",
                "两组候诊与内廊的接入方向由可开门的边界决定。两科共用一个公共到达空间。",
            ),
            (
                "M",
                "单入口的三个服务域",
                "后勤服务无独立室外入口。灰蓝色块表示用途和通道权限，不能据此认定医患已经物理分离。",
            ),
            (
                "N",
                "西侧入口与固定留空",
                "对照右上角的固定留空和可建域。组团调转后，局部交通可以从候诊厅的相邻面转入。",
            ),
            (
                "T",
                "三入口与共享后勤",
                "比较入口至三个候诊厅的关系，以及医护口、后勤口与内廊的接入位置。",
            ),
            (
                "L",
                "五个服务域  /  弧形退界",
                "弧形约束作用于整个正交平面。独立的交通前室接入电梯厅和楼梯，未核验垂直交通容量。",
            ),
            (
                "XL",
                "七个服务域  /  两处固定留空",
                "放大后检查远侧组团及共用内廊。该规模仍有长行程和重复小组团。",
            ),
        ]:
            left, right = [data(series, k, e) for e in ("07", "08")]
            comparison(doc, left, right, k + "   /   07 + 08", caption)
            draw(doc, right, k + "   /   08", title, caption)
        for label, pair in get(OUT / validation / "paired.json").items():
            if not all(v["eligible"] for v in pair.values()):
                continue
            left, right = [data(validation, label, e) for e in ("07", "08")]
            comparison(
                doc,
                left,
                right,
                label + "   /   留出",
                f"冻结后抽取的独立合成场地。任务书 {pair['07']['program']} 个空间，按各引擎首案比较。两图各附比例尺。",
            )
    doc.set_metadata(dict(title="Layout08  /  多层级空间组团与二维门诊平面", author="MediPlan V2"))
    doc.subset_fonts()
    DOC.mkdir(exist_ok=True, parents=True)
    dest = TMP / "demo.pdf" if demo else DOC / "Layout08.pdf"
    doc.save(dest, garbage=4, deflate=True)
    print(dest, len(doc))


if __name__ == "__main__":
    assemble()
