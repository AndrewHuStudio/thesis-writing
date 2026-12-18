"""Print the recorded geometries, including adverse cases and actual modification chains."""

import pymupdf as pdf
from shapely import box, get_parts
from shapely.geometry import shape

from tools.layout10.walls import strip

from . import DOC, OUT, TMP
from .bench import KNOWN, get
from .clearance import passage
from .draw import (
    GREY,
    INK,
    PALE,
    RED,
    SEA,
    Canvas,
    View,
    bars,
    header,
    plan_view,
    sidebar,
    symbol,
)
from .issue import designs

PLANS = dict(designs())
TYPES = {
    "single": "单扇平开",
    "double": "双扇平开",
    "unequal": "子母门",
    "sliding": "单向推拉",
    "automatic": "双向感应",
    "open": "开放通道",
    "window": "服务窗口",
}
FORMS = {
    "rectangle": "矩形",
    "notch": "缺角",
    "skew": "斜边",
    "arc": "曲边",
    "courts": "多处保留区",
    "urban": "复杂城市地块",
    "L": "L 形",
    "T": "T 形",
    "polygon": "多边形",
}


def north(g, f, x, y):
    dx, dy = (1, 0) if f.turn else (0, -1)
    g.path(
        [
            (x + dx * 19, y + dy * 19),
            (x - dx * 6 + dy * 6, y - dy * 6 - dx * 6),
            (x, y),
            (x - dx * 6 - dy * 6, y - dy * 6 + dx * 6),
        ],
        INK,
        1,
        INK,
        True,
    )
    g.text(x + dx * 31, y + dy * 31 + 5, "N", 15, INK, True, 0.5)


def door_sheet(doc):
    p = get(PLANS["F"])
    g = Canvas(doc)
    header(
        g,
        "02    /    构造研究",
        "门扇与服务界面",
        "从 F 的实际宿主墙截取七类开口。局部转正、逐图缩放，尺寸取自几何对象。净宽按方案参数估算。",
        "F   /   01",
    )
    walls = {w["id"]: w for w in p["walls"]}
    for i, (k, name) in enumerate(TYPES.items()):
        col, row = i % 4, i // 4
        x, y = 49 + 412 * col, 190 + row * 427
        d = next(d for d in p["doors"] if d["kind"] == k)
        w = walls[d["wall_id"]]
        g.text(x, y + 19, name, 24, INK, True)
        g.text(x + 370, y + 19, f"{w['id']}     /     0{i + 1}", 15, SEA, True, 1)
        g.line((x, y + 37), (x + 370, y + 37), PALE, 1.4)
        a, b = d["segment"]
        axis = 0 if a[1] == b[1] else 1
        l, r = list(a), list(b)
        l[axis] = max(l[axis] - 0.95, w["axis"][0][axis])
        r[axis] = min(r[axis] + 0.95, w["axis"][1][axis])
        geos = [strip(w, pair).bounds for pair in [(l, a), (b, r)]]
        pts = [l, r, a, b] + [q for leaf in d["leaves"] for q in leaf["arc"]]
        pts.extend(q for panel in d["sliders"] for q in panel["panel"])
        xx, yy = zip(*pts)
        f = View(
            (min(xx) - 0.1, min(yy) - 0.1, max(xx) + 0.1, max(yy) + 0.1),
            (x + 5, y + 65, x + 365, y + 260),
            9,
            turn=axis != 0,
        )
        for z in geos:
            f.rect(g, z, INK)
        symbol(g, d, f)
        g.text(x, y + 302, d["id"], 16, GREY)
        g.text(x, y + 342, f"洞宽   {d['width']:.2f} m", 18, INK, True)
        g.text(
            x + 370,
            y + 342,
            f"净宽   {d['clear_width']:.2f} m" if k != "window" else "不参与通行",
            18,
            SEA,
            True,
            1,
        )
        info = "  +  ".join(f"{v['radius']:.2f}" for v in d["leaves"])
        note = {
            "automatic": "红点标示自动感应，箭头标示滑移方向。",
            "sliding": "门板移向邻墙，必须留出收纳长度。",
            "open": "直接连接交通空间，按全洞宽计。",
            "window": "紫线标示服务面，患者在外侧停靠。",
        }
        g.text(x, y + 375, note.get(k, f"开启角  90°     /     叶片半径  {info} m"), 16, GREY, limit=370)
    x = 1284
    g.rect(x, 617, x + 374, 1013, "EFF5F1")
    g.text(x + 20, 666, "如何读图", 24, SEA, True)
    for i, t in enumerate(
        [
            "黑色填充为扣除洞口后的墙体。",
            "青色直线标示开启后的门扇，圆点",
            "为铰链，弧线表示门扇扫过的边界。",
            "门框扣减和门板厚度为研究假设。",
            "计算中另检扫掠面、使用区和家具。",
            "详见配套 DXF 的门扇和开启弧图层。",
            "本图未设计五金、门槛和防火构造。",
        ]
    ):
        g.text(x + 20, 717 + i * 39, t, 17, GREY)
    g.finish()


