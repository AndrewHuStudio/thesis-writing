"""Quantitative plates. Every comparison uses audit records or regenerated geometry."""

from math import dist
from .drawing import (
    text,
    para,
    line,
    rect,
    legend,
    north,
    dot,
    path,
    Drawing,
    page,
    W,
    H,
    INK,
    TEAL,
    CLAY,
    MUTE,
    GRAY,
    MIST,
    WHITE,
    TINT,
)
from .plates import front, detail, scale_for, wing, title
from .replay import different, SEGMENTS, factor
from experiments.circulation.analysis import measure
from experiments.phase19.axis import axis_plan


def cover(c, cases):
    rect(c, 0, 0, W, H, INK)
    text(c, 47, H - 59, "MediPlan   /   V2", 20, WHITE, True)
    text(c, W - 48, H - 56, "RESEARCH   ATLAS      /      1.9", 12, "#B3DCD3", True, "r")
    line(c, 47, H - 84, W - 48, H - 84, "#77999B", 0.7)
    text(c, 45, 605, "门诊首层", 53, WHITE, True)
    text(c, 45, 529, "组团与通行", 53, WHITE, True)
    text(c, 49, 473, "中型综合门诊 B  ·  三案对照与局部重设", 17, "#A8DAD2")
    text(c, 49, 345, "52", 33, WHITE, True)
    text(c, 174, 345, "69", 33, WHITE, True)
    text(c, 300, 345, "03", 33, WHITE, True)
    for i, k in enumerate(["任务书空间", "固定行程", "独立设计"]):
        text(c, 49 + i * 125, 319, k, 11, "#B3DCD3")
    para(
        c,
        49,
        197,
        "同一份委托，五个智能体从需求、分组到实测各自决策。把三张首层图放在一起，检验服务关系是否真的改变，以及谁为这种改变多走了路。",
        388,
        13,
        23,
        WHITE,
    )
    rect(c, 517, 97, 624, 622, "#ECF4F0")
    m = Drawing(c, cases[0], (559, 131, 532, 549))
    m.render("color")
    for t in cases[0]["check"]["routes"]:
        if t["role"] == "patient":
            m.route(t, width=1.7, alpha=0.65, marks=False)
    text(c, 540, 114, "01   /   患者行程叠绘", 9, INK, True)
    text(c, 1119, 114, "B07     ·     方案 01", 9, MUTE, False, "r")
    line(c, 47, 76, W - 48, 76, "#77999B", 0.7)
    text(c, 48, 44, "多智能体协同的医院首层平面生成方法研究", 11, WHITE)
    text(c, W - 48, 44, "2026.12      /      建筑概念方案", 10, WHITE, False, "r")
    c.showPage()


def method(c, cases):
    page(
        c,
        "01   /   研究问题",
        "谁决定入口内的房间关系",
        "从同一委托独立生成    /    无预设方案形式    /    逐一核对实际门洞",
    )
    text(c, 37, 665, "24", 46, CLAY, True)
    text(c, 119, 673, "条历史候选记录", 13, INK, True)
    text(c, 346, 665, "1", 46, CLAY, True)
    text(c, 394, 673, "种入口前排", 13, INK, True)
    text(c, 690, 665, "3", 46, TEAL, True)
    text(c, 741, 673, "份独立交付", 13, INK, True)
    text(c, 939, 665, "15", 46, TEAL, True)
    text(c, 1015, 673, "组局部图对照", 13, INK, True)
    line(c, 36, 635, W - 36, 635)
    para(
        c,
        37,
        603,
        "旧链路中，Layout18 继续调用早期组织和生成逻辑，服务空间的内部关系随之继承。新链路要求先声明房间归属、服务段、接口与直通关系，再求解尺寸。",
        1095,
        12.5,
        21,
        INK,
    )
    for i, (name, body) in enumerate(
        [
            ("需求", "房间和行程"),
            ("组织", "分组与开门意图"),
            ("几何", "墙柱、门洞与入口"),
            ("复核", "实测与修改范围"),
        ]
    ):
        x = 36 + 284 * i
        rect(c, x, 463, 231, 82, MIST)
        text(c, x + 14, 515, "0" + str(i + 1) + "    " + name, 12, TEAL, True)
        text(c, x + 14, 483, body, 12, INK)
        if i < 3:
            line(c, x + 234, 504, x + 278, 504, TEAL, 1)
            path(c, [(x + 271, 508), (x + 278, 504), (x + 271, 500)], TEAL, 1)
    path(c, [(1000, 457), (1000, 430), (435, 430), (435, 458)], CLAY, 1)
    path(c, [(431, 451), (435, 458), (439, 451)], CLAY, 1)
    text(c, 720, 407, "把冲突交回设计，冻结未受影响的对象", 10.2, CLAY, True, "c")
    keys = [front(v) for v in cases]
    for i, v in enumerate(cases):
        x = 36 + i * 379
        text(c, x, 361, title(v), 13, INK, True)
        a = Drawing(c, v, (x + 20, 127, 300, 207), keys=keys[i])
        a.render("color")
        text(c, x, 100, "入口组团    /    " + v["intent"]["first"], 10, MUTE)
    text(
        c,
        36,
        58,
        "上图按各自组团边界缩放。三对方案各比较五类空间的门窗关系，口径与历史前排计数不同。",
        9,
        MUTE,
    )
    c.showPage()


