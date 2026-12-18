"""Enlargements based on the measured furniture, walls and portal coordinates."""

from shapely import box
from tools.layout_design import polygon
from .drawing import (
    INK,
    MUTE,
    TEAL,
    RED,
    BLUE,
    PAPER,
    WHITE,
    GREEN,
    Sheet,
    transform,
    scale_bar,
    north,
    tint,
    Plate,
)

EXTRA = [
    Plate(
        "relay/T",
        "T  P03",
        "分流实验  /  每个候诊厅旁增设医护口",
        "二十四间诊室均保留患者必经候诊厅的条件。医护人员可经前室进入区廊，同诊室的最后一道门仍共用。",
    ),
    Plate(
        "relay/T",
        "T  P03",
        "分流实验  /  授权后的最长路线",
        "患者从候诊厅进入诊区。员工从后勤廊进入诊区，清洁间与污物暂存分置在后勤入口两侧。",
        path=True,
    ),
    Plate(
        "relay/XXL",
        "XXL  P02",
        "分流实验  /  十个局部医护口",
        "与第 13 页任务相同。后勤最长单程从 89.30 m 降到 36.50 m，患者最远往返增加 31.59 m。",
    ),
    Plate(
        "paired/standard/V03",
        "V03  S05",
        "第二轮留出  /  椭圆退界与四组团",
        "标准版共八个候选。三十一个诊室均完成往返，员工有九条路径穿过候诊厅。",
    ),
    Plate(
        "paired/relay/V03",
        "V03  P03",
        "第二轮留出  /  椭圆退界内的分流方案",
        "同一地块的分流原型。员工穿厅降到零，患者最长往返比前页增加 0.70 m。",
    ),
    Plate(
        "paired/standard/V05",
        "V05  S03",
        "第二轮留出  /  八个组团",
        "正交退界内围合四院。六十五间诊室完成往返，员工五十条路线经过候诊厅。",
    ),
    Plate(
        "paired/relay/V05",
        "V05  P04",
        "第二轮留出  /  八个医护口",
        "后勤最长单程缩短 21 m，员工不再穿厅。患者最远往返增加 15.19 m。",
    ),
    Plate(
        "paired/standard/V06",
        "V06  S06",
        "第二轮留出  /  远端的物流负担",
        "十个组团共八十间诊室。后勤侧的服务用房分布较散，最长单程超过 130 m。",
    ),
    Plate(
        "paired/relay/V06",
        "V06  P02",
        "第二轮留出  /  将物资目的地移近入口",
        "与前页相同输入。缩短了物资运距，员工免经候诊，代价是患者最远往返增至 189.72 m。",
    ),
    Plate(
        "paired/standard/V07",
        "V07  S05",
        "第二轮留出  /  分流试验失败的缺角地块",
        "标准版保留八个候选，分流原型未能落位。右侧总图展示标准版的室外接近。",
    ),
    Plate(
        "paired/standard/V08",
        "V08  S02",
        "第二轮留出  /  十二组团的首层",
        "九十六间诊室完成往返，七十九条员工路线穿厅。门诊街与后勤廊服务跨度大。",
    ),
    Plate(
        "paired/relay/V08",
        "V08  P01",
        "第二轮留出  /  十二组团与六个院落",
        "与前页任务相同，医护口使空间总数增至 289。患者最远往返增加 12.27 m，后勤最长单程缩短 60 m。",
    ),
]


def room(doc, heading, footer):
    sh = Sheet(doc)
    data = EXTRA[0].load()
    c, f, m, a, s, paths = data
    heading(
        sh,
        len(doc),
        "T  P03    /    1",
        "全科诊室与候诊入口详图",
        "左侧放大全科诊室 1。右侧显示同一组团中患者与员工的两个入口，青色短线为实际开口。",
    )
    k = "brief:clinicA:1"
    table = {z["id"]: z for z in a["audit"]["spaces"]}
    rooms = {z["id"]: polygon(z) for z in f["spaces"]}
    g = rooms[k]
    sc, pt = transform(g, 55, 215, 740, 605)
    a0, b, c0, d = g.bounds
    sh.poly(g, pt, WHITE, INK, 2)
    detail = a["furniture"][k]
    for part, col in [
        ("bed_zone", "FAE7D7"),
        ("washing", "DCF1F0"),
        ("desk_zone", "E1E9F3"),
        ("lane", "F0F4DF"),
    ]:
        sh.poly(box(*detail["zones"][part]), pt, col, col, 0.3)
    text = {"patient": "患者", "doctor": "医生", "desk": "诊桌", "couch": "检查床", "basin": "洗手盆"}
    for part, r in (detail["items"] | {"basin": detail["zones"]["basin"]}).items():
        z = box(*r)
        sh.poly(z, pt, WHITE, INK, 1.7)
        x, y = pt(*z.centroid.coords[0])
        sh.text(x, y + 5, text[part], 16, INK, True, 0.5)
    lane = box(*detail["zones"]["lane"])
    sh.text(*pt(*lane.centroid.coords[0]), "通行净带   1.20 m", 18, GREEN, True, 0.5)
    for pts in detail["openings"].values():
        points = [pt(*xy) for xy in pts]
        sh.line(points, WHITE, 6)
        sh.line(points, TEAL, 3.5)
        for p in points:
            sh.dot(p, 4, TEAL)
    x1, y1 = pt(a0, d)
    x2, y2 = pt(c0, b)
    sh.text((x1 + x2) / 2, y1 - 22, f"{c0-a0:.2f} m", 16, INK, True, 0.5)
    sh.line([(x1, y1 - 8), (x2, y1 - 8)], MUTE, 0.7)
    sh.text(x2 + 22, (y1 + y2) / 2, f"{d-b:.2f} m", 16, INK, True)
    sh.text(
        x1,
        y2 + 33,
        f"全科诊室 1   /   {g.area:.2f} ㎡      浅绿为通行净带，浅橙和浅蓝为家具使用区。",
        15,
        INK,
    )
    scale_bar(sh, 55, 914, sc)
    keys = ["brief:waitA:1", "topology:work_waitA:1", "brief:s1A:1", "brief:clinicA:3", "brief:clinicA:5"]
    left, bottom, _, _ = rooms["brief:s1A:1"].bounds
    _, _, right, top = rooms["brief:waitA:1"].bounds
    area = box(left, bottom - 2.9, right, top)
    scale, loc = transform(area, 968, 170, 470, 645)
    keys += ["topology:street:1", "topology:pod0:1"]
    for key in keys:
        z = rooms[key] & area
        sh.poly(z, loc, tint(table[key]), INK, 1.35)
        x, y = loc(*z.centroid.coords[0])
        name = table[key]["name"]
        if "clinic" in key:
            name = "诊室 " + key[-1] + ("（局部）" if z.area < rooms[key].area - 0.01 else "")
        sh.text(x, y + 5, name, 16, INK, True, 0.5)
    for s in a["waiting"]["brief:waitA:1"]["seats"]:
        sh.poly(box(*s), loc, "FFFAF0", "B78134", 0.9)
    from shapely import LineString

    for op in a["audit"]["openings"]:
        if op["from_id"] not in keys or op["to_id"] not in keys:
            continue
        if not area.covers(LineString(op["segment_m"])):
            continue
        pts = [loc(*xy) for xy in op["segment_m"]]
        sh.line(pts, WHITE, 6)
        sh.line(pts, TEAL, 3)
    sh.text(1201, 852, "员工从医护口进入区廊。患者先进入全科候诊。", 15, INK, True, 0.5)
    scale_bar(sh, 1002, 914, scale)
    north(sh, 1420, 893)
    footer(sh)
