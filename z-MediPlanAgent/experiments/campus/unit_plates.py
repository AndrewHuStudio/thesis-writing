"""Drawing helpers and paired plan details for the clinical study."""

from shapely import box, union_all
from reportlab.lib.colors import HexColor

from .atlas import bar
from .draw import Map, INK, DIM, TEAL, WHITE, RED
from .plates import page, note, diagram, bounds, stats
from .unit_review import measures

TINT = "#eaf4f2"
RULE = "#b7ccce"
BLUE = "#224dcc"
ORANGE = "#d47500"


def fact(p, x, y, title, body, width=680):
    p.text(x, y, title, 29, TEAL, True, limit=width)
    note(p, x, y - 60, body, width, 24, INK, 6)


def table(p, x, y, width, rows, weights, line=78, font=23):
    for i, row in enumerate(rows):
        top = y - line * i
        if not i or i % 2:
            p.rect(x, top - line / 2, width, line, INK if not i else TINT)
        a = x
        for j, (item, w) in enumerate(zip(row, weights, strict=True)):
            span = w * width / sum(weights)
            p.text(
                a + 18 if not j else a + span - 18,
                top,
                item,
                font,
                WHITE if not i else TEAL if j == 0 else INK,
                not i or not j,
                "right" if j else "left",
                span - 36,
            )
            a += span


def composition(c, n, size, pair):
    a, b = pair
    p = page(
        c,
        n,
        size + "    /    组织与轮廓",
        "对照同场地的首层组织与交通网络",
        "上排为功能分区，下排为厅廊连接。两案采用同一比例。",
    )
    rectangles = [bounds(q) for q in pair]
    w = max(u - x for x, y, u, v in rectangles)
    h = max(v - y for x, y, u, v in rectangles)
    for j, q in enumerate(pair):
        x = 76 + 1148 * j
        p.text(
            x,
            1400,
            ("V2   /   03 批次" if not j else "V2.1   /   本轮") + "      " + q["info"]["batch"],
            27,
            TEAL,
            True,
        )
        x0, y0, x1, y1 = rectangles[j]
        region = (
            x0 / 2 + x1 / 2 - w / 2,
            y0 / 2 + y1 / 2 - h / 2,
            x0 / 2 + x1 / 2 + w / 2,
            y0 / 2 + y1 / 2 + h / 2,
        )
        diagram(c, q, (x, 928, 1075, 415), "zones", region)
        m = diagram(c, q, (x, 442, 1075, 415), "graph", region)
        r = stats(q)
        for a0, b0, t in q["audit"]["faces"]["steps"]:
            m.dot(*m.at(a0), 9, WHITE, RED, 3)
        p.text(
            x,
            376,
            f"临外墙 {r[1]} 间      深处 {r[2]} 间      内院 {r[4]} 处      交通环 {r[3]} 个      入口首达 {r[6]}",
            24,
            INK,
            True,
        )
        p.text(
            x,
            321,
            f"主厅净面积 {q['info']['hall']:.1f} ㎡      室内均程 {r[5]} m      轮廓外周长 {q['audit']['faces']['outer']:.1f} m",
            23,
            DIM,
        )
    p.path([(76, 265), (2308, 265)], RULE, 1)
    p.text(
        76,
        212,
        "金色为公共厅，绿色为预留内庭院，蓝绿线仅表示厅廊连接。红圈标记疑似小错台，实心点标示入口及公共中心。",
        22,
        TEAL,
        True,
    )
    p.text(
        76,
        151,
        "临外墙按房间与外界或院落共边至少 1 m 统计。深处按房间中心距外界或院落超过 12 m 统计。两项均不能证明实际日照或通风。",
        21,
        DIM,
    )
    c.showPage()


def crop(c, q, keys, frame, span=None):
    x, y, u, v = union_all([box(*q["plan"]["boxes"][k]) for k in keys]).bounds
    if not span:
        return u - x + 2, v - y + 2
    w, h = span
    region = ((x + u - w) / 2, (v + y - h) / 2, (x + u + w) / 2, (y + v + h) / 2)
    m = Map(c, q, region, frame)
    c.saveState()
    path = c.beginPath()
    path.rect(*frame)
    c.clipPath(path, stroke=0, fill=0)
    m.floor()
    c.saveState()
    c.setFillColor(HexColor(WHITE))
    c.setFillAlpha(0.60)
    for k, cell in m.cells.items():
        if k in q["project"]["rooms"] and k not in keys:
            x0, y0, x1, y1 = cell.bounds
            left, low = m.at((x0, y0))
            c.rect(left, low, (x1 - x0) * m.scale, (y1 - y0) * m.scale, stroke=0, fill=1)
    c.restoreState()
    for door in q["plan"]["doors"]:
        if door["kind"] in ("direct", "window") and door["a"] in keys:
            color = BLUE if door["kind"] == "direct" else ORANGE
            a, b = m.at(door["point"])
            # Unfilled halos keep the true opening width and location visible.
            c.setLineWidth(3)
            c.setStrokeColor(HexColor(color))
            c.circle(a, b, 13, stroke=1, fill=0)
    c.restoreState()
    return m


