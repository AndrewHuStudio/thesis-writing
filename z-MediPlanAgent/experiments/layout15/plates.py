"""Vector atlas of measured plans, working details, controls, service routes and rejected openings."""

from collections import Counter
from statistics import median

import pymupdf as pdf

from core.workspace import ROOT
from experiments.layout11.survey import inputs
from experiments.layout14.batch import read, write
from experiments.layout14.draw_dims import measurements
from tools.layout15.measure import extents, schedule

from .audit import QUERIES, issued, old
from .draw import (
    ACCENT,
    GREY,
    INK,
    PALE,
    SEA,
    Board,
    View,
    draw_base,
    fit_labels,
    sheet,
)
from .draw import BASE as WHITE
from .survey import BASE

TARGET = ROOT / "../docs/layout/layout15"
NAMES = {
    "Base": "两科",
    "Mixed": "三科",
    "Medium": "五科",
    "Large": "七科",
    "Campus": "十科",
    "Regional": "十三科",
}


def plan(label):
    return old(label[:-3]) if label.endswith("-14") else issued(label)["plan"]


def miniature(g, p, frame, marks=False):
    f = View(measurements(p)["bounds_m"], frame, 25)
    draw_base(g, p, f, marks=marks)
    return f


def pair(g, plans, caption):
    for i, p in enumerate(plans):
        x = 58 + 1120 * i
        g.text(x, 210, caption[i], 31, INK, True)
        if i:
            g.line((1150, 177), (1150, 1385), PALE, 1.8)
        yield x, miniature(g, p, (x, 265, x + 1060, 1255))


def line(g, f, coords, color):
    pts = [f(tuple(v)) for v in coords]
    g.path(pts, WHITE, 8)
    g.path(pts, color, 4.8)
    for pt in [pts[0], pts[-1]]:
        g.dot(pt, 8, color, WHITE)


def comparison(doc, summary):
    g = Board(
        doc,
        "同一用地、五个科室、35 间诊室",
        "新旧对照",
        "红线为沿东西或南北连续通过的最长公共净空，要求 900 mm 宽，扣除墙柱，不计可移动家具。两图各自按版面缩放。",
    )
    keys = ["Medium-14", "Medium-linked"]
    for i, (x, f) in enumerate(
        pair(g, [plan(k) for k in keys], ["Layout14    /    集中服务", "Layout15    /    分科候诊与连续后场"])
    ):
        q = summary[keys[i]]
        line(g, f, q["straight"]["line"], ACCENT)
        g.text(
            x,
            260,
            f"{q['count']} 间实体房    ·    {q['categories']} 类用途    ·    诊室有 {q['distinct_consult']} 种净面积",
            24,
            GREY,
        )
        g.text(
            x,
            1315,
            f"直通段   {q['straight']['m'] * 1000:.0f} mm      最大单厅   {q['largest_lobby']:.1f} m²",
            27,
            ACCENT,
            True,
        )
        g.text(
            x,
            1370,
            f"实体房 P90 / P10   {q['ratio']:.2f}       患者全程均值   {q['full_m'] * 1000:.0f} mm",
            23,
            INK,
        )
    g.finish()


def zoom(g, p, rect, frame, *, details=True):
    # Clip the vector page, including arcs and wall fills. It stays sharp at print magnification.
    info = measurements(p)
    bounds = info["bounds_m"]
    with pdf.open() as small:
        x0, y0, x1, y1 = bounds
        step = 43 if details else 58
        width, height = (x1 - x0) * step + 100, (y1 - y0) * step + 100
        f = View(bounds, (50, 50, width - 50, height - 50))
        board = Board.__new__(Board)
        board.page = small.new_page(width=width, height=height)
        from .draw import FONT

        for key, font in FONT.items():
            board.page.insert_font(fontname=key, fontbuffer=font.buffer)
        board.shape = board.page.new_shape()
        draw_base(board, p, f, marks=True)
        if details:
            fit_labels(board, f, p, info, detail=True)
        board.finish()
        x, y, u, v = rect
        crop = pdf.Rect(*f((x, v)), *f((u, y))) & board.page.rect
        g.page.show_pdf_page(pdf.Rect(frame), small, 0, clip=crop)