def plate(doc, key):
    file = PLANS[key]
    p = get(file)
    c = get(file.parent / "input.json")
    g = Canvas(doc)
    m = p["metrics"]
    gap = abs(m["open"])
    if key in KNOWN:
        tag = "01    /    历史同题"
        title = "原任务书重算   ·   墙体、净面积与公共交通"
        old = c["baseline"]
        sub = f"近错位 {old['near']} → {m['near']} 处      精确对齐 {old['aligned']} → {m['aligned']} 处      轴线外凹 {gap:.1f} m²      医患共用内门 {m['shared_staff_doors']} 处"
    elif "-r" in key or key.startswith("new-"):
        tag = "03    /    五角色实测"
        task = {"A": "开放委托", "B": "部分明确", "C": "详细任务书"}[c["level"]]
        title = ("补测" if key.startswith("new-") else "首次交付") + "   ·   " + task
        sub = c["request"][:64] + ("…" if len(c["request"]) > 64 else "")
    else:
        tag = "04    /    第二次冻结后抽题"
        name = {"O": "图纸外廓代理", "D": "衍生场地", "S": "独立生成"}[key[0]]
        origin = FORMS[c["form"]] if key[0] == "S" else f"样本 {c['form']} 号"
        title = name + "   ·   " + origin
        sub = f"实验尺度和退界     /     首案      轴线外凹 {gap:.1f} m²      近错位 {m['near']} 处      洁污共用厅廊 {m['clean_soiled_corridors']} 处      最长员工单程 {m['staff_max_m']:.1f} m"
    header(g, tag, title, sub, key)
    f = plan_view(g, p, (48, 166, 1302, 975))
    bars(g, f, 62, 1024)
    north(g, f, 1253, 1015)
    g.text(
        660,
        1024,
        f"版本  {p['version']}      /      室内复算      /      入口以三角标示，右侧场地图北向朝上",
        15,
        GREY,
        False,
        0.5,
    )
    sidebar(g, p, c)
    g.finish()


def compare(doc, key):
    g = Canvas(doc)
    header(
        g,
        "02    /    方案比较",
        "相同委托下的四种房间与交通组织",
        "按综合得分排序。各图独立缩放，深色三角为入口，环路按可通行厅廊图计算。交通占比只计走廊。",
        key,
    )
    for i, file in enumerate(sorted(PLANS[key].parent.glob("r0*.json"))):
        p = get(file)
        m = p["metrics"]
        x = 48 + i % 2 * 832
        y = 173 + i // 2 * 439
        g.text(x, y + 16, f"0{i + 1}      /      {m['cycles']} 个公共环路", 18, SEA, True)
        g.text(
            x + 784,
            y + 16,
            f"交通 {m['traffic_share']:.1%}     ·     患者往返中位 {m['patient_m']:.1f} m     ·     占地 {m['footprint_m2']:,.0f} m²",
            16,
            INK,
            False,
            1,
        )
        g.line((x, y + 32), (x + 785, y + 32), PALE)
        f = plan_view(g, p, (x, y + 38, x + 787, y + 411), text=False)
        north(g, f, x + 748, y + 391)
    g.finish()


def routes(doc):
    g = Canvas(doc)
    p = get(PLANS["F"])
    header(
        g,
        "02    /    服务流程",
        "同一诊室的患者与医护路线",
        "F 的内科候诊是指定必经空间。两条路径都经过该厅。线条标示已开门条件下的折线路径，未模拟人群和设备的动态占用。",
        "F   /   02",
    )
    data = get(OUT / "drawings/F.paths.json")
    for i, (k, color, caption, note) in enumerate(
        [
            ("exam", RED, "患者完整行程", "入口、挂号、内科候诊、诊室、检查、取药、返回"),
            ("staff", "245DA0", "医护单程", "员工入口、内部走廊、内科候诊、同一诊室"),
        ]
    ):
        trip = next(t for t in data[k] if t["target"] == "brief:clinicB:3")
        x = 48 + i * 830
        g.text(x, 201, caption, 23, color, True)
        g.text(x + 766, 201, f"{trip['length_m']:.2f} m", 23, color, True, 1)
        g.text(x, 238, note, 17, GREY)
        f = plan_view(g, p, (x, 252, x + 774, 998), text=False, marks=False)
        pts = list(map(f, trip["points"]))
        g.path(pts, color, 2.5)
        g.dot(pts[0], 5.5, color, "FFFFFF")
        g.dot(pts[-1], 4, "FFFFFF", color)
        bars(g, f, x, 1019)
        north(g, f, x + 736, 1007)
    g.finish()


