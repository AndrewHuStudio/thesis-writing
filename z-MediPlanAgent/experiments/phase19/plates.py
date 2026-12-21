"""Plan plates, comparative details and route drawings, all read from measured geometry."""

from statistics import mean
from .drawing import (
    text,
    para,
    line,
    rect,
    legend,
    north,
    dot,
    Drawing,
    extent,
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
    CN,
    ROLES,
)

ZONES = [
    ("公共与便民", TINT["公共服务"]),
    ("全科", TINT["全科"]),
    ("儿科", TINT["儿科"]),
    ("药房", TINT["药房"]),
    ("检验", TINT["检验中心"]),
    ("设备", TINT["保障"]),
    ("工作通道", "#F1F5F4"),
]


def title(v):
    return v["letter"] + "   /   " + v["title"]


def front(v):
    g = v["intent"]["first"]
    return [k for k, n in v["plan"]["groups"].items() if n == g]


def wing(v, key):
    group = v["plan"]["groups"][key]
    return [k for k, n in v["plan"]["groups"].items() if n == group]


def scale_for(v, keys, w, h):
    x, y, b, t = extent([v["plan"]["boxes"][k] for k in keys])
    return 5 * int(1 + max((b - x) / w, (t - y) / h) * 1000 * 72 / 25.4 / 5)


def to_view(v):
    return dict(
        v,
        plan=dict(
            v["plan"],
            names={
                k: (v["problem"]["rooms"][k]["name"] if k in v["problem"]["rooms"] else n.split("_")[-1])
                for k, n in v["plan"]["names"].items()
            },
        ),
    )


