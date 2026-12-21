"""Reproduce the Phase 2.0 atlas from the five archived input types in the technical note."""

from pathlib import Path
import json
from experiments.phase19.drawing import (
    page,
    rect,
    text,
    line,
    dot,
    para,
    path,
    north,
    Drawing,
    W,
    H,
    INK,
    MUTE,
    TEAL,
    CLAY,
    PALE,
    MIST,
    WHITE,
    GRAY,
    ROLES,
    CN,
)
from experiments.phase19.plates import detail, front, wing, scale_for
from layout_engine.structure import network
from experiments.circulation.routes import centre

DEST = Path(__file__).resolve().parents[3] / "docs/phase2.0"


def inputs():
    body = (DEST / "README.md").read_text("utf8")
    return json.loads(body.split("<!-- replay -->")[1].split(chr(96) * 3 + "json")[1].split(chr(96) * 3)[0])


def header(c, x, v, y=695):
    text(c, x, y, v["letter"] + "   /   " + v["title"], 14, INK, True, width=340)


def cover(c, vs):
    rect(c, 0, 0, W, H, INK)
    text(c, 46, 784, "MediPlan    /    V2", 20, WHITE, True)
    text(c, W - 48, 785, "ARCHITECTURAL  STUDY     /     02.0", 11, PALE, True, "r")
    line(c, 45, 757, W - 45, 757, GRAY)
    text(c, 45, 609, "门诊首层", 52, WHITE, True)
    text(c, 45, 536, "通道与门的选择", 44, WHITE, True)
    text(c, 48, 477, "同一份委托，三份独立原案", 19, "#9EDCCE")
    text(c, 48, 429, "四角色设计    /    冻结后独立审查", 14, PALE)
    for i, (n, s) in enumerate([("52", "功能空间"), ("69", "逐站任务"), ("03", "冻结原案")]):
        x = 48 + i * 145
        text(c, x, 273, n, 29, WHITE, True)
        text(c, x, 243, s, 12, PALE)
    para(c, 48, 155, "建筑整体是否更紧凑？取消强制医护廊后，原本分开的活动又在哪里相遇？", 411, 13, 23, WHITE)
    rect(c, 523, 100, 620, 609, MIST)
    v = vs[1]
    d = Drawing(c, v, (551, 137, 565, 540))
    d.render()
    for t in v["check"]["routes"]:
        if t["role"] == "patient":
            d.route(t, CLAY, 1.3, 0.58, False)
    text(c, 539, 111, v["label"] + "    /    预约患者室内路径", 10, MUTE)
    line(c, 45, 77, W - 45, 77, GRAY)
    text(c, 45, 41, "多智能体协同的医院首层平面生成方法研究", 11, WHITE)
    text(c, W - 45, 41, "PHASE   2.0     /     中型综合门诊 B", 11, WHITE, False, "r")
    c.showPage()


def overview(c, vs):
    page(
        c, "01   /   实验设计", "设计先行，审查后置", "60 × 80 m 场地    /    四周退 5 m    /    三次独立设计"
    )
    for i, k in enumerate(
        ["Analyst   需求", "Topology   关系", "Layout   空间", "Lead   交付", "封存原案", "Reviewer   复测"]
    ):
        x = 35 + i * 189
        rect(c, x, 659, 177, 48, MIST if i < 4 else TEAL if i == 4 else INK)
        text(c, x + 88, 678, k, 11, INK if i < 4 else WHITE, True, "c")
    text(
        c,
        35,
        629,
        "四角色可往返协调。三案全部封存后，审查单独使用各自的数据库副本。图中只有冻结原案。",
        11,
        MUTE,
    )
    for i, v in enumerate(vs):
        x = 35 + i * 379
        header(c, x, v, 580)
        d = Drawing(c, v, (x + 9, 171, 330, 397), 580, site=True)
        rect(c, *d.pt(0, 0), 60 * d.s, 80 * d.s, MIST)
        rect(c, *d.pt(5, 5), 50 * d.s, 70 * d.s, WHITE, GRAY)
        d.render()
        d.entries(False)
        for k in v["problem"]["layout_site"]["entrance_anchors"]:
            dot(c, *d.pt(*k["point"]), 2.4, INK)
        para(c, x, 144, v["intro"], 339, 11, 18, INK)
    text(
        c,
        35,
        53,
        "主路在南，次路在东，北侧可供后勤接入。箭头按实际入口着色，绿为公众、蓝为医护、紫为污物。",
        10,
        MUTE,
    )
    north(c, 1129, 588)
    c.showPage()