def edits(doc):
    g = Canvas(doc)
    header(
        g,
        "03    /    真实连续修改",
        "保留房间身份，比较两次局部调整",
        "同一份详细委托的三个正式交付版本。红框标出本次修改所涉房间。所有版本均复核入口、室内连通、家具与门扇。",
        "L0C",
    )
    for i, (name, desc, ids) in enumerate(
        [
            ("初次委托", "保留 17 间实体用房及 1 个候诊厅。", []),
            ("药房门改为推拉", "保留药房位置，检查门板收纳。", ["R012-01"]),
            ("检查与治疗对调", "保留上一轮药房推拉门。", ["R009-01", "R010-01"]),
        ]
    ):
        p = get(PLANS[f"L0C-r{i + 1}"])
        x = 48 + i * 550
        g.text(x, 213, f"0{i + 1}     /     {name}", 22, SEA, True)
        g.text(x, 255, desc, 17, GREY)
        g.line((x, 277), (x + 509, 277), PALE)
        f = plan_view(g, p, (x, 299, x + 511, 871))
        for r in p["rooms"]:
            if r["id"] in ids:
                f.rect(g, r["box"], None, RED, 2.4)
        north(g, f, x + 463, 883)
        g.text(x, 924, f"墙体占地     {p['metrics']['wall_m2']:.2f} m²", 17, INK)
        g.text(x, 964, "房间编号     " + ("  /  ".join(ids) or "全案"), 17, INK)
        g.text(x, 1003, f"几何摘要     {p['digest'][:16]}", 15, GREY)
    g.finish()


def strategies(doc, key, title, sub):
    g = Canvas(doc)
    header(g, "05    /    已知场地的补充试验", title, sub, key)
    modes = [("balanced", "均衡"), ("flow", "流线"), ("compact", "紧凑"), ("daylight", "临外墙机会")]
    for i, (mode, name) in enumerate(modes):
        path = OUT / "strategies" / key / mode
        p = get(path / "r01.json")
        m = p["metrics"]
        x = 48 + i % 2 * 832
        y = 173 + i // 2 * 438
        g.text(x, y + 17, name, 20, SEA, True)
        g.text(
            x + 786,
            y + 17,
            f"患者中位 {m['patient_m']:.1f} m   /   最远 {m['patient_max_m']:.1f} m   /   交通 {m['traffic_share']:.1%}   /   {m['cycles']} 个环路",
            16,
            INK,
            False,
            1,
        )
        g.line((x, y + 32), (x + 785, y + 32), PALE)
        f = plan_view(g, p, (x, y + 32, x + 785, y + 382), text=False)
        for fixed in get(path / "input.json")["project"].get("fixed_objects", []):
            pts = list(map(f, fixed["polygon"]["exterior"]))
            if all(x <= a < x + 785 and y + 32 <= b < y + 382 for a, b in pts):
                g.path(pts, SEA, 1, "8BC491", True)
        north(g, f, x + 746, y + 365)
        g.text(
            x,
            y + 409,
            f"占地 {m['footprint_m2']:,.1f} m²     /     临外墙诊室 {m['exposed']} 间     /     内孔 {m['inside']:.1f} m²     /     未分配 {m['unassigned']:.1f} m²",
            16,
            GREY,
        )
    g.finish()


