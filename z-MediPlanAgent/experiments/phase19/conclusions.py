"""Read-back of version changes and the Phase 1.8 reference drawing."""

from zipfile import ZipFile
import json
from layout_engine.validation import protected
from .drawing import (
    text,
    para,
    line,
    rect,
    path,
    Drawing,
    page,
    W,
    INK,
    TEAL,
    CLAY,
    MUTE,
    GRAY,
    PALE,
    MIST,
    WHITE,
    TINT,
    REPORT,
)
from .plates import detail, front, scale_for


def approaches(c, cases):
    from statistics import mean
    from .drawing import dot, ROLES
    from .replay import refined

    page(
        c,
        "05   /   行程复核",
        "室内洁污分开，室外仍可能绕行",
        "接驳中心线   /   北向上   /   1 : 500   /   原始在线值与避柱复算分列",
    )
    for i, v in enumerate(cases):
        x = 35 + 379 * i
        fresh = refined(v)
        d = Drawing(c, fresh, (x, 242, 342, 454), 500, site=True)
        rect(c, *d.pt(0, 0), 60 * d.s, 80 * d.s, MIST, PALE)
        rect(c, *d.pt(5, 5), 50 * d.s, 70 * d.s, WHITE, PALE)
        d.render("routes")
        colors = {"@main": ROLES["patient"], "@staff": ROLES["staff"], "@waste": ROLES["waste"]}
        for e in d.p["doors"]:
            if e["kind"] != "entry":
                continue
            color = colors[e["b"].split(":")[0]]
            pts = [d.pt(*p) for p in e["path"]]
            path(c, pts, WHITE, 3.6)
            path(c, pts, color, 1.9)
            dot(c, *pts[-1], 3, color, WHITE)
        for conflict in fresh["check"]["issues"]["exterior_waste"]:
            if conflict["type"] == "crossing":
                c.setStrokeColorRGB(0.07, 0.19, 0.22)
                c.setLineWidth(1.1)
                c.circle(*d.pt(*conflict["point"]), 6)
        for label, a, b, dx, dy in [("B1", 30, 5, 0, -18), ("B2", 55, 35, 15, -3), ("B3", 30, 75, 0, 12)]:
            px, py = d.pt(a, b)
            dot(c, px, py, 3.2, INK, WHITE)
            text(c, px + dx, py + dy, label, 8, INK, True, "c")
        text(c, x, 707, v["letter"] + "    " + v["title"], 13, INK, True)
        for j, (label, role) in enumerate(
            [("主入口", "patient"), ("医护与供给", "staff"), ("污物外运", "waste")]
        ):
            u = x + j * 118

            def value(z):
                return mean(t["outdoor"] for t in z["check"]["routes"] if t["role"] == role)

            text(c, u, 218, label, 9.4, ROLES[role], True)
            text(c, u, 199, f"{value(v):.2f} → {value(fresh):.2f}", 11, INK, True)
        para(
            c,
            x,
            164,
            [
                "医护与供给从东侧、污物从北侧接入。原污物路线有一条擦过转角柱，修正后较长的一条为 28.26 m。",
                "医护与污物共用北侧接驳点，虽在不同门洞进出，仍需另行核查场地交叉及装卸等候。",
                "污物最长外运 86.27 m，穿过南侧主入口（圈）。改接北侧会增加一条室内洁污共用，改接南侧则与患者共用接驳点。",
            ][i],
            342,
            10.8,
            17,
        )
    line(c, 35, 95, W - 35, 95, INK)
    para(
        c,
        35,
        72,
        "数值为各类行程室外段均长，单位 m。原始路径可沿墙轴线行走。上图按同一方案复算，避开墙柱后垂直接门，未改变室内行程或门位。未模拟车辆、推车宽度及回转。",
        1115,
        10.4,
        16,
        INK,
    )
    c.showPage()


