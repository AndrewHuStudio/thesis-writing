"""Building graph, actual movement, diagnostic depth and full-resolution vector plans."""

from math import hypot
from shapely import Polygon, box, union_all
from .draw import Pen, Map, W, H, INK, DIM, TEAL, RED, WHITE, BG, ZONE, GOLD
from .atlas import north, bar
from layout_engine.site import redline

LEAF = "#d4ebd6"
GREEN = "#326647"
BLUE = "#345590"
AMBER = "#efb53c"


def page(c, n, tag, title, right):
    p = Pen(c)
    p.rect(0, 0, W, H, WHITE)
    p.rect(76, 1587, 68, 44, TEAL)
    p.text(110, 1609, f"{n:02}", 23, WHITE, True, "mid")
    p.text(166, 1609, "MEDIPLAN    /    建筑空间组织自主构思     +     " + tag, 22, TEAL, True)
    p.text(76, 1523, title, 49, INK, True, limit=1570)
    p.text(W - 76, 1520, right, 23, DIM, False, "right", 620)
    p.path([(76, 1462), (W - 76, 1462)], INK, 2)
    p.path([(76, 85), (W - 76, 85)], DIM, 0.9)
    p.text(
        76,
        46,
        "医疗建筑首层    /    冻结任务书    ·    北向朝上    ·    室内行程从实际建筑门起算    ·    未作规范审查",
        18,
        DIM,
    )
    p.text(W - 76, 46, getattr(c, "edition", "MediPlan V2      /      2026.12.22"), 18, TEAL, True, "right")
    return p


def note(p, x, y, s, w, size=23, color=DIM, lines=4):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    line = ""
    for ch in s.replace("\n", " "):
        if stringWidth(line + ch, "R", size) > w:
            p.text(x, y, line, size, color)
            y -= size * 1.55
            lines -= 1
            if lines == 0:
                return y
            line = ""
        line += ch
    if line:
        p.text(x, y, line, size, color)
    return y - size * 1.55


def bounds(q):
    return union_all([box(*r) for r in q["plan"]["boxes"].values()]).bounds


def site_bounds(q):
    x, y, u, v = redline(q["project"]).bounds
    return x - 15, y - 15, u + 15, v + 15


def courts(m, labels=True):
    for i, g in enumerate(m.plan.get("courts", []), 1):
        poly = Polygon(g["outline"])
        m.chain(poly.exterior.coords, GREEN, 1.5, LEAF)
        if labels:
            x, y = poly.representative_point().coords[0]
            a, b = m.at((x, y))
            m.text(a, b, f"庭 {i}", min(19, m.scale * 2.4), GREEN, True, "mid")


def diagram(c, q, frame, mode="graph", region=None):
    m = Map(c, q, region or bounds(q), frame)
    m.chain(m.shape.exterior.coords, INK, 2, WHITE)
    courts(m, False)
    for k, r in m.cells.items():
        room = q["project"]["rooms"].get(k)
        if room:
            if mode == "depth":
                fill = (
                    RED
                    if r.centroid.distance(m.shape.boundary) > 12
                    else LEAF if r.boundary.intersection(m.shape.boundary).length >= 1 else "#e2e7eb"
                )
            elif mode == "zones":
                fill = ZONE[room["zone"]][0]
            else:
                fill = "#e4ebee"
        else:
            fill = "#fff4dd" if mode != "graph" else "#bde0de"
            if m.plan["kinds"][k] == "hall":
                fill = AMBER if k == "$hall" else "#fad49b"
        m.chain(r.exterior.coords, WHITE, 0.54, fill)
    if mode == "graph":
        for door in m.plan["doors"]:
            if door["kind"] != "open":
                continue
            for name in (door["a"], door["b"]):
                rect = m.cells[name]
                center = rect.centroid.coords[0]
                x, y = door["point"]
                elbow = (x, center[1]) if door["axis"] == 1 else (center[0], y)
                m.chain([center, elbow, (x, y)], TEAL, 3.4)
        for k, cell in m.cells.items():
            if m.plan["kinds"][k] == "hall":
                pt = m.at(cell.centroid.coords[0])
                m.dot(*pt, 10 if k == "$hall" else 7, RED if k == "$hall" else GOLD)
    for d in m.plan["doors"]:
        if d["kind"] == "entry":
            m.dot(*m.at(d["point"]), 6, RED if d["anchor"] == "main" else INK)
    return m