def local(c, n, pair, service, title, flat, examples, lessons):
    p = page(c, n, "L    /    医疗单元", title, "同一比例局部放大     ·     数字为净面积，尺寸为轴线距离")
    keys = [k for k, r in pair[0]["project"]["rooms"].items() if r["service"] == service]
    span = tuple(map(max, zip(*(crop(c, q, keys, None) for q in pair))))
    for j, q in enumerate(pair):
        x = 76 + j * 1148
        p.text(x, 1398, ("V2    /    L3   紧凑多厅", "V2.1    /    七带与五庭")[j], 28, TEAL, True)
        m = crop(c, q, keys, (x, 829, 1075, 474), span)
        bar(p, m.scale, x, 760)
        p.text(x + 1075, 762, "蓝色为直连门，橙色为服务窗口，紫色为非公众门", 19, DIM, False, "right")
        rows = [["房间", "面宽 × 进深  m", "目标 ㎡", "净面积 ㎡", "偏差"]]
        for k in examples:
            r = q["project"]["rooms"][k]
            w, h = measures(q["plan"], k)
            net = q["clear"][k]
            rows.append(
                [
                    k + "  " + r["name"],
                    f"{w:.1f} × {h:.1f}",
                    r["area"],
                    f"{net:.2f}",
                    f"{net/r['area']-1:+.1%}",
                ]
            )
        table(p, x, 663, 1075, rows, [29, 24, 16, 17, 14], 65, 21)
        p.text(x, 350, flat[j], 24, TEAL, True, limit=1075)
        note(p, x, 270, lessons[j], 1060, 23, INK, 4)
    c.showPage()


def routes(c, n, pair):
    p = page(
        c,
        n,
        "L    /    急救与转运",
        "抢救至急诊 CT 的室内距离增加了 18.6 米",
        "仅绘制冻结任务 T18    /    分段复核另计",
    )
    for j, q in enumerate(pair):
        x = 76 + 1148 * j
        trip = next(t for t in q["walks"] if t["id"] == "T18")
        p.text(
            x,
            1397,
            f"{'V2    /    L3' if not j else 'V2.1'}      急救往返 {trip['indoor']:.1f} m",
            27,
            TEAL,
            True,
        )
        m = diagram(c, q, (x, 760, 1065, 565), "movement")
        m.route(trip, RED)
        p.text(x, 692, "急救门  /  分级  /  抢救  /  急诊 CT  /  抢救  /  病床电梯  /  急救门", 22, INK, True)
    sections = [
        ("N03-P01", "抢救 1   至  急诊 CT"),
        ("N03-O02", "抢救 1   至  留观 1"),
        ("N03-R02", "抢救 1   至  病床电梯 1"),
        ("P01-R02", "急诊 CT   至  病床电梯 1"),
    ]
    rows = [["附加单程测量", "V2   m", "V2.1   m", "变化  m"]]
    for k, name in sections:
        a, b = [q["audit"]["paths"]["distances"][k] for q in pair]
        rows.append([name, f"{a:.2f}", f"{b:.2f}", f"{b-a:+.2f}"])
    table(p, 76, 570, 1090, rows, [46, 18, 18, 18], 84)
    fact(
        p,
        1225,
        587,
        "急诊和急救出现不同结果",
        "急诊 T19 从 576.3 m 降至 399.2 m。急诊诊室至超声从 53.8 增至 77.5 m，超声至留观从 88.8 降至 46.1 m。急救 T18 的病床梯与急诊 CT 仍远。",
        1040,
    )
    fact(
        p,
        1225,
        345,
        "用门位校核相邻关系",
        "细分距离沿获准开口、房内停靠点和避柱路径重算。表中另测的四段不计入冻结均程。急救门仍先进入连廊，入口方向正确并不能保证首达。",
        1040,
    )
    c.showPage()


