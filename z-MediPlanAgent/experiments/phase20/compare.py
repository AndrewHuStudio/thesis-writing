"""Fixed case comparisons and unedited audit summaries for print."""

from experiments.phase19.drawing import (
    text,
    rect,
    page,
    para,
    Drawing,
    line,
    W,
    INK,
    TEAL,
    MUTE,
    GRAY,
    PALE,
    CLAY,
    MIST,
    WHITE,
    ROLES,
)
from experiments.circulation.itinerary import journeys


def pharmacy(c, vs):
    page(
        c,
        "05   /   使用情境",
        "从调剂到取药，按工作门实走",
        "同一额外任务   R031 → R030    /    冻结后复算，不计入 69 条行程",
    )
    for i, v in enumerate(vs):
        x = 36 + i * 379
        text(c, x, 693, v["letter"] + "   /   " + v["title"], 14, INK, True)
        d = Drawing(c, v, (x, 252, 340, 423), 487)
        d.render("focus", keys=["R030", "R031"])
        trip, err = journeys(
            v["problem"] | dict(trips=[dict(id="extra", role="staff", stops=["R031", "R030"])]),
            v["intent"],
            v["plan"],
        )
        assert not err
        d.route(trip[0], ROLES["staff"], 2.3)
        for k, label in (("R030", "取"), ("R031", "调")):
            a, b, u, t = d.b[k]
            xx, yy = d.pt((a + u) / 2, (b + t) / 2)
            rect(c, xx - 7, yy - 7, 14, 14, INK)
            text(c, xx, yy - 3, label, 8, WHITE, True, "c")
        text(c, x, 213, "后场步行", 11, MUTE)
        text(c, x + 340, 213, f"{v['m']['handover']:.2f} m", 17, TEAL, True, "r")
        line(c, x, 193, x + 340, 193)
        for j, k in enumerate(("R030", "R031")):
            f = v["plan"]
            text(
                c,
                x,
                163 - 26 * j,
                f["names"][k] + "    /    " + f["groups"][k] + "   ·   " + f["access"][k],
                10,
                INK,
                width=340,
            )
    para(
        c,
        35,
        82,
        "前轮三个原案的同口径工作步行分别为 39.75 m、101.33 m、47.41 m。直线距离不能代表交接过程。这里尚未计入工作台、传递设施及门禁操作。",
        1095,
        11,
        18,
        MUTE,
    )
    c.showPage()