def site(c, cases):
    page(
        c,
        "01   /   任务书",
        "一个用地，三处候选接近点",
        "用地 60 × 80 m     /     四周退线 5 m     /     可建矩形 50 × 70 m",
    )
    s = 6.7

    def pt(x, y):
        return 95 + x * s, 117 + y * s

    rect(c, 65, 74, 515, 620, MIST)
    rect(c, *pt(0, -4), 60 * s, 4 * s, "#D3DFDF")
    rect(c, *pt(60, 0), 4 * s, 80 * s, "#D3DFDF")
    text(c, 293, 100, "南侧主要道路", 10, MUTE, True, "c")
    text(c, 514, 390, "东侧次要道路", 10, MUTE, True, "c", rot=90)
    rect(c, *pt(0, 0), 60 * s, 80 * s, WHITE, INK, 1.2)
    rect(c, *pt(5, 5), 50 * s, 70 * s, "#DDEEE8", TEAL, 1)
    north(c, 548, 659)
    text(c, 296, 665, "北侧后勤接入", 10, INK, True, "c")
    text(c, 295, 390, "3,500 m²", 28, TEAL, True, "c")
    text(c, 295, 360, "可建范围", 11, MUTE, False, "c")
    for i, (a, b, dx, dy) in enumerate([(30, 5, 0, 19), (55, 35, -48, 0), (30, 75, 0, -25)]):
        x, y = pt(a, b)
        dot(c, x, y, 6, [CLAY, TEAL, INK][i], WHITE, 1.3)
        text(c, x + dx, y + dy - 3, f"B{i + 1}  ({a}, {b})", 10, INK, True, "c")
    line(c, 95, 83, 497, 83, GRAY)
    text(c, 296, 64, "60.00 m", 9, MUTE, False, "c")
    text(c, 55, 388, "80.00 m", 9, MUTE, False, "c", rot=90)
    x = 627
    text(c, x, 683, "先锁定任务，再交给团队设计", 16, INK, True)
    para(
        c,
        x,
        648,
        "沿用 Phase 1.8 受控 B 的房间用途、面积目标、短边限制与行程。接近点只表示候选位置，实际外门和室外接驳由新引擎求解。道路只给出方位。",
        495,
        11.5,
        19,
    )
    rooms = cases[0]["problem"]["rooms"]
    for i, name in enumerate(["全科", "儿科", "药房", "检验中心", "公共服务", "便民服务", "保障"]):
        count = sum(r["service"] == name for r in rooms.values())
        y = 560 - 26 * i
        text(c, x, y, name, 10.4, INK)
        rect(c, x + 82, y - 1, count * 21, 10, TINT[name])
        text(c, x + 430, y, f"{count} 个", 10.2, INK, True, "r")
    line(c, x, 376, W - 45, 376)
    for i, (n, body) in enumerate(
        [
            ("需求", "Analyst 保留全科 4 间、儿科 2 间诊室，自主判断候诊容量及共享条件。"),
            ("分组", "Topology 决定入口分工、各服务段成员、跨组接近偏好及直通门。"),
            ("试排", "Layout 比较街宽、柱距、进深和面宽权重，用实际开门与通行检验候选。"),
            ("复核", "Reviewer 独立复算并定位问题，Lead 核对版本、取舍与修改范围。"),
        ]
    ):
        y = 343 - 56 * i
        text(c, x, y, n, 11.3, TEAL, True)
        para(c, x + 65, y, body, 421, 10.8, 17)
    para(
        c,
        x,
        100,
        "实验边界　采用正交、无障碍物的矩形建设范围。候诊座数按面积估计，座椅、设备与排队空间尚未布置。",
        495,
        10.4,
        17,
        CLAY,
    )
    c.showPage()