def detail(doc, summary):
    g = Board(
        doc,
        "入口、挂号与取药如何衔接",
        "五科方案    /    局部",
        "门扇弧线表示开启范围，紫红色表示服务窗口。面积取墙内净面并扣除柱脚。家具与设备仅表示占位。",
    )
    p = plan("Medium-linked")
    schedule(p)
    rect = extents(
        [s for s in p["rooms"] if s.get("sector") in {"entry", "front", "store"} or s["id"] == "lobby"]
    )
    x, y, u, v = rect
    zoom(g, p, (x - 0.35, y - 0.35, u + 0.35, v + 0.35), (46, 232, 1555, 1370))
    g.text(57, 212, "入口、窗口和药房后场", 29, INK, True)
    g.text(1620, 212, "服务空间的面积层次", 28, INK, True)
    med = summary["Medium-linked"]["median_m2"]
    for i, (k, label) in enumerate(
        [
            ("weak_current", "弱电间"),
            ("clean", "清洁间"),
            ("ordinary", "普通诊室"),
            ("expert", "专家诊室"),
            ("specialist", "专科诊室"),
            ("therapy", "治疗室"),
            ("draw", "采血室"),
            ("medicine_store", "药品储存"),
            ("waiting", "分科候诊"),
            ("dispensing", "调剂药房"),
            ("lobby", "门诊大厅"),
        ]
    ):
        j = 295 + i * 76
        g.text(1620, j, label, 22, INK)
        g.text(2235, j, f"{med[k]:.1f} m²", 23, SEA, True, 1)
        g.rect(1620, j + 15, 1620 + med[k] * 3.5, j + 25, SEA if i >= 8 else "9DC9C2")
    g.text(1620, 1170, "按用途列本方案净面积中位数。", 20, GREY)
    g.text(1620, 1250, "取药窗口面向大厅，调剂区由收发通道进入。", 21, INK, True)
    g.text(1620, 1294, "调剂与取药之间保留内部传递窗。", 21, INK)
    g.text(1620, 1338, "设备间与药品储存共用后场走廊，分别设门。", 21, INK)
    g.finish()