def waiting(c, n, runs):
    p = page(
        c,
        n,
        "M  S    /    服务界面",
        "任务书保留了工位数，图面能支持多少工位",
        "橙圈为公众停靠窗口，蓝圈为工作门    /    两侧按各自比例尺",
    )
    for j, (size, keys, title) in enumerate(
        [
            ("M", ["J01", "J02", "J03", "J04", "J05"], "M    调剂与药库相通，取药工作面仍分离"),
            ("S", ["J01", "J02"], "S    取药和调剂药库共墙，另设独立窗口"),
        ]
    ):
        x = 76 + j * 1148
        q = runs[size][1]
        p.text(x, 1392, title, 28, TEAL, True)
        frame = (x, 822, 1070, 502)
        span = tuple(v + 2 for v in crop(c, q, keys, None))
        m = crop(c, q, keys, frame, span)
        bar(p, m.scale, x, 760)
    rows = [
        ["本轮", "服务空间", "任务书座位或工位", "面宽 × 进深 m", "目标面积 ㎡", "实际净面积 ㎡", "图上窗口"]
    ]
    for size, k in [("L", "B01"), ("L", "J02"), ("M", "J01"), ("M", "J02"), ("S", "J01")]:
        q = runs[size][1]
        r = q["project"]["rooms"][k]
        w, h = measures(q["plan"], k)
        ports = [d for d in q["plan"]["doors"] if d["a"] == k and d["kind"] == "window"]
        rows.append(
            [
                size + "    " + k,
                r["name"],
                r["places"],
                f"{w:.1f} × {h:.1f}",
                r["area"],
                f"{q['clear'][k]:.2f}",
                f"{len(ports)} 处" if ports else "—",
            ]
        )
    table(p, 76, 658, 2232, rows, [11, 14, 18, 16, 13, 16, 12], 66, 21)
    p.text(
        76,
        217,
        "取药间均以一个 1.05 m 窗口表示公众服务关系。还需布置连续柜台、设备、排队和回转空间，才能判断工位容量。",
        23,
        RED,
        True,
    )
    p.text(
        76,
        150,
        "M 还存在面积超配。无障碍卫生间 A09 目标 12 ㎡，实际 18.56 ㎡。单元进深及短边下限共同限制了面积调整。",
        22,
        DIM,
    )
    c.showPage()


def department(c, n, pair):
    from statistics import median

    p = page(
        c,
        n,
        "M    /    患者与工作人员",
        "候诊和工作间到五间诊室的行程都缩短了",
        "同一比例    /    补测单程以米计，不并入 15 项任务均值",
    )
    keys = [f"B{i:02}" for i in range(1, 9)]
    span = tuple(map(max, zip(*(crop(c, q, keys, None) for q in pair))))
    rows = [["起点与人群", "B02", "B03", "B04", "B05", "B06", "中位数", "最远"]]
    for i, q in enumerate(pair):
        x = 76 + 1148 * i
        label = "V2.1" if i else "V2"
        p.text(x, 1396, label + "     /     内科候诊、诊察与工作", 27, TEAL, True)
        m = crop(c, q, keys, (x, 920, 1075, 417), span)
        from layout_engine.journeys import journeys

        request = dict(id="B01-B06", role="patient", gate="main", stops=["B01", "B06"])
        walks, errors = journeys(q["project"] | dict(trips=[request]), q["intent"], q["plan"])
        if errors or walks[0]["indoor"] != q["audit"]["paths"]["distances"][request["id"]]:
            raise ValueError("consultation route mismatch")
        doors = walks[0]["doors"]
        points = walks[0]["points"]
        start = points.index(q["plan"]["doors"][doors[0]]["point"])
        end = points.index(q["plan"]["doors"][doors[-1]]["point"])
        m.chain(points[start : end + 1], RED, 3.2)
        for index in (start, end):
            m.dot(*m.at(points[index]), 6, RED)
        bar(p, m.scale, x, 868)
        p.text(x + 1070, 868, "红线为候诊至 B06 的门间走法，表内含房内段", 19, DIM, False, "right")
        distances = q["audit"]["paths"]["distances"]
        for source, actor in [("B01", "候诊    患者"), ("B08", "工作    医护")]:
            vals = [distances[f"{source}-B{i:02}"] for i in range(2, 7)]
            rows.append(
                [f"{label}    {source}   {actor}", *[f"{v:.2f}" for v in vals + [median(vals), max(vals)]]]
            )
    table(p, 76, 764, 2232, rows, [23, 11, 11, 11, 11, 11, 11, 11], 69)
    a, b = (q["audit"]["paths"] for q in pair)
    v = b["distances"]["B02-J02"]
    delta = b["window_to_centre"]
    fact(
        p,
        76,
        355,
        "取药路径的终点变化",
        f"诊室 B02 到取药 J02 从 {a['distances']['B02-J02']:.3f} m 降至 {v:.3f} m。新路径止于窗口。仅作敏感性估算，若从窗位延伸至房内停靠点，需另加 {delta:.3f} m。患者实际无权穿窗。",
        1054,
    )
    fact(
        p,
        1224,
        355,
        "接近药库与进入药库",
        "T11 供应路径中，医材库至药库从 101.183 m 降至 16.973 m。两者仍通过走廊联系。调剂与药库之间的直连门只允许医护通过，不能替代物流接入。",
        1065,
    )
    c.showPage()
