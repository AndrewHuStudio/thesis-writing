"""Independent briefs. Only programme and site data are inherited, never earlier plans."""

from math import ceil
from layout_engine.site import anchors, domain, approach_face
from layout_engine.validation import fingerprint
from .run import frozen

LABELS = {"large": "大型单层综合门诊（沿用原 M 题）", "medium": "中型多科门诊组团", "small": "社区全科诊所"}
SOURCE = {"large": "M", "medium": "M", "small": "S"}


def programme(label):
    base = frozen(SOURCE[label])
    if label == "large":
        return base

    if label == "medium":
        keep = """A01 A03 A05 A07 A09 A10
        B01 B02 B03 B07 B08 C01 C02 C03 C06 C08 D01 D02 D03 D06 D07 D08
        G01 G06 G08 H01 H02 H04 H06 J01 J02 J03 J04 K02 K04 K05 K06
        U01 U03 W01 W02 W04 W05 W06 Y01 Y02"""
        gross, arrivals, escort, dwell = [1450, 2550], 165, 0.7, 8
        demand = "内外儿三科各两间诊室，共用超声、心电、采血检验、治疗观察与药房，保留儿童处置与观察。"
        sharing = (
            "三个专科分室候诊，取药、检查及采血分别安排等候。初诊分诊与挂号，预约可直接候诊。"
            "儿童陪诊避免与换药患者相互干扰。清洁补给和污物收集有各自来向，不借用患者诊室。"
        )
        routes = [
            ("内科初诊", "A01 A03 B01 B02 H02 B02 J02"),
            ("内科预约", "B01 B03 G08 B03 B07 J02"),
            ("外科初诊", "A01 A03 C01 C02 G06 C02 J02"),
            ("外科换药", "C01 C03 C06 J02"),
            ("儿科初诊", "A01 A03 D01 D02 G06 D02 D06 D07 J02"),
            ("儿童陪诊", "A10 D01 D03 A09"),
            ("治疗观察", "A05 B01 B02 K02 K06 J02"),
            ("staff", "U01 B08 B02 K05 K02"),
            ("staff", "U01 C08 C06 D08 D07"),
            ("logistics", "W01 W02 J04"),
            ("waste", "H02 K02 W05 W06"),
        ]
    else:
        keep = """A01 A02 A03 A04 B01 B02 B03 B05 G01 G03 K01 K02 U01 U02 W01 W02 W03 Y01"""
        gross, arrivals, escort, dwell = [385, 650], 18, 0.5, 12
        demand = (
            "两间全科诊室、慢病随访、采血送检、心电、治疗与换药，处方外配。不设院内药房、影像中心或住院床位。"
        )
        sharing = (
            "综合候诊可供随访和基础检查使用。初诊登记、预约复诊和陪诊有不同需求，老人可使用无障碍卫生间。"
            "兼顾小团队照看与诊疗私密性，保留更衣、工作、洁物和污物暂存。公共空间按本题需要判断。"
        )
        routes = [
            ("全科初诊", "A01 A02 B01 B02 G01 B02"),
            ("预约换药", "B01 B03 K02"),
            ("慢病随访", "A01 A04 B05 G03 B05"),
            ("治疗", "A01 B02 K01"),
            ("staff", "U01 U02 B03 K01"),
            ("logistics", "W01 W02"),
            ("waste", "K02 G01 W03"),
        ]
    rooms = {k: base["rooms"][k] for k in keep.split()}
    services = {k: v for k, v in base["services"].items() if k in {r["service"] for r in rooms.values()}}
    people = ceil(arrivals * (1 + escort) * dwell / 60)
    brief = dict(
        peak_hour=arrivals,
        escorts=escort,
        dwell_minutes=dwell,
        occupants=people,
        per_person=1.8,
        lobby=ceil(people * 1.8),
        room_net=sum(r["area"] for r in rooms.values()),
        sharing=sharing,
        decision="研究者给定服务量假设，入口短停不重复计算独立候诊及检查排队。",
        adjust=[],
    )
    gates = {"staff", "logistics", "waste"}
    trips = [
        dict(id=f"T{i:02}", role=role, gate=role if role in gates else "main", stops=["@", *stops.split(), "@"])
        for i, (role, stops) in enumerate(routes, 1)
    ]
    return base | dict(
        commission=LABELS[label],
        rooms=rooms,
        services=services,
        gross=gross,
        brief=brief,
        demand=demand,
        trips=trips,
    )