def network(doc, summary):
    g = Board(
        doc,
        "五科门诊的患者与后勤路径",
        "实际通行复核",
        "线路取避柱重算结果。每个诊室等权计一次，未按日门诊量加权。右侧两条线路各选对应角色的最长行程。",
    )
    r = issued("Medium-linked")
    p = r["plan"]
    paths = r["clearance"]["routes"]
    journeys = sorted(paths["full"], key=lambda v: v["length_m"])
    t = journeys[len(journeys) // 2]
    rs = {s["id"]: s for s in p["rooms"]}
    for i, (x, f) in enumerate(pair(g, [p, p], ["患者    /    完整就诊链", "医护与污物    /    工作通道"])):
        if not i:
            line(g, f, t["points"], "AD4528")
            g.text(x, 255, "经主入口、挂号、分科候诊、诊室、检查、缴费和取药返回。", 21, GREY)
            g.text(
                x,
                1310,
                f"中位行程样例    {rs[t['target']]['name']}     {1000 * t['length_m']:.0f} mm",
                26,
                ACCENT,
                True,
            )
            g.text(x, 1364, "入口至诊室的往返与包含检查取药的全程分别统计。", 22, INK)
        else:
            g.text(x, 255, "绿色为医护路径，紫色为污物外运。相同任务书下只调整后场接入。", 21, GREY)
            for role, tone in [("staff", SEA), ("waste", "793E85")]:
                route = max(paths[role], key=lambda r: r["length_m"])
                line(g, f, route["points"], tone)
            a, b = summary["Medium-fold"], summary["Medium-linked"]
            g.text(
                x,
                1310,
                f"医护穿候诊    {a['staff_wait']} → {b['staff_wait']} / {b['staff_count']}     污物经厅    {a['waste_public']} → {b['waste_public']} / {b['waste_count']}",
                26,
                SEA,
                True,
            )
            g.text(
                x,
                1364,
                f"仍有约 {b['clean_soiled_overlap_m'] * 1000:.0f} mm 洁污共用路段，尚未完全分流。",
                22,
                INK,
            )
    g.finish()


def evidence(doc):
    g = Board(
        doc,
        "真实案例中的诊区与工作空间",
        "标注试样    /    15、60",
        "图源为项目标注试样原图。15 号使用原图局部，60 号保留原图编号。统计仅含通过本轮筛选的标注对象。",
    )
    samples = inputs()[0]
    other = next(s for s in samples if s["sample_id"] == "60")
    images = [BASE.parent / "layout14/precedents/15_rooms.png", ROOT.parent / other["files"]["image"]["path"]]
    for i, img in enumerate(images):
        x = 54 + 1120 * i
        g.text(
            x,
            220,
            ["15    盐城市妇幼保健院    /    首层局部", "60    埃弗里特诊所斯莫基角医疗中心"][i],
            28,
            INK,
            True,
        )
        g.page.insert_image(pdf.Rect(x, 270, x + 1060, 910), filename=str(img))
        rows = [
            r for r in read(BASE / ("test.json" if i else "train.json")) if r["plan"] == ("60" if i else "15")
        ]
        count = Counter(r["kind"] for r in rows)
        g.text(
            x,
            997,
            f"全图筛选结果    {count['consultation']} 个诊室对象    /    {count['hall']} 个厅类对象",
            24,
            SEA,
            True,
        )
        lines = [
            [
                "图中诊室沿短廊成列，候诊集中在诊区一侧，卫生间和辅助房靠端部。",
                "这张图有双向尺寸链，可估算实际面积。其诊室面积中位数为",
                f"{median(r['sqm'] for r in rows if r['kind'] == 'consultation'):.1f} m²。诊室所属的具体门诊范围仍待核实。"
                if not i
                else "",
            ],
            [
                "图中 3 至 5 号诊区内部有成组的工作台，后场用房沿外侧布置。",
                "本图只参与留出比较，未核定米制尺度。诊室长宽比中位数为",
                f"{median(r['aspect'] for r in rows if r['kind'] == 'consultation' and r['aspect']):.2f}。目前生成方案仍缺少这类连续的共享工作核心。",
            ],
        ][i]
        for j, t in enumerate(lines):
            g.text(x, 1095 + 60 * j, t, 24, INK, limit=1050)
    g.finish()


def clinic(doc):
    g = Board(
        doc,
        "十三科门诊 · 两个诊区的开间与进深",
        "规模测试    /    局部",
        "两图来自上一页同一栋建筑，保持北向上。局部表列墙内净距，单位为毫米。净面积扣除柱脚。",
    )
    p = plan("Regional-linked")
    s = schedule(p)
    data = measurements(p)
    for i, group in enumerate(["眼科", "内科"]):
        a = 50 + 1120 * i
        g.text(a, 218, group + "    /    " + ("含专科检查" if not i else "常规诊疗"), 28, INK, True)
        x, y, u, v = s["units"][group]
        zoom(g, p, (x - 0.22, y - 0.22, u + 0.22, v + 0.22), (a, 248, a + 606, 1395))
        left = a + 655
        g.text(left, 315, "诊区净尺寸选录", 22, SEA, True)
        rows = [r for r in p["rooms"] if r["group"] == group]
        keys = [
            "nursing",
            "waiting",
            "therapy",
            "exam",
            "ordinary",
            "specialist",
            "expert",
            "office",
            "clean",
            "waste",
        ]
        y = 389
        for key in keys:
            r = next((r for r in rows if r.get("use") == key), None)
            if r is None:
                continue
            k = r["id"]
            g.text(left, y, r["name"].removeprefix(group), 20, INK, True)
            g.text(left + 390, y, " × ".join(data["room_mm"][k]), 20, SEA, True, 1)
            g.text(left + 390, y + 31, f"{data['room_usable_m2'][k]:.1f} m²", 18, GREY, False, 1)
            g.line((left, y + 51), (left + 390, y + 51), PALE)
            y += 95
    g.finish()


def failure(doc):
    g = Board(
        doc,
        "门洞能连通，门扇仍可能相撞",
        "首轮退回    /    十科",
        "左图为保留的失败实体。右图为同一科室在修订方案里的工作通道，两图均取自几何快照，方向随场地放置变化。",
    )
    p = read(BASE / "runs/Campus-fold.json")["plan"]
    q = plan("Campus-fold")
    for i, model in enumerate([p, q]):
        x = 56 + i * 1125
        pts = next(
            d["segment"]
            for d in model["doors"]
            if (
                d["id"] == "J-W0250"
                if not i
                else "内科:side" in d["spaces"] and d["id"].startswith("J-") and d["role"] == "staff"
            )
        )
        a, b = [sum(t) / 2 for t in zip(*pts)]
        zoom(g, model, (a - 5, b - 5, a + 5, b + 5), (x, 272, x + 1040, 1250), details=False)
        g.text(
            x, 220, ["初排    /    两扇门挤在转角", "复排    /    工作通道端部设受控入口"][i], 29, INK, True
        )
        g.text(
            x,
            1328,
            [
                "相邻两段公共交通分别向同一条医护通道开门，开启范围相交。",
                "取消冗余侧向开口，保留端部门。重新检查门扇、柱位和通行净空。",
            ][i],
            22,
            INK,
        )
    g.finish()


def performance(doc, summary):
    g = Board(
        doc,
        "六组同题的面积差异与直通距离",
        "对照    /    14 → 15",
        "同一原始委托，允许重编配套用房。诊室面积按 0.1 m² 分档。全程按每个诊室一条路径取均值。",
    )
    labels = [
        "委托",
        "诊室数",
        "实体房数",
        "诊室面积档数",
        "实体房 P90 / P10",
        "公共直通段  /  mm",
        "患者全程  /  mm",
    ]
    xs = [57, 291, 480, 740, 1036, 1430, 1848]
    for x, t in zip(xs, labels):
        g.text(x, 233, t, 24, SEA, True)
    for j, k in enumerate(QUERIES):
        a, b = summary[k + "-14"], summary[k + "-fold"]
        y = 282 + j * 114
        g.line((56, y), (2245, y), PALE, 1.6)
        row = [
            NAMES[k],
            str(a["clinics"]),
            f"{a['count']} → {b['count']}",
            f"{a['distinct_consult']} → {b['distinct_consult']}",
            f"{a['ratio']:.2f} → {b['ratio']:.2f}",
            f"{a['straight']['m'] * 1000:.0f} → {b['straight']['m'] * 1000:.0f}",
            f"{a['full_m'] * 1000:.0f} → {b['full_m'] * 1000:.0f}",
        ]
        for i, (x, t) in enumerate(zip(xs, row)):
            g.text(x, y + 68, t, 29, ACCENT if i == 6 and b["full_m"] > a["full_m"] else INK, i in {0, 4, 5})
    g.line((56, 982), (2245, 982), SEA, 1.7)
    for i, (title, lines) in enumerate(
        [
            (
                "功能与面积",
                ["实体房剔除厅、廊和门厅。面积分位数之比", "反映大小差异，不能单独判断房间是否适用。"],
            ),
            (
                "大厅与主街",
                ["直通段允许跨越多个厅廊和开口。", "最大单厅长边由 31040 降至 21440 至 22040 mm。"],
            ),
            (
                "仍要付出的路程",
                ["红色标出全程增加的方案。公共直通段缩短，", "分科检查、折返缴费与取药仍会增加步行。"],
            ),
        ]
    ):
        x = 56 + i * 744
        g.text(x, 1080, title, 30, SEA, True)
        for j, t in enumerate(lines):
            g.text(x, 1158 + j * 52, t, 24, INK, limit=690)
    g.text(
        56,
        1357,
        "本页统一对照 Layout14 联合柱网方案与 Layout15 前置候诊方案。后场朝向调整的效果单独比较。",
        21,
        GREY,
    )
    g.finish()


def main():
    summary = read(BASE / "summary.json")
    TARGET.mkdir(exist_ok=True)
    records = {}
    with pdf.open() as doc:

        def plate(label, title, code, note):
            records[label] = sheet(doc, label, title, code, note) | {"page": len(doc)}

        plate(
            "Medium-linked",
            "五科综合门诊首层平面",
            "01    /    连续后场",
            "35 间诊室分属五个候诊单元。门诊大厅连接挂号、取药与两翼主街。尺寸为毫米，面积为平方米。",
        )
        detail(doc, summary)
        comparison(doc, summary)
        network(doc, summary)
        evidence(doc)
        plate(
            "Small-fold",
            "单科门诊首层平面",
            "02    /    紧凑型",
            "单层、3 间诊室。独立入口与分诊相接，弱电间并入后场。本题未委托药房、影像和检验。",
        )
        plate(
            "Base-fold",
            "两科门诊首层平面",
            "03 A    /    前置候诊",
            "同题 A 至 D 均为内科与眼科，各 6 间诊室。A 将影像和检查准备放在西侧主街。",
        )
        plate(
            "Base-bay",
            "两科门诊首层平面",
            "03 B    /    内置候诊",
            "候诊移至诊区内部，检查、治疗与分诊围绕候诊布置。患者进入候诊区要经过一段诊廊。",
        )
        plate(
            "Base-court",
            "两科门诊首层平面",
            "03 C    /    围院连廊",
            "围院方案增加了一条可选择的公共路径，同时增加交通面积。庭院不计作室内面积。",
        )
        plate(
            "Base-cross",
            "两科门诊首层平面",
            "03 D    /    交错候诊",
            "两科采用不同的候诊位置，主要医技沿独立街段布置。",
        )
        plate(
            "Mixed-linked",
            "三科门诊首层平面",
            "04    /    切角场地",
            "共享影像、采血与检验，配套值班室和独立药品收发。后场接入随外门可用位置调整。",
        )
        plate(
            "Medium-court",
            "五科门诊围院方案",
            "05    /    同题变体",
            "与第一张图同一委托。庭院带来局部环路，但患者全程更长。",
        )
        plate(
            "Campus-linked",
            "十科门诊首层平面",
            "06    /    多中心",
            "80 间诊室，分区设置导诊和收费。后场方向随相邻科室的进深调整，部分污物路线仍经过厅区。",
        )
        plate(
            "Regional-linked",
            "十三科门诊首层平面",
            "07    /    规模测试",
            "104 间诊室。区域服务缓解单厅集中，超长直通段与洁污共用路段仍存在。可放大查看单科尺寸。",
        )
        clinic(doc)
        failure(doc)
        performance(doc, summary)
        doc.set_metadata(
            {"title": "MediPlan  ·  Layout15  医疗功能、面积与平面尺寸", "author": "MediPlan V2"}
        )
        doc.subset_fonts()
        doc.save(str(TARGET / "Layout15.pdf"), garbage=4, deflate=True)
    write(BASE / "labels.json", records)


if __name__ == "__main__":
    main()