def outside(c, vs):
    page(
        c,
        "05   /   场地复核",
        "接驳点在南侧，门却可能开在背面",
        "主入口实际步行中心线   /   单程   /   北向上   /   1 ∶ 550",
    )
    for i, v in enumerate(vs):
        x = 35 + i * 379
        header(c, x, v)
        d = Drawing(c, v, (x + 4, 237, 340, 423), 550, site=True)
        rect(c, *d.pt(0, 0), 60 * d.s, 80 * d.s, MIST)
        rect(c, *d.pt(5, 5), 50 * d.s, 70 * d.s, WHITE, GRAY)
        d.render("focus", keys=["$hall"])
        gate = next(t for t in d.p["doors"] if t["b"] == "@main")
        pts = [d.pt(*a) for a in gate["path"]]
        path(c, pts, CLAY, 2.4)
        dot(c, *pts[0], 4, INK, WHITE)
        dot(c, *pts[-1], 4, TEAL, WHITE)
        text(c, x, 203, "B1 到主门", 11, MUTE)
        text(c, x + 341, 203, f"{v['m']['flows']['upper'][1]:.2f} m", 16, CLAY, True, "r")
        line(c, x, 181, x + 340, 181)
        para(
            c,
            x,
            151,
            [
                "入口侧开，大厅向东偏移。南侧接驳路径较短，但室内挂号、诊区与取药之间仍有大幅折返。",
                "主门落在大厅北侧的狭缝。橙线沿西侧绕至北端再折回。使用者无法从南侧直接进门，这一缺陷足以要求重新设计。",
                "南向门正对 B1，外部接近最短。从门厅到两科候诊仍需依次通过前台、辅助及检验等段。",
            ][i],
            340,
            11,
            18,
            INK,
        )
    text(
        c,
        35,
        52,
        "黑点是场地接驳点，绿点是外门，浅绿为共享大厅。橙线按原案避开外墙和柱体，未验证室外净宽。",
        10,
        MUTE,
    )
    c.showPage()


def graph_page(c, vs):
    page(
        c,
        "02   /   建筑组织",
        "交通如何从房间关系中形成",
        "上排为 Phase 1.9     /     下排为本轮     /     同一比例",
    )
    for i, v in enumerate(vs):
        x = 36 + (i % 3) * 379
        y = 407 if i < 3 else 87
        d = Drawing(c, v, (x, y + 19, 338, 260), 765)
        d.render("routes")
        g = network(v["plan"])
        pts = {k: d.pt(*centre(d.b[k])) for k in g}
        color = GRAY if i < 3 else TEAL
        for a, b in g.edges:
            line(c, *pts[a], *pts[b], color, 1.65)
        for k, pt in pts.items():
            dot(c, *pt, 3.7 if g.degree(k) > 2 else 2.7, CLAY if g.degree(k) > 2 else color, WHITE)
        text(c, x, y + 286, v["label"] + "    /    " + v["title"], 12, INK, True)
        text(
            c,
            x,
            y,
            f"交通空间 {len(g)}    ·    连接 {len(g.edges)}    ·    分支点 {v['m']['branch']}    ·    诊室双门 {v['m']['two_clinic']} / 6",
            10,
            MUTE,
        )
    line(c, 35, 391, W - 35, 391)
    text(
        c,
        35,
        51,
        "点为实际可通行的厅、廊或共享候诊，橙点至少与三处相连。连线表示门洞关系，并非步行路线。两组各自展示，不是一对一改造。",
        10,
        MUTE,
    )
    c.showPage()