def graph(c, cases):
    page(
        c,
        "04   /   组团构造",
        "入口的连接方式发生了什么变化",
        "用实际门、服务窗和开口建图    /    固定 11 个入口相关房间，观察其前台接口",
    )
    for i, v in enumerate(cases):
        x = 35 + i * 379
        text(c, x, 693, title(v), 14, INK, True)
        p = v["plan"]
        r = v["problem"]["rooms"]
        keys = SEGMENTS["入口"].split()
        hubs = list(dict.fromkeys(p["access"][k] for k in keys))
        for j, name in enumerate(hubs):
            y = 630 - (j + 0.5) * 365 / len(hubs)
            text(c, x + 3, y - 3, p["names"][name], 10, TEAL, True, width=113)
            dot(c, x + 126, y, 4.5, TEAL)
            for n, k in enumerate(keys):
                if p["access"][k] != name:
                    continue
                ty = 616 - n * 33.5
                cat = next(d["kind"] for d in p["doors"] if d["a"] == k and d["b"] == name)
                color = CLAY if cat == "window" else TEAL
                line(c, x + 126, y, x + 229, ty, color, 0.9)
                dot(c, x + 229, ty, 3.3, color)
                text(c, x + 239, ty - 3, k, 8.8, MUTE)
                text(c, x + 276, ty - 3, r[k]["name"], 9.6, INK)
        line(c, x, 245, x + 345, 245)
        text(c, x, 221, f"{len(hubs)} 个服务段", 13, INK, True)
    legend(c, 36, 187, [("公众门", TEAL), ("服务窗", CLAY)], 96)
    text(c, 36, 147, "门窗关系的逐对检验", 13, INK, True)
    for i, (a, b) in enumerate([(0, 1), (0, 2), (1, 2)]):
        k = different(cases[a]["plan"], cases[b]["plan"], cases[a]["problem"]["rooms"])
        text(c, 36 + i * 379, 112, f"{a + 1:02} × {b + 1:02}", 11, TEAL, True)
        text(c, 107 + i * 379, 112, "、".join(k) + "均不同", 10, INK, width=275)
    para(
        c,
        36,
        77,
        "上图只展示入口相关房间的前台接口。检验另取五类空间及各自一步可达的节点，保留功能和门窗类型，隐去服务段名称，允许同类诊室互换。三对方案的五类局部图均不同。",
        1098,
        10.2,
        16,
        MUTE,
    )
    c.showPage()


def pharmacy(c, cases):
    from .replay import handover

    page(
        c,
        "04   /   组团构造",
        "取药与调剂之间仍有断点",
        "橙色为取药，绿色为调剂    /    虚线为中心直距，蓝线为医护步行",
    )
    for i, v in enumerate(cases):
        x = 35 + 379 * i
        f = v["plan"]
        text(c, x, 698, title(v), 14, INK, True)
        m = Drawing(c, v, (x + 9, 298, 330, 380), 510)
        m.render("routes")
        points = []
        for j, (k, tag, color) in enumerate([("R030", "取药", CLAY), ("R031", "调剂", TEAL)]):
            a, b, u, t = f["boxes"][k]
            rect(c, *m.pt(a, b), (u - a) * m.s, (t - b) * m.s, color)
            points.append(((a + u) / 2, (b + t) / 2))
        line(c, *m.pt(*points[0]), *m.pt(*points[1]), INK, 1, [3, 2])
        extra = handover(v)
        m.route(extra, width=1.75)
        for pt, n in zip(points, ["取", "调"]):
            dot(c, *m.pt(*pt), 7.5, INK)
            px, py = m.pt(*pt)
            text(c, px, py - 3, n, 8.5, WHITE, True, "c")
        text(c, x, 265, "房间中心直距", 10, MUTE)
        text(c, x + 149, 265, f"{dist(*points):.1f} m", 13, INK, True, "r")
        text(c, x + 182, 265, "后场步行", 10, MUTE)
        text(c, x + 344, 265, f"{extra['indoor']:.2f} m", 15, "#1669A0", True, "r")
        line(c, x, 249, x + 345, 249)
        for j, k in enumerate(["R030", "R031"]):
            text(c, x, 224 - 23 * j, f["names"][k], 10, INK, True)
            text(c, x + 78, 224 - 23 * j, f["groups"][k] + "   /   " + f["access"][k], 9.4, MUTE, width=262)
        para(c, x, 159, v["drug"], 344, 10.8, 17, INK)
    para(
        c,
        35,
        80,
        "三案均未实现 R030 与 R031 之间的直接交接。蓝线在原案上按医护权限另行测算，未计入原 69 条行程。02 的后场步行超过百米，需调整两房归属。",
        1100,
        10.2,
        17,
        CLAY,
    )
    c.showPage()