def stats(q):
    r = q["review"]["metrics"]
    i = q["info"]
    g = i["arrivals"]
    return [
        f'{i["footprint"]:,.0f}',
        str(r["facade_rooms"]),
        str(r["deep"]),
        str(r["cycles"]),
        str(len(r["gardens"])),
        f'{i["mean"]:.2f}',
        f'{sum(v["matched"] for v in g.values())}/{len(g)}',
    ]


def marks(m):
    # Door symbols are entirely outside the threshold. No redline-to-door lines.
    for i, g in enumerate(m.p["layout_site"]["entrance_anchors"], 1):
        d = next(t for t in m.plan["doors"] if t.get("anchor") == g["id"])
        x, y = m.at(d["point"])
        a, b = m.at(d["path"][-2])
        z = hypot(x - a, y - b)
        u, v = (a - x) / z, (b - y) / z
        ink = RED if g["id"] == "emergency" else TEAL
        m.path(
            [(x, y), (x + u * 11 - v * 6, y + v * 11 + u * 6), (x + u * 11 + v * 6, y + v * 11 - u * 6)],
            ink,
            1,
            ink,
        )
        m.dot(x + u * 23, y + v * 23, 10, ink)
        m.text(x + u * 23, y + v * 23, i, 13, WHITE, True, "mid")