def crops(c, vs, which):
    page(
        c,
        "04   /   局部放大",
        "入口如何分配服务" if which == "arrival" else "全科诊室与候诊如何联系",
        "按实际组团裁切   /   标注房间编号和净面积   /   各图比例见图尺",
    )
    for i, v in enumerate(vs):
        x = 35 + 379 * i
        header(c, x, v)
        keys = front(v) if which == "arrival" else wing(v, "R002")
        scale = scale_for(v, keys, 332, 305)
        m = detail(c, v, keys, (x + 3, 349, 337, 315), scale)
        m.scale(x, 324, 2, 2)
        text(c, x + 339, 324, "1 ∶ " + str(scale), 10, MUTE, False, "r")
        line(c, x, 310, x + 341, 310)
        group = v["plan"]["groups"][keys[0]]
        text(c, x, 279, group, 13, TEAL, True)
        gs = next(g for g in v["intent"]["groups"] if g["name"] == group)
        for j, h in enumerate(gs["hubs"]):
            text(
                c,
                x,
                251 - j * 19,
                v["plan"]["names"][h["name"]] + "   /   " + "  ".join(h["rooms"]),
                9.6,
                MUTE,
                width=339,
            )
        para(c, x, 128, v[which], 336, 11, 18, INK)
    c.showPage()


def flows(c, vs, roles, heading):
    page(c, "05   /   使用情境", heading, "按实际开口复算   /   折线为中心线   /   同一任务可多次停靠")
    for i, v in enumerate(vs):
        x = 35 + 379 * i
        header(c, x, v)
        d = Drawing(c, v, (x + 5, 250, 338, 418), 550, site=True)
        rect(c, *d.pt(0, 0), 60 * d.s, 80 * d.s, MIST)
        d.render("routes")
        for j, role in enumerate(roles):
            trips = [t for t in v["check"]["routes"] if t["role"] == role]
            for t in trips:
                d.route(t, width=1.6, alpha=0.35 if len(trips) > 8 else 0.69, marks=False)
            for port in set(t["port"] for t in trips):
                gate = next(g for g in d.p["doors"] if g["b"] == "@" + port)
                path(c, [d.pt(*p) for p in gate["path"]], ROLES[role], 1.5)
                dot(c, *d.pt(*gate["path"][0]), 3, ROLES[role])
            y = 215 - 30 * j
            a, b = v["m"]["flows"][role]
            text(c, x, y, CN[role] + "   × " + str(len(trips)), 10.6, ROLES[role], True)
            text(c, x + 340, y, f"室内 {a:.2f} m    /    室外 {b:.2f} m", 10.6, INK, True, "r")
        m = v["m"]
        if roles[0] == "staff":
            note = f"医护过境候诊 {m['staff_wait']} 条。按实际门点寻路，医护可用共享门厅，不加主观绕行罚分。"
        elif "waste" in roles:
            note = f"两条污物任务中，{len(m['clean'])} 条使用洁物也经过的厅廊。16 对洁污任务中，{m['common_pairs']} 对有超过 0.1 m 的重合线段。"
        else:
            note = f"六间诊室中 {m['exposed']} 间有至少 1.5 m 外墙接触。上楼换乘任务室内距离 {m['flows']['upper'][0]:.2f} m。"
        para(c, x, 133, note, 339, 11, 18, INK)
    text(
        c,
        35,
        55,
        "图示不含家具、推车与通行宽度。路径重叠提示复核位置，缺少运营时刻表，不能据此认定同时相遇。",
        10,
        MUTE,
    )
    c.showPage()