def revision(c, v, edits):
    versions = [v, *edits]
    assert len(versions) == 3
    g = v["intent"]["first"]
    assert len({protected(item["plan"], g) for item in versions}) == 1
    page(
        c,
        "06   /   局部重设",
        "只重设前厅，保留其余七组",
        "02 号方案    /    18.6 × 13.8 m 既有边界    /    三个版本均重新计算 69 条行程",
    )
    scale = max(scale_for(z, front(z), 329, 272) for z in versions)
    for i, z in enumerate(versions):
        x = 35 + 379 * i
        text(
            c,
            x,
            692,
            ["r1    /    原始组织", "r2    /    卫生间接入取药区", "r3    /    恢复到达厅直达"][i],
            14,
            INK,
            True,
        )
        d = detail(c, z, front(z), (x + 5, 395, 335, 264), scale)
        a, b, u, t = d.b["H045"]
        rect(c, *d.pt(a, b), (u - a) * d.s, (t - b) * d.s, None, CLAY, 1.8)
        d.scale(x + 5, 364, 2, 2)
        text(c, x + 344, 364, z["plan"]["access"]["H045"], 10.6, CLAY, True, "r")
        line(c, x, 343, x + 345, 343, INK)
        j = next(t for t in z["check"]["routes"] if t["id"] == "family/3")
        for k, (tag, val, maxval) in enumerate(
            [
                ("卫生间到达", j["indoor"], 30),
                ("预约就诊", z["check"]["indoor"]["patient"]["mean"], 140),
                ("现场挂号", z["check"]["indoor"]["main_counter"]["mean"], 140),
            ]
        ):
            y = 312 - 27 * k
            text(c, x, y, tag, 10.2, MUTE)
            rect(c, x + 80, y, 166, 8, MIST)
            rect(c, x + 80, y, 166 * val / maxval, 8, CLAY if not k else TEAL)
            text(c, x + 345, y, f"{val:.2f} m", 10.3, INK, True, "r")
        para(
            c,
            x,
            216,
            [
                "无障碍卫生间 H045 与挂号、问询同段。审查要求核查到达方式和排队干扰。首轮提案只改变名称、顺序或重复关系，未获发布。",
                "重排八间房后，H045 改由取药候集厅进入。Reviewer 发现需要穿过取药人群，要求恢复与到达确认厅的直接连接。该轮任务最终阻塞，保留中间版。",
                "第 3 版将 H045 移回到达侧，缩短了这条便民行程。前台分段恢复原分工，预约与现场挂号的后场入口对调。预约就诊均程随之上升。",
            ][i],
            346,
            10.7,
            17.6,
            INK,
        )
    line(c, 35, 116, W - 35, 116)
    para(
        c,
        35,
        87,
        "棕框标示 H045。三版的受保护空间、区外门洞与柱网校验值一致。两厅之间实际开口为 2.55 m。卫生间内的轮椅回转、门扇净空与排队占用仍须实测。",
        1099,
        10.5,
        17,
        MUTE,
    )
    c.showPage()

    page(
        c,
        "06   /   局部重设",
        "从入口到无障碍卫生间",
        "同一条 family/3 任务的室内路径    /    入口、柱网、场地接入和其他组团均锁定",
    )
    for i, z in enumerate(versions):
        x = 35 + 379 * i
        f = z["plan"]
        t = next(t for t in z["check"]["routes"] if t["id"] == "family/3")
        keys = front(z) + ["$vest", "$hall"]
        d = Drawing(c, z, (x + 6, 371, 335, 278), 205, keys)
        d.render("routes", labels=False)
        a, b, u, h = d.b["H045"]
        rect(c, *d.pt(a, b), (u - a) * d.s, (h - b) * d.s, "#F4D5C5", CLAY, 1)
        d.route(t, CLAY, 2.5)
        text(c, x, 683, f"r{i + 1}    /    {t['indoor']:.2f} m", 15, INK, True)
        text(
            c,
            x,
            340,
            "入口门厅   →   "
            + "   →   ".join(f["names"][k] for k in t["cells"] if k not in ("@main", "$vest")),
            9.8,
            CLAY,
            True,
            width=338,
        )
        line(c, x, 314, x + 343, 314)
        for j, k in enumerate(["H045", "R029", "H048", "H049"]):
            a, b, u, h = f["boxes"][k]
            y = 279 - j * 25
            text(c, x, y, f["names"][k], 10, INK)
            text(c, x + 135, y, f"{u - a:.1f} × {h - b:.1f} m", 10, MUTE)
            text(c, x + 340, y, f"{z['check']['clear'][k]:.2f} m²", 10, INK, True, "r")
    para(
        c,
        35,
        135,
        "从 r2 到 r3，到达 H045 的距离减少 10.81 m，预约患者均程增加 15.54 m。两条路线服务对象不同，不能用其中一项代替另一项。r3 保留了独立审查的修订痕迹，仍需研究排队位置和预约服务面。",
        1068,
        12,
        20,
        INK,
    )
    text(c, 35, 58, "上图局部按世界坐标裁切。下表给出墙轴间的开间与进深、扣墙柱后的净面积。", 9, MUTE)
    c.showPage()