def floor(c, v, *, sheet="03   /   首层图纸", patient_label="患者均程", primary="主入口"):
    v = to_view(v)
    p = v["plan"]
    q = v["check"]
    page(
        c,
        sheet,
        title(v),
        f"首层平面图    /    1 ∶ 300     ·     {v['record']['label']}     /     图中标注为净面积",
    )
    plan = Drawing(c, v, (82, 74, 566, 645), 300)
    plan.render(labels=True, grid=True)
    plan.entries()
    north(c, 64, 695)
    plan.scale(1000, 259)
    line(c, 683, 55, 683, 715)
    text(c, 708, 703, "空间索引", 14, INK, True)
    text(c, 1153, 703, "编号     /     名称     /     实测净面积 m²", 9, MUTE, False, "r")
    rooms = v["problem"]["rooms"]
    for i, (k, r) in enumerate(rooms.items()):
        x = 708 + (i // 26) * 233
        y = 675 - (i % 26) * 15.25
        rect(c, x, y - 1, 4, 8.5, TINT.get(r["service"], PALE))
        text(c, x + 9, y, k, 8.5, MUTE)
        text(c, x + 50, y, r["name"], 9.1, INK)
        text(c, x + 204, y, f"{q['clear'][k]:.2f}", 8.7, INK, False, "r")
        line(c, x, y - 4, x + 204, y - 4, PALE, 0.33)
    text(c, 708, 259, "建筑与交通", 13, INK, True)
    for j, (tag, value) in enumerate(
        [
            ("外包面积", f"{q['footprint']:,.1f}"),
            ("房间净面积", f"{q['net']:,.1f}"),
            ("公共及交通", f"{q['traffic_ratio']:.1%}"),
            (patient_label, f"{q['indoor']['patient']['mean']:.1f} m"),
        ]
    ):
        x = 708 + 112 * j
        text(c, x, 228, value, 15, TEAL, True)
        text(c, x, 211, tag, 8.8, MUTE)
    legend(c, 708, 184, ZONES[:4], 105)
    legend(c, 708, 164, ZONES[4:], 105)
    pos = 708
    for kind, tag, color in (
        ("main", primary, TEAL),
        ("staff", "医护 / 供给", ROLES["staff"]),
        ("waste", "污物外运", ROLES["waste"]),
    ):
        ent = [k["anchor"] for j, k in p["entries"].items() if j.startswith(kind)]
        dot(c, pos + 3, 137, 3.3, color)
        text(c, pos + 11, 134, tag + "  " + "、".join(sorted(set(ent))), 9.2, INK)
        pos += 145
    para(
        c,
        708,
        108,
        "黑方块为柱，弧线为概念开启方向，棕色双线为服务窗，绿色门扇为房间直通。室内轴线两侧各扣 0.10 m，并扣除柱占地。净面积未扣家具。",
        433,
        9.5,
        15,
    )
    text(c, 708, 60, "门扇净空、候诊座位排布及结构承载待专项复核。", 9.2, CLAY)
    c.showPage()


def overview(c, cases):
    page(
        c,
        "02   /   方案总览",
        "同一场地中的三个首层",
        "平面同尺度并置    /    正北向上    /    颜色按任务书功能划分",
    )
    legend(c, 36, 696, ZONES, 114)
    north(c, W - 58, 684)
    for i, v in enumerate(cases):
        x = 35 + 379 * i
        text(c, x, 654, title(v), 15, INK, True)
        a = Drawing(c, v, (x + 5, 191, 350, 437), 520, site=True)
        rect(c, *a.pt(0, 0), 60 * a.s, 80 * a.s, MIST)
        rect(c, *a.pt(5, 5), 50 * a.s, 70 * a.s, None, GRAY, 0.45)
        a.render()
        a.entries(False)
        a.scale(x + 14, 160)
        text(
            c,
            x + 349,
            160,
            " / ".join(str(len(st)) + " 组" for st in v["plan"]["frame"]["stacks"]),
            9.5,
            MUTE,
            False,
            "r",
        )
        line(c, x, 145, x + 349, 145, INK)
        para(c, x, 122, v["intro"], 344, 11, 18, INK)
    c.showPage()


def detail(c, v, keys, area, scale, show=True):
    m = Drawing(c, to_view(v), area, scale, keys)
    m.render(labels=show, detail=True)
    return m


def triptych(c, cases, kind):
    arrival = kind == "arrival"
    page(
        c,
        "04   /   组团构造",
        "入口组团如何分担服务" if arrival else "典型诊疗组团如何组织",
        "按 first 决策裁切    /    入口组团全边界"
        if arrival
        else "按全科诊室 R002 所属组团裁切    /    不含异组的配套用房",
    )
    items = [front(v) if arrival else wing(v, "R002") for v in cases]
    for i, (v, keys) in enumerate(zip(cases, items)):
        x = 35 + i * 379
        text(c, x, 693, title(v), 14, INK, True)
        q = v["plan"]
        scale = scale_for(v, keys, 329, 272)
        d = detail(c, v, keys, (x + 8, 357, 330, 309), scale)
        d.scale(x + 4, 335, steps=2, length=2)
        n = sum(k in v["problem"]["rooms"] for k in keys)
        text(c, x + 348, 335, f"{n}  个任务书空间", 9.4, MUTE, False, "r")
        line(c, x, 319, x + 348, 319, INK, 0.75)
        grp = q["groups"][keys[0]]
        group = next(g for g in v["intent"]["groups"] if g["name"] == grp)
        text(c, x, 295, "从公共街向内的服务段", 10, TEAL, True)
        y = 269
        for j, h in enumerate(group["hubs"]):
            if j:
                line(c, x + 6, y + 8, x + 6, y + 31, TEAL, 0.9)
            dot(c, x + 6, y + 3, 6.6, TEAL)
            text(c, x + 6, y + 0.5, j + 1, 7.1, WHITE, True, "c")
            text(c, x + 22, y, q["names"][h["name"]], 10, INK, True, width=145)
            ids = "  ".join(h["rooms"])
            text(c, x + 22, y - 15, ids, 8.8, MUTE, width=318)
            y -= 40
        para(c, x, 120, v["arrival" if arrival else "consult"], 345, 10.4, 16, INK)
    c.showPage()


def colored(c, cases):
    page(
        c,
        "04   /   组团构造",
        "组团边界与功能归属",
        "按 Topology 的实际分组着色    /    各案颜色只在本栏内对应",
    )
    for i, v in enumerate(cases):
        x = 35 + i * 379
        text(c, x, 695, title(v), 14, INK, True)
        d = Drawing(c, v, (x + 4, 255, 338, 414), 480)
        d.render(mode="group")
        for j, g in enumerate(v["intent"]["groups"]):
            keys = wing(v, g["hubs"][0]["rooms"][0])
            a, b, u, t = extent([v["plan"]["boxes"][k] for k in keys])
            cx, cy = d.pt((a + u) / 2, (b + t) / 2)
            dot(c, cx, cy, 8.5, INK)
            text(c, cx, cy - 3, j + 1, 8.5, WHITE, True, "c")
            y = 227 - 19 * j
            text(c, x + 3, y, f"{j + 1:02}", 9, TEAL, True)
            text(c, x + 28, y, g["name"], 9.5, INK, width=144)
            hubs = len(g["hubs"])
            nr = len(set(keys) & v["problem"]["rooms"].keys())
            text(c, x + 343, y, f"{nr} 间   /   {hubs} 段", 9.2, MUTE, False, "r")
            line(c, x, y - 6, x + 344, y - 6, PALE, 0.36)
    text(
        c,
        35,
        53,
        "段数指组团内沿公共街向内排列的服务段。彩色包含所属房间及服务段，浅灰为组间工作通道。",
        9,
        MUTE,
    )
    c.showPage()


def flow_page(c, cases, roles):
    heading = {"patient": "患者全流程", "staff": "医护抵达与后场绕行", "waste": "洁物供给与污物外运"}[
        roles[0]
    ]
    cap = {
        "patient": "6 条预约就诊路径    /    实色强调最长一条，另 6 条现场挂号单独统计",
        "staff": "40 条医护任务    /    深色为最长一条，叠线越深代表越多任务经过",
        "waste": "绿色为 8 条洁物后勤路径    /    紫红色为 2 条污物路径",
    }[roles[0]]
    page(c, "05   /   行程复核", heading, cap)
    for i, v in enumerate(cases):
        x = 35 + i * 379
        text(c, x, 696, title(v), 14, INK, True)
        d = Drawing(c, v, (x + 4, 224, 340, 440), 445)
        d.render("routes")
        d.entries(False)
        check = v["check"]
        for j, role in enumerate(roles[::-1]):
            trips = [t for t in check["routes"] if t["role"] == role]
            for t in trips:
                d.route(
                    t,
                    width=1.15 if role != "waste" else 1.8,
                    alpha=0.19 if role == "staff" else (0.39 if role != "waste" else 0.95),
                    marks=False,
                )
            t = max(trips, key=lambda t: t["indoor"])
            d.route(t, width=1.6 if role != "waste" else 2.1)
            color = ROLES[role]
            y = 190 - j * 25
            text(c, x, y, CN[role], 10, color, True)
            text(c, x + 80, y, f"均值 {mean(z['indoor'] for z in trips):.1f} m", 10, INK)
            text(c, x + 200, y, f"最长 {t['indoor']:.1f} m", 10, INK)
        if len(roles) == 1:
            if role == "staff":
                text(c, x, 165, "最远终点   /   " + v["plan"]["names"][t["stops"][-1]], 10, MUTE)
            else:
                text(
                    c,
                    x,
                    165,
                    "现场挂号均程   /   " + str(check["indoor"]["main_counter"]["mean"]) + " m",
                    10,
                    MUTE,
                )
        line(c, x, 148, x + 342, 148)
        if roles[0] == "waste":
            issues = check["issues"]
            para(
                c,
                x,
                125,
                f"污物经过公共区 {len(issues['waste_public'])} 条，与洁物任务共用空间 {len(issues['waste_clean'])} 条。在线室外段均长 {mean(z['outdoor'] for z in trips):.1f} m。室外绕柱复算见第 16 页。",
                345,
                10.6,
                17,
            )
        elif role == "staff":
            para(
                c,
                x,
                125,
                f"医护经过候诊 {len(check['issues']['staff_wait'])} 条。最长任务为 {t['id']}，由 {t['entry']} 接入，沿实际开放的工作通道到达。图中仅示室内段。",
                345,
                10.6,
                17,
            )
        else:

            def department(k):
                return mean(z["indoor"] for z in trips if k in z["stops"])

            para(
                c,
                x,
                125,
                f"全科均程 {department('R001'):.1f} m，儿科均程 {department('R015'):.1f} m。最长路径经过{v['plan']['names'][t['stops'][3]]}，挂号、检查、结算与取药均保留。",
                345,
                10.6,
                17,
            )
    text(
        c,
        35,
        54,
        "按实际门洞连通和指定停靠点重算。线路为任务路径，未模拟人流密度、门扇避让与等待时间。",
        9,
        MUTE,
    )
    c.showPage()