def chart(c, vs, money=False):
    page(
        c,
        "06   /   六案对照",
        "设计成本和审查成本分开记录" if money else "面积减少以后，谁多走了路",
        "原始任务计量    /    不含早期失败尝试"
        if money
        else "六案统一门点寻路    /    单位按行标示    /    仅比较室内段",
    )
    for i, v in enumerate(vs):
        x = 252 + i * 153
        text(c, x, 693, v["label"], 13, MUTE if i < 3 else TEAL, True)
        text(c, x, 671, "Phase 1.9" if i < 3 else "Phase 2.0", 9, MUTE)
    values = (
        [
            ("初交请求", "n", lambda v: v["cost"]["requests"]),
            ("初交词元", "千", lambda v: v["cost"]["total_tokens"] / 1000),
            ("初交用时", "s", lambda v: v["cost"]["seconds"]),
            ("另审请求", "n", lambda v: v["record"].get("audit", {}).get("requests")),
            (
                "另审词元",
                "千",
                lambda v: v["record"]["audit"]["total_tokens"] / 1000 if "audit" in v["record"] else None,
            ),
            ("另审用时", "s", lambda v: v["record"].get("audit", {}).get("seconds")),
            (
                "合计词元",
                "千",
                lambda v: (
                    (v["cost"]["total_tokens"] + v["record"].get("audit", {}).get("total_tokens", 0)) / 1000
                ),
            ),
            (
                "合计任务秒",
                "s",
                lambda v: v["cost"]["seconds"] + v["record"].get("audit", {}).get("seconds", 0),
            ),
        ]
        if money
        else [
            ("外包面积", "m²", lambda v: v["m"]["area"]),
            ("公共及交通", "%", lambda v: v["m"]["traffic"] * 100),
            ("加计两处候诊", "%", lambda v: v["m"]["inclusive"] * 100),
            ("诊室外墙接触", "间", lambda v: v["m"]["exposed"]),
            ("公共与工作双门", "间", lambda v: v["m"]["two"]),
            *[
                (s, "m", lambda v, r=r: v["m"]["flows"][r][0])
                for r, s in [
                    ("patient", "预约就诊"),
                    ("main_counter", "现场挂号"),
                    ("staff", "医护"),
                    ("upper", "上楼"),
                    ("logistics", "洁物后勤"),
                    ("waste", "污物"),
                ]
            ],
            ("全部任务等权", "m", lambda v: v["m"]["mean69"]),
            ("洁污共线", "对", lambda v: v["m"]["common_pairs"]),
        ]
    )
    for j, (tag, unit, fn) in enumerate(values):
        y = 629 - j * (56 if money else 36)
        text(c, 36, y, tag, 11, INK, True)
        text(c, 204, y, unit, 9.4, MUTE, False, "r")
        nums = [fn(v) for v in vs]
        top = max([n or 0 for n in nums] + [1])
        for i, n in enumerate(nums):
            x = 252 + i * 153
            if n is None:
                text(c, x, y, "已含", 10, MUTE)
                continue
            rect(c, x, y, 69, 7, MIST)
            rect(c, x, y, 69 * n / top, 7, GRAY if i < 3 else TEAL)
            text(c, x + 137, y, str(n) if isinstance(n, int) else f"{n:,.2f}", 10, INK, True, "r")
        line(c, 36, y - 13, W - 35, y - 13, PALE, 0.4)
    if money:
        note = "Phase 1.9 初交包含 Reviewer。本轮的另审使用封存后副本，合计为设计和独立审查之和。外部模型服务负载、并发、工具次数、模型生成长度均影响耗时。"
        desc = "仅对实际交付统计。全部试跑和失败成本见技术记录。三份样本不支持推断去除审查的独立因果效应。"
    else:
        note = "每行条形按本行最大值缩放。外墙接触按至少 1.5 m 粗计，未核实窗、日照或朝向。69 条任务含 40 条医护行程，不代表患者与员工实际人次。"
        desc = "公共及交通为任务书以外的轴线面积占比，排除已列入任务书的候诊。洁污共线按 16 对洁污任务中室内共线超过 0.1 m 的对数统计。"
    para(c, 36, 134, note, 1100, 11.4, 18, INK, True)
    para(c, 36, 82, desc, 1096, 10.6, 17, MUTE)
    c.showPage()


def audits(c, vs):
    page(c, "07   /   独立审查", "保留原案和分歧", "三份原案全部封存后再逐份审查   /   以下为审查意见摘要")
    for i, v in enumerate(vs):
        x = 35 + i * 379
        text(c, x, 696, v["letter"] + "   /   " + v["title"], 14, INK, True)
        d = Drawing(c, v, (x, 390, 336, 282), 710)
        d.render("group")
        text(c, x, 350, "Reviewer    /    待复核", 11, CLAY, True)
        para(c, x, 316, v["audit_text"], 340, 11, 18, INK)
        line(c, x, 204, x + 340, 204)
        text(c, x, 174, "研究判断", 11, TEAL, True)
        para(c, x, 146, v["limit"], 339, 10.8, 17, MUTE)
    text(
        c,
        35,
        53,
        "通道是否需要、在何处需要，应由服务对象和具体工作过程决定。门洞可达性不能替代无障碍、疏散、感染控制及医疗工艺专项设计。",
        10,
        INK,
    )
    c.showPage()