def historical():
    with ZipFile(REPORT.parent.parent / "phase1.8" / "evidence.zip") as z:
        return json.loads(z.read("controlled/B/versions/floor_review_report-1.json"))


def old_plan(c, area, v):
    old = historical()
    view = Drawing(c, v, area, 490, site=True)
    for r in old["rooms"]:
        poly = [view.pt(*xy) for xy in r["points"]]
        color = TINT.get(r["group"], WHITE)
        path(c, poly, color, 0.3, True, True)
        path(c, poly, INK, 0.56, True)
    for d in old["openings"]:
        path(c, [view.pt(*xy) for xy in d["points"]], CLAY if d["kind"] == "window" else WHITE, 1.3)
    for t in old["routes"]:
        if t["role"] == "patient":
            view.route(t, width=1.15, alpha=0.46, marks=False)


def compare(c, cases):
    page(
        c,
        "08   /   历史对照",
        "相同委托下的旧图和新图",
        "旧图按 Phase 1.8 归档场景重绘    /    同比例    /    橙线为预约患者行程",
    )
    v = cases[0]
    for j, tag in enumerate(["Phase 1.8   /   受控 B", "Phase 1.9   /   01 全科前置"]):
        x = 35 + 366 * j
        text(c, x, 693, tag, 14, INK, True)
        area = (x, 174, 344, 478)
        m = Drawing(c, v, area, 490, site=True)
        rect(c, *m.pt(0, 0), 60 * m.s, 80 * m.s, MIST)
        if not j:
            old_plan(c, area, v)
        else:
            m.render()
            for t in v["check"]["routes"]:
                if t["role"] == "patient":
                    m.route(t, width=1.15, alpha=0.46, marks=False)
        m.scale(x + 8, 142)
    x = 789
    text(c, x, 655, "入口服务的变化", 15, INK, True)
    para(
        c,
        x,
        618,
        "旧图将入口服务沿门厅与公共廊排布。Phase 1.8 复核的 24 条候选记录只出现一种入口前排。这是旧批次的观察口径。",
        328,
        11.3,
        19,
    )
    para(
        c,
        x,
        493,
        "新图中，全科候诊与挂号同组，取药位于对侧。预约患者均程较旧记录低 9.52 m，医护均程增加 46.97 m。",
        328,
        11.3,
        19,
        INK,
    )
    text(c, x, 363, "可比较的范围", 15, INK, True)
    para(
        c,
        x,
        327,
        "52 个空间、69 条行程逐项对齐。旧版和新版使用各自的门洞、室内停靠点及寻路方式。表内距离是各自实测结果，差值不能全归于平面改变。",
        328,
        11.3,
        19,
    )
    para(
        c,
        35,
        83,
        "新图改用独立的空间生成引擎。旧图只作为对照。三案都采用纵向公共街，入口分组突破仍集中在组团内部。",
        1090,
        11,
        18,
        TEAL,
        True,
    )
    c.showPage()