def experiment(c, v):
    new = factor(v)
    page(
        c,
        "07   /   单因素实验",
        "儿科从东侧到达，为什么多走了路",
        "仅将儿科接近点从 B1 改至 B2    /    重解几何    /    其余意图、参数和全部行程固定",
    )
    for i, z in enumerate([v, new]):
        x = 36 + i * 385
        text(c, x, 688, ["原案    /    南侧到达", "单因素    /    儿科东侧到达"][i], 14, INK, True)
        d = Drawing(c, z, (x + 5, 199, 358, 466), 505, site=True)
        rect(c, *d.pt(0, 0), 60 * d.s, 80 * d.s, MIST)
        d.render("routes")
        t = next(r for r in z["check"]["routes"] if r["role"] == "patient" and "R016" in r["stops"])
        d.route(t, width=1.75)
        gate = next(g for g in z["plan"]["doors"] if g["b"] == "@" + t["port"])
        path(c, [d.pt(*a) for a in gate["path"]], TEAL, 2)
        dot(c, *d.pt(*gate["path"][0]), 4.5, TEAL)
        text(c, x, 166, "同一条儿科专科行程", 10, MUTE)
        text(c, x + 342, 166, f"{t['indoor']:.1f} m", 16, CLAY, True, "r")
        text(c, x, 139, f"室外往返 {t['outdoor']:.1f} m    /    接近点 {t['entry']}", 10, MUTE)
    text(c, 821, 644, "预约就诊均程", 15, INK, True)
    for i, z in enumerate([v, new]):
        length = z["check"]["indoor"]["patient"]["mean"]
        text(c, 821, 593 - 50 * i, f"{length:.2f} m", 12, TEAL, True)
        rect(c, 914, 592 - 50 * i, length * 1.7, 10, TEAL if not i else CLAY)
    para(
        c,
        821,
        484,
        "入口位置改变后，儿科患者仍要到公共区挂号、结算和取药，再回到东侧。就近进入诊区只缩短了部分路段。",
        302,
        12,
        21,
        INK,
    )
    para(
        c,
        821,
        354,
        "分流改变了室内和室外两段距离。两张图沿用同一条病例任务，橙色为室内，绿色为接近点至实际门洞。两案均完成全部 69 条行程。",
        302,
        10.7,
        18,
        MUTE,
    )
    para(
        c,
        821,
        236,
        "这个结果只适用于该委托和原有停靠顺序。若同时改变收费或取药位置，就需要另设实验。",
        301,
        10.7,
        18,
        MUTE,
    )
    legend(c, 37, 78, [("患者室内", CLAY), ("室外接驳", TEAL)], 108)
    c.showPage()


def drug_factor(c, v):
    before = v["plan"]
    p = v["problem"]
    o = v["intent"] | dict(direct=v["intent"]["direct"] + [["R030", "R031"]])
    after = axis_plan(p, o, **v["record"]["control"])
    q = measure(p, o, after)
    assert not q["errors"] and not q["issues"]["dispensing_link"]
    page(
        c,
        "07   /   单因素实验",
        "把调剂与取药的交接写成直通关系",
        "仅为 01 增加 R030 与 R031 共墙开门    /    不改面积与行程    /    全局重解",
    )
    new = dict(v, plan=after, intent=o, check=q)
    keys = wing(v, "R030")
    scale = max(scale_for(z, keys, 488, 357) for z in [v, new])
    for i, z in enumerate([v, new]):
        x = 38 + 570 * i
        text(c, x, 683, ["原案   /   同组，无直通门", "增设关系   /   调剂与窗口直接交接"][i], 14, INK, True)
        m = detail(c, z, keys, (x + 6, 293, 494, 362), scale)
        m.scale(x + 5, 254, 2, 2)
        if i:
            d = next(d for d in after["doors"] if {d["a"], d["b"]} == {"R030", "R031"})
            c.setStrokeColorRGB(0.72, 0.26, 0.1)
            c.setLineWidth(1.4)
            c.circle(*m.pt(*d["point"]), 15)
        ck = z["check"]
        text(
            c,
            x,
            213,
            f"预约患者 {ck['indoor']['patient']['mean']:.2f} m   /   医护 {ck['indoor']['staff']['mean']:.2f} m   /   外包 {ck['footprint']:.1f} m²",
            11,
            INK,
        )
    line(c, 36, 185, W - 36, 185)
    para(
        c,
        36,
        147,
        "新增加的直通约束迫使两房共墙，并在可开门的共享边上生成一扇受控门。两侧原先独立的服务口仍保留。该试验验证了几何响应，未验证药品传递、门禁、工作台和周转路线。",
        1088,
        12,
        20,
        INK,
    )
    text(
        c,
        36,
        69,
        "本页是离线单因素重解。下一轮应将药品交接列入独立行程，并让 Reviewer 检查后场连续性。",
        10.2,
        CLAY,
    )
    c.showPage()