def floor(c, n, code, title, q):
    info = q["info"]
    p = page(
        c,
        n,
        code + "    /    首层平面",
        code + "    " + title,
        f'{info["rooms"]} 间    ·    {info["footprint"]:,.1f} ㎡    ·    选案 {info["selected"]["study_revision"]}.{info["selected"]["candidate"]}',
    )
    m = Map(c, q, bounds(q), (120, 225, 1690, 1145))
    m.floor()
    if getattr(c, "unit_book", False):
        x0, y0, x1, y1 = bounds(q)
        x, y = m.at((x0, y0))
        u, v = m.at((x1, y1))
        p.path([(x, 1420), (u, 1420)], DIM, 1)
        p.path([(64, y), (64, v)], DIM, 1)
        for t in [x, u]:
            p.path([(t - 6, 1414), (t + 6, 1426)], DIM, 1.8)
        for t in [y, v]:
            p.path([(58, t - 6), (70, t + 6)], DIM, 1.8)
        p.text((x + u) / 2, 1441, f"总宽  {x1-x0:.1f} m", 17, DIM, True, "mid")
        p.text(44, (y + v) / 2, f"总深  {y1-y0:.1f} m", 17, DIM, True, "mid", angle=90)
    courts(m)
    if info["recess"]:
        from layout_engine.boundaries import enclosure

        for gap in enclosure(m.plan)["voids"]:
            m.chain(gap["outline"], RED, 1.4, "#ffd2be", dash=[5, 3])
        p.text(480, 150, f'红虚线   疑似凹隙 {info["recess"]:.2f} ㎡', 17, RED, True)
    marks(m)
    bar(p, m.scale, 110, 148)
    north(p, 1828, 1400)
    p.text(
        1810,
        150,
        (
            "总尺寸按轴线计    /    代号后列净面积（㎡）   /   蓝绿 公共门    紫 工作门    蓝 直连门    橙 窗口    红 入口"
            if "care" in q["intent"]
            else "房间代号后列净面积（㎡）   /   蓝绿为公共门，紫色为工作门，红色为外门"
        ),
        17,
        DIM,
        False,
        "right",
    )
    x = 1886
    p.text(x, 1408, "用地与来向", 25, INK, True)
    site = Map(c, q, site_bounds(q), (x + 19, 1105, 375, 264))
    border = redline(q["project"])
    from layout_engine.site import domain

    site.chain(border.exterior.coords, RED, 1.2, "#eff4ed")
    site.chain(domain(q["project"]).exterior.coords, TEAL, 1, WHITE, [5, 3])
    site.chain(site.shape.exterior.coords, TEAL, 1, TEAL)
    courts(site, False)
    for i, g in enumerate(q["project"]["layout_site"]["entrance_anchors"], 1):
        pt = site.at(g["point"])
        site.dot(*pt, 10, INK)
        site.text(*pt, i, 12, WHITE, True, "mid")
    for i, g in enumerate(q["project"]["layout_site"]["entrance_anchors"]):
        p.text(x + (i % 2) * 218, 1060 - (i // 2) * 37, f'{i+1}   {g["label"]}', 18, DIM, limit=192)
    p.path([(x, 944), (W - 76, 944)], INK, 1)
    p.text(x, 899, "功能分区", 25, INK, True)
    zones = {r["zone"] for r in m.p["rooms"].values()}
    y = 850
    for k, (color, label) in ZONE.items():
        if k in zones:
            p.rect(x, y - 11, 38, 22, color)
            p.text(x + 55, y, label, 20)
            y -= 37
    p.path([(x, 316), (W - 76, 316)], INK, 1)
    r = stats(q)
    for j, (label, value) in enumerate(
        zip(["室内均程", "入口首达", "临外墙房间", "深处房间"], [r[5] + " m", r[6], r[1], r[2]])
    ):
        p.text(x, 280 - j * 49, label, 20, DIM)
        p.text(W - 76, 280 - j * 49, value, 24, TEAL, True, "right")
    c.showPage()


def pair(c, n, code, q, old, brief):
    p = page(
        c, n, code + "    /    同场地对照", "从公共节点看组团联系", "左为上一轮选案    /    右为本轮选案"
    )
    for x, item, label in [(80, old, "上一轮"), (1220, q, code)]:
        p.text(x, 1400, label, 28, TEAL, True)
        dims = [bounds(case) for case in (q, old)]
        w = max(t[2] - t[0] for t in dims)
        h = max(t[3] - t[1] for t in dims)
        a, b, u, v = bounds(item)
        region = ((a + u - w) / 2, (b + v - h) / 2, (a + u + w) / 2, (b + v + h) / 2)
        diagram(c, item, (x, 903, 1060, 438), "graph", region)
        diagram(c, item, (x, 411, 1060, 438), "depth", region)
        for j, (key, value) in enumerate(
            zip(["占地 ㎡", "临外墙", "深处", "独立环", "内院", "均程 m", "首达"], stats(item))
        ):
            a = x + 154 * j
            p.text(a, 342, key, 19, DIM)
            p.text(a, 293, value, 28, INK, True)
    p.path([(80, 245), (2304, 245)], TEAL, 1)
    p.text(
        80,
        202,
        "上图    蓝绿线按实际开口连接公共空间，橙色为厅，绿色为院。下图    绿为临外墙，红为深处，灰为其余房间。两图按相同比例居中绘制。",
        21,
        DIM,
    )
    p.text(80, 142, brief, 24, INK, True, limit=2200)
    c.showPage()


def movement(c, n, items, old):
    p = page(
        c,
        n,
        "L    /    路径复核",
        "同一项医疗任务，在四张图里怎么走",
        "标注为实际建筑门出发并返回的完整距离",
    )
    for i, (code, q) in enumerate([("上一轮", old), *items]):
        x = 85 + i * 560
        p.text(x + 251, 1400, code, 27, INK, True, "mid")
        for j, (key, color) in enumerate([("T01", BLUE), ("T18", TEAL), ("T19", RED)]):
            y = 1034 - 400 * j
            w = next(w for w in q["walks"] if w["id"] == key)
            m = diagram(c, q, (x + 8, y, 485, 305), "movement")
            m.route(w, color)
            p.text(x + 250, y - 40, f'{w["role"]}    {w["indoor"]:.1f} m', 22, color, True, "mid")
    p.text(
        76,
        125,
        "圆点为停靠空间，门字为起终点。折返段会重叠。各图放大至同一图框，距离按测量值比较。",
        20,
        DIM,
    )
    c.showPage()


def synthesis(c, n, items):
    p = page(
        c,
        n,
        "L    /    形制对照",
        "公共中心、临床组团与庭院如何组合",
        "同一任务书    /    橙为共享厅，绿为露天内院",
    )
    for i, (code, title, q) in enumerate(items):
        x = 76 + i * 752
        p.text(x, 1404, code + "   " + title, 29, INK, True, limit=700)
        diagram(c, q, (x, 927, 696, 401), "zones")
        diagram(c, q, (x, 446, 696, 401))
        plan = q["plan"]
        s = stats(q)
        p.text(
            x,
            368,
            f'{len(q["intent"]["sections"])} 组诊疗带    /    {sum(k=="hall" for k in plan["kinds"].values())} 处厅及中庭    /    {s[3]} 个独立交通环',
            22,
            TEAL,
            True,
        )
        p.text(
            x,
            308,
            f'内院 {s[4]} 处     ·     垂直伸出翼 {len(q["intent"]["rays"])} 处     ·     均程 {s[5]} m',
            21,
            DIM,
        )
        garden = plan["courts"]
        note(
            p,
            x,
            249,
            (
                ("内院按图中编号依次为" + "、".join(g["name"] for g in garden) + "。名称沿用设计意图。")
                if garden
                else "没有露天内院。共享中庭按首层通行厅计算，顶光与上部空间均未核验。"
            ),
            681,
            20,
            DIM,
        )
    c.showPage()


def evidence(c, n, items):
    p = page(
        c,
        n,
        "联合运行    /    设计证据",
        "从设计判断到实测反馈",
        "下列为运行记录摘要，图上结果按独立复核值报告",
    )
    for j, (label, x) in enumerate(
        [
            ("委托与选案", 76),
            ("Analyst   /   需求侧重", 420),
            ("Topology   /   实际落实", 1010),
            ("Layout 与 Lead   /   试排和选择", 1640),
        ]
    ):
        p.text(x, 1396, label, 24, TEAL, True)
    for i, (code, _, q) in enumerate(items):
        y = 1318 - i * 193
        info = q["info"]
        rev = q["review"]
        p.path([(76, y + 39), (2304, y + 39)], "#b7c8cb", 1)
        p.text(76, y, code, 28, INK, True)
        p.text(76, y - 50, info["batch"], 22, DIM)
        sel = info["selected"]
        org = rev["revision"]["ground_organization"]
        p.text(76, y - 100, f'组织 {org}   试排 {sel["study_revision"]}   方案 {sel["candidate"]}', 18, DIM)
        p.text(
            76,
            y - 133,
            "模型请求 "
            + " / ".join(str(info["model_requests"][k]) for k in ["analyst", "topology", "layout", "lead"]),
            17,
            DIM,
        )
        criteria = rev["criteria"]
        chosen = criteria["daylight" if code == "L2" else "clinical"]
        note(p, 420, y, "「" + chosen[:112] + ("…" if len(chosen) > 112 else "") + "」", 545, 18, INK, 5)
        groups = q["intent"]["sections"]
        units = [" ".join(k for g in row["parts"] if isinstance(g, list) for k in g) for row in groups]
        note(
            p,
            1010,
            y,
            "从主门向内   "
            + "   /   ".join(units)
            + (
                "    翼部 " + "、".join(" ".join(r["units"]) for r in q["intent"]["rays"])
                if q["intent"]["rays"]
                else ""
            ),
            565,
            21,
            INK,
            3,
        )
        p.text(
            1010,
            y - 130,
            "贴建间隔数 "
            + str(sum(not k["gap"] for k in q["intent"]["joins"]))
            + "    ·    跨接数 "
            + " / ".join(str(len(k["nodes"])) for k in q["intent"]["joins"]),
            18,
            DIM,
            limit=558,
        )
        first = rev["history"][0]
        initial = [w["mean"] for w in first["feedback"] if not w["errors"]]
        first_text = "首轮无解" if not initial else f"首轮最短均程 {min(initial):.1f} m"
        p.text(1640, y, first_text + f'    →    选案 {info["mean"]:.1f} m', 22, INK, True)
        ctrl = info["control"]
        p.text(
            1640,
            y - 49,
            f'目标进深 {ctrl["depth"]} m    柱距 {ctrl["pitch"]} m    科廊 {ctrl["branch"]} m',
            20,
            DIM,
        )
        missed = [
            g["label"]
            for g in q["project"]["layout_site"]["entrance_anchors"]
            if not info["arrivals"][g["id"]]["matched"]
        ]
        note(
            p,
            1640,
            y - 99,
            ("未首达   " + "、".join(missed)) if missed else "全部入口均直达预定联系空间。",
            647,
            19,
            RED if missed else TEAL,
            2,
        )
    p.text(
        76,
        121,
        "请求数依次为 Analyst、Topology、Layout、Lead。科室代号见首层图房间编号前缀。初轮与选案可能跨组织版本，不能归因于单一尺度。",
        19,
        DIM,
    )
    c.showPage()


def clinical(c, n, q):
    p = page(
        c,
        n,
        "L4    /    逐带指定科室",
        "急救与留观同廊，转运还要走多远",
        "左为急救转运    /    右为急诊就医",
    )
    for j, (color, key) in enumerate([(TEAL, "T18"), (RED, "T19")]):
        w = next(t for t in q["walks"] if t["id"] == key)
        x = 80 + 1135 * j
        p.text(x, 1373, w["role"] + "    " + f'{w["indoor"]:.2f} m', 31, color, True)
        m = diagram(c, q, (x + 24, 669, 1010, 617), "movement")
        m.route(w, color)
        stations = ["入口" if k == "@" else q["plan"]["names"][k] for k in w["stops"]]
        note(p, x, 580, "  →  ".join(stations), 1032, 23, INK, 3)
    p.path([(76, 435), (2304, 435)], TEAL, 1.5)
    p.text(76, 365, "空间调整", 26, INK, True)
    note(
        p,
        320,
        365,
        "Topology 指定第六带从西侧急救、留观向急诊医技和急诊手术展开。实际急救门直接进入急救与留观共用科廊，急诊往返比基准缩短 183.48 m。",
        1920,
        24,
    )
    p.text(76, 232, "遗留问题", 26, INK, True)
    note(
        p,
        320,
        232,
        "抢救室与急诊 CT 分处联系节点两边，抢救后到病床电梯还要跨过院边的折廊，再按任务返回原门。急救全程比基准增加约 214 m。下一步要同时校核抢救、CT 和病床电梯的相对位置。",
        1920,
        24,
    )
    c.showPage()


def feedback(c, n, items):
    from core.store import Store
    from tools.group_brief import STUDY
    from layout_engine.validation import geometry_id
    from .run import DATA

    p = page(
        c,
        n,
        "设计回合    /    发布前反馈",
        "改动组团后，哪些行程变短了",
        "同一运行里的前一版可行试排与 Lead 最终选案",
    )
    for j, code in enumerate(("L1", "L2")):
        q = next(item for k, t, item in items if k == code)
        folder = DATA / q["info"]["batch"]
        db = Store(folder / "L.sqlite3")
        rev = max(v["revision"] for v in q["review"]["history"] if v["organization"] == 1)
        study = db.read_revision(STUDY, rev)[0]
        candidates = [(w["mean"], i) for i, w in enumerate(study["report"]) if not w["errors"]]
        _, idx = min(candidates)
        trial = study["trials"][idx]
        if geometry_id(trial["plan"]) != trial["metrics"]["plan_id"]:
            raise ValueError("unverified earlier drawing")
        base = dict(project=q["project"], plan=trial["plan"])
        y = 867 - j * 638
        for x, item, label, row in [
            (85, base, "前版", study["report"][idx]),
            (
                822,
                q,
                "选案",
                q["review"]["history"][-1]["feedback"][q["info"]["selected"]["candidate"] - 1],
            ),
        ]:
            p.text(x, y + 524, code + "   /   " + label, 25, TEAL, True)
            diagram(c, item, (x, y + 101, 652, 365), "zones")
            routes = row["routes"]
            p.text(
                x,
                y + 40,
                f'均程 {row["mean"]:.1f} m    ·    急救 {routes["T18急救"]:.1f} m    ·    急诊 {routes["T19急诊"]:.1f} m',
                20,
                INK,
                True,
            )
        if j == 0:
            title = "急诊医技移近抢救区"
            lines = [
                "Layout 在首版组织下反复试算。Lead 再次委派 Topology，后者调整检验、急诊医技和留观的位置。",
                "第三带容纳急救、急诊医技及急诊手术，留观落到第四带。急救行程缩短约 183 m，急诊行程却增加约 54 m。",
                "四处内院得到保留。虽然模型说明称留观与急救同带，实际生成结果并未兑现这一点。",
            ]
        else:
            title = "从九带贴接改成六带加翼"
            lines = [
                "首轮三张图均可达，仅主门直达目标。布局反馈后重新组织，住院首层与住院交通转入北向翼。",
                "急救门现在直达急救科廊，急诊往返缩短约 46 m。住院首达仍未解决，均程增加约 107 m。",
                "Lead 从新组织中选案。原组织过期后无法直接回选，导致原先较短的均程未能保留。",
            ]
        p.text(1565, y + 524, title, 28, INK, True)
        for k, line in enumerate(lines):
            note(p, 1565, y + 443 - k * 142, line, 714, 22, DIM, 4)
    p.path([(76, 843), (2300, 843)], "#bac9ce", 1)
    p.text(
        76,
        133,
        "前版取首次组织最后一轮中均程最短的可行试排，属于离线对照。方案与尺度均可能变化，不能将差值全部归于某一项调整。",
        20,
        DIM,
    )
    c.showPage()