def results(c, cases):
    page(
        c,
        "08   /   历史对照",
        "缩短了谁的路，增加了多少代价",
        "同一尺度的受控 B 与三份新交付    /    行程为各类任务的室内均值",
    )
    old = historical()
    rows = [
        ("外包面积", "m²", [2158.3024] + [v["check"]["footprint"] for v in cases]),
        ("公共及交通占比", "%", [47.3842] + [v["check"]["traffic_ratio"] * 100 for v in cases]),
    ]
    for k, name in [
        ("main_counter", "现场挂号"),
        ("patient", "预约就诊"),
        ("staff", "医护"),
        ("logistics", "洁物后勤"),
        ("waste", "污物"),
    ]:
        rows.append(
            (name, "m", [old["indoor"][k]["meanM"]] + [v["check"]["indoor"][k]["mean"] for v in cases])
        )
    rows += [
        ("模型请求", "次", [112, 59, 44, 46]),
        ("总词元", "千", [733.093, 418.669, 298.401, 293.580]),
        ("耗时", "秒", [230.87, 242.39, 166.34, 213.90]),
    ]
    for i, tag in enumerate(
        ["1.8   /   B", "01   /   全科前置", "02   /   门厅分段", "03   /   候诊与换乘集中"]
    ):
        text(c, 244 + i * 232, 685, tag, 12, INK, True)
    line(c, 35, 663, W - 35, 663)
    for j, (name, unit, values) in enumerate(rows):
        y = 632 - 41 * j
        text(c, 37, y, name, 11, INK, True)
        text(c, 200, y, unit, 9, MUTE, False, "r")
        for i, n in enumerate(values):
            x = 244 + i * 232
            rect(c, x, y, 111, 9, MIST)
            rect(c, x, y, 111 * n / max(values), 9, GRAY if not i else TEAL)
            text(c, x + 205, y, str(n) if unit == "次" else f"{n:,.2f}", 10, INK, True, "r")
        line(c, 35, y - 12, W - 35, y - 12, PALE, 0.35)
    para(
        c,
        36,
        212,
        "各行条长按行内最大值归一化。总词元与耗时按单个正式设计任务统计，未把失败试跑或局改分摊到新案。并行运行、模型服务负载和提示内容都影响耗时。",
        1090,
        10.6,
        17,
        MUTE,
    )
    para(
        c,
        36,
        139,
        "三案均减少医护穿越候诊的次数，从旧版 5 条降至 0 条，但医护均程与公共交通面积占比都上升。03 的污物任务没有经过洁物使用的室内空间，室外段均长由在线的 46.82 m 修正为 48.50 m。",
        1090,
        12.1,
        21,
        INK,
        True,
    )
    c.showPage()

    page(
        c,
        "09   /   研究结论",
        "组团具备可验证的自主性，整栋组织仍受限",
        "观察范围为同一中型门诊    /    不外推至大型医院及小型诊所",
    )
    for i, v in enumerate(cases):
        x = 35 + 379 * i
        m = Drawing(c, v, (x + 5, 365, 325, 339), 585)
        m.render("group")
        text(
            c,
            x,
            331,
            ["01    去全科更近", "02    医护和后勤均程较短", "03    洁污室内共用减少"][i],
            14,
            INK,
            True,
        )
        para(
            c,
            x,
            296,
            [
                "预约就诊均程 107.55 m。进入公共厅后即可到达全科。最需调整的是医护支持房间和诊室之间的后场联系。",
                "全科另设诊疗组团，前厅分段。第 3 版修正了卫生间的到达方式，挂号与结算仍需一起优化。",
                "独立后场降低了室内洁污共用。应连同室外接驳重新选址，并验证从调剂到取药的完整工作过程。",
            ][i],
            339,
            11,
            18,
        )
    line(c, 35, 182, W - 35, 182, INK)
    text(c, 35, 142, "下一步", 14, TEAL, True)
    para(
        c,
        158,
        142,
        "先补齐药品交接、医护跨组支援、洁污室外接驳三类行程，再比较多种公共交通组织。专项设计前需核查采光、疏散、无障碍、感染控制和结构条件。",
        962,
        12.2,
        21,
        INK,
    )
    text(
        c,
        35,
        59,
        "正式记录   /   docs/phase1.9/README.md          设计版本   /   B07 · B08 · B10          局改   /   B08 r1 → r2 → r3",
        9,
        MUTE,
    )
    c.showPage()