def detail_revision(doc):
    g = Canvas(doc)
    header(
        g,
        "06    /    追加通行复核",
        "员工入口旁的两处侧门为什么要移动",
        "方框为 0.90 m 正方形进入走廊时的占用范围。两扇入口门均保持开启。图中只放大显示门区，门扇、门框和墙体来自实际几何。",
        "F  /  03",
    )
    latest = get(OUT / "refined2/F/plan.json")
    for i, p in enumerate([get(PLANS["F"]), latest]):
        x = 48 + i * 832
        col = SEA if i else RED
        g.text(x, 208, ("01     /     原始首案", "02     /     复核后调整")[i], 24, col, True)
        g.line((x, 231), (x + 775, 231), PALE)
        doors = {d["id"]: d for d in p["doors"]}
        front = doors["E-staff"]
        row = next(r for r in p["rooms"] if r["id"] == front["spaces"][0])
        a, b, _c, d = row["box"]
        section = box(a - 0.55, b - 2.09, a + 3.33, d + 2.09)
        f = View(section.bounds, (x, 252, x + 774, 874), 14, turn=True)
        for poly in get_parts(shape(p["solid"]) & section):
            g.path(list(map(f, poly.exterior.coords)), None, 0, INK, True)
        for change in latest["refinement"]["offsets"]:
            door = doors[change["id"]]
            u, v = passage(row, door, 0.45).coords[-1]
            f.rect(g, (u - 0.45, v - 0.45, u + 0.45, v + 0.45), "DBF2E9" if i else "FAD9C9", col, 1.6)
            symbol(g, door, f)
        symbol(g, front, f)
        for px, py, name in [
            (a + 2.72, b - 1.28, "哺乳室"),
            (a + 2.72, d + 1.25, "妇儿处置室"),
            (a + 2.72, (b + d) / 2, "诊区通廊"),
            (a - 0.37, (b + d) / 2, "员工入口"),
        ]:
            g.text(*f((px, py)), name, 19, INK, True, 0.5)
        bars(g, f, x, 862)
        g.text(
            x,
            929,
            ("两个侧门的通行范围都与已开门扇相交。", "两处通行范围均已避开入口门扇。")[i],
            21,
            col,
            True,
        )
        g.text(
            x,
            974,
            ("沿宿主墙起点测量，两门原偏距均为 0.32 m。", "哺乳室门平移 0.50 m，处置室门平移 0.25 m。")[i],
            18,
            GREY,
        )
        g.text(
            x,
            1011,
            ("原图的门扇与家具没有重叠，点路径也能通过。", "入口位置、室内陈设、门类型与净宽均保持不变。")[i],
            18,
            GREY,
        )
    g.finish()
    g = Canvas(doc)
    header(
        g,
        "06    /    追加通行复核",
        "门位调整后的完整平面",
        "以第 1 页为母版。右上方员工入口两侧的室内门已移动。保留内科指定候诊路径。修订图与 refined.zip 中的 F 对应。",
        "F  /  04",
    )
    f = plan_view(g, latest, (48, 166, 1302, 975))
    bars(g, f, 62, 1024)
    north(g, f, 1253, 1015)
    sidebar(g, latest, get(PLANS["F"].parent / "input.json"))
    g.finish()


def create():
    doc = pdf.open()
    for k in KNOWN:
        plate(doc, k)
    door_sheet(doc)
    routes(doc)
    compare(doc, "F")
    compare(doc, "S08")
    for k in PLANS:
        if k.endswith("-r1") or k.startswith("new-"):
            plate(doc, k)
    edits(doc)
    for letter in "ODS":
        for k in sorted(PLANS):
            if k.startswith(letter):
                plate(doc, k)
    strategies(
        doc,
        "F",
        "外墙接触与行程的取舍",
        "同一清单、场地和种子下各取首案。增加临外墙诊室可以缩短最远行程，同时提高交通占比。临外墙只按接触长度判断。",
    )
    strategies(
        doc,
        "S08",
        "超大首层的面积与环路",
        "紧凑方案减少约 718 m² 占地，最远往返也更短，环路从 24 个降至 12 个。图形独立缩放，请按数值比较。",
    )
    strategies(
        doc,
        "court",
        "保留物与内孔分别计量",
        "此题取自几何回归测试。绿块为 6 × 8 m 固定物，超出建筑图幅时省略。围合方案只扣减保留物的实际重叠面积。",
    )
    detail_revision(doc)
    doc.set_toc(
        [
            [1, label, n]
            for label, n in [
                ("历史同题复测", 1),
                ("门扇与服务界面", 7),
                ("就诊与员工路线", 8),
                ("同场地方案比较", 9),
                ("五角色首次交付", 11),
                ("补充实测", 20),
                ("两轮修改", 24),
                ("真实外廓代理", 25),
                ("真实形态衍生", 31),
                ("全新场地", 37),
                ("策略与保留物对照", 46),
                ("门位修订与复核", 49),
            ]
        ]
    )
    doc.set_metadata({"title": "MediPlan Layout10 | 墙体、门扇与门诊空间组织", "author": "MediPlan"})
    doc.subset_fonts()
    doc.save(DOC / "Layout10.pdf", garbage=4, deflate=True)
    doc.close()
    with pdf.open(DOC / "Layout10.pdf") as book:
        assert len(book) == 50
        for i, page in enumerate(book):
            assert "单层概念设计" in page.get_text()
            page.get_pixmap(matrix=pdf.Matrix(0.83, 0.83)).save(TMP / f"atlas{i + 1}.png")
        for n, key in [(1, "F"), (2, "X08"), (7, "Doors"), (45, "S08"), (49, "Check"), (50, "F-revised")]:
            book[n - 1].get_pixmap(matrix=pdf.Matrix(2.6, 2.6)).save(DOC / (key + ".png"))
        print(len(book), book.get_toc())


if __name__ == "__main__":
    create()