def validate_task(label, p):
    assert p == programme(label)
    b = p["brief"]
    r = p["rooms"]
    assert set(anchors(p)) == {"main", "staff", "logistics", "waste"}
    assert all(
        0 < room["area"] <= room["cap"] and room["short"] ** 2 <= room["cap"] and room["service"] in p["services"]
        for room in r.values()
    )
    assert sum(x["area"] for x in r.values()) == b["room_net"]
    assert b["room_net"] + b["lobby"] < p["gross"][1] and p["gross"][0] < domain(p).area
    assert all(
        t["gate"] in anchors(p) and t["stops"][0] == t["stops"][-1] == "@" and set(t["stops"][1:-1]) <= r.keys()
        for t in p["trips"]
    )
    assert set(anchors(p)) == {t["gate"] for t in p["trips"]}
    assert len({t["id"] for t in p["trips"]}) == len(p["trips"])
    assert not set(p) & {"graph", "intent", "plan", "doors", "boxes", "concept", "building"}
    return fingerprint(p)


def brief_text(label, p):
    b, site = p["brief"], p["layout_site"]
    lower, upper = p["gross"]
    lines = [
        f"# {LABELS[label]}",
        "",
        f"独立概念设计测试，沿用 {SOURCE[label]} 的不规则场地及退线。"
        + (
            "原委托名为中型综合门诊，这里作为三题中的大型对照，冻结输入逐项一致。"
            if label == "large"
            else "仅沿用原题的单房面积、容量、场地和来向。服务范围、峰值和行程为本题设定，不作历史提升比较。"
        ),
        "",
        p["demand"],
        "",
        b["sharing"],
        "",
        f"建筑面积 {lower}–{upper} ㎡，房间 {len(p['rooms'])} 间，净面积下限合计 {b['room_net']} ㎡。"
        f"高峰到达 {b['peak_hour']} 人/小时，陪同系数 {b['escorts']}，入口停留 {b['dwell_minutes']} 分钟，"
        f"按 {b['occupants']} 人和 {b['per_person']} ㎡/人确定到达厅净面积下限 {b['lobby']} ㎡。",
        "",
        "## 场地与约束",
        "",
        f"红线折点（米） {site['boundary']['polygon']['exterior']}",
        f"逐边退线（米） {site['setbacks']}。可建区约 {domain(p).area:.1f} ㎡。",
    ]
    for k in anchors(p):
        lines.append(f"- {k} 从{'西南东北'[approach_face(p,k)]}侧接入，位置由设计确定。")
    lines += [
        "",
        "保留四类来向及室外可达。行程起止于建筑实际门位，@ 表示相应入口。患者不进入柜台工作面或内部房，功能房不得借道。"
        "医护要能到达全部功能房。检查各角色行程、服务权限、净面积及短边、总量、越界、重叠、围合与柱位。评议洁污交叉与候诊干扰。"
        "未给定房间邻接、交通形式、建筑形态或任何平面坐标。",
        "",
        "## 功能清单",
        "",
        "| 房号 | 名称 | 科室 | 净面积范围 ㎡ | 最小短边 m | 座席、床位、工位或单元 |",
        "|---|---|---|---|---|---|",
    ]
    for k, r in p["rooms"].items():
        lines.append(
            f"| {k} | {r['name']} | {p['services'][r['service']]['name']} | {r['area']}–{r['cap']:.2f} | {r['short']:.3f} | {r['places']} |"
        )
    lines.extend(["", "## 服务行程", "", "顺序表达服务所需的实际可达性，不能据此推断直门。", ""])
    for t in p["trips"]:
        lines.append(f"- {t['id']}　{t['role']}（{t['gate']}）　{' → '.join(t['stops'])}")
    return "\n".join(lines) + "\n"
