"""Comparison plates and offline assembly. No plan is generated here."""

import sys
from core.workspace import ACCEPTANCE
from .run import frozen
from .traffic_comparison import archive
from .traffic_draw import Canvas, W, H, plot, sheet, pairs, TEAL, INK, DIM, RED, note
from .traffic_gallery import handoffs, load
from .expression_draw import comparisons


def whole(batch):
    legacy = archive("unit21e", "M")[0]
    old = archive("permissions", "M")[0]
    new = load(batch, "finalM")
    for data in [legacy, old, new]:
        data["site"].update(size=[110, 85], land=frozen("M")["layout_site"])
    a = new["result"]["check"]["access"]["patient"]
    patient = {k for row in a for k in row}
    new["staff_only"] = [
        k for k, v in new["graph"]["nodes"].items() if v["kind"] == "traffic" and k not in patient
    ]
    return legacy, old, new


def opened(c, old, new):
    p = sheet(
        c,
        "M    /    同一场地与任务书",
        "四科候诊直接通往诊室，公共通道沿两院转折",
        "同为 88 间功能房，北向朝上。两图按同一比例绘制。浅绿为公共交通，红线为场地边界，虚线为退线。",
    )
    for i, (d, title, legend, comment) in enumerate(
        [
            (
                old,
                "原 cluster    /    历史选案",
                "公共街接 13 个单元    ·    124 处开口",
                "四科 16 间诊室都能从科廊进入。三间另开候诊门，候诊服务与实际分配仍有差别。",
            ),
            (
                new,
                "本轮    /    人工指定交通图，离线求解",
                "横向分配接东侧检查通道    ·    126 处开口",
                "16 间直接面向本科候诊。儿科在检查通道东侧，主入口到这四间诊室多经一个交通节点。",
            ),
        ]
    ):
        x = 74 + 1140 * i
        p.text(x, 1324, title, 32, TEAL, True)
        plot(p, d, (x, 449, 1088, 840))
        p.text(x, 350, legend, 26, INK, True)
        note(p, x, 290, comment, 1050, 24)
    p.text(
        74,
        170,
        "本轮未形成真实智能体整楼选案。右图经过人工协调与局部返修，只用于判断空间组织能否实现。",
        23,
        RED,
        True,
    )
    c.showPage()


def plate(c, data, title, sub, entries, callouts):
    p = sheet(c, "M    /    首层平面", title, sub)
    xy, scale = plot(p, data, (50, 208, 1590, 1160))
    for k, txt, dx, dy in entries:
        d = next(d for d in data["result"]["plan"]["doors"] if d["b"] == "@" + k)
        x, y = xy(*d["point"])
        p.text(x + dx, y + dy, txt, 19, RED, True, "mid")
    for i, (label, body) in enumerate(callouts):
        y = 1300 - i * 228
        p.text(1700, y, label, 29, TEAL, True)
        note(p, 1700, y - 56, body, 600, 23, DIM, 5)
    p.text(1540, 187, "北向朝上", 19, DIM, False, "right")
    c.showPage()


def detail(c, legacy, old, new):
    plate(
        c,
        new,
        "采血候诊临院，后勤入口仍有交叉风险",
        "离线 M    /    绿色为公共交通，较深灰紫为患者不能进入的交通。入口只标建筑开门位置。功能房小格按房号定位。",
        [
            ("main", "主入口", -45, 0),
            ("staff", "医护", 0, 28),
            ("logistics", "后勤", 0, -30),
            ("waste", "污物", 0, -30),
        ],
        [
            (
                "01    两处分诊",
                "西侧大厅连接 A01 所在的服务区，北侧分配通道接 A02。两者无共墙、无直门，但首诊挂号远离西南主门。",
            ),
            (
                "02    候诊与分配",
                "内、外、儿、妇 4 个本科候诊直通 16 间诊室，另接 6 个处置、观察或检查空间。候诊与过路共用面积，未排座椅。",
            ),
            (
                "03    东侧检查",
                "影像机房面向 G01。控制室与阅片室接南侧医护通道，患者无此权限。医护从北侧到此仍经过公共交通。",
            ),
            (
                "04    两处封闭院落",
                "净空轮廓约 8.7 × 11.8 m 与 21.3 × 10.8 m。均无通行门，未计入室内网络。未验证各房天然采光。",
            ),
            (
                "05    南侧后勤",
                "两扇外门分别服务后勤与污物，室内同接一处后勤空间。分门不能证明洁污分流。柱位调整及设备净空尚需专项验证。",
            ),
        ],
    )
    plate(
        c,
        old,
        "原 cluster    /    一条街接 13 条科内直廊",
        "历史智能体选案    /    permissions · M    /    复核第 3 版试排、第 1 案。保留原门表和原柱位。",
        [
            ("main", "主入口", -45, 0),
            ("staff", "医护", 0, 27),
            ("logistics", "后勤", 0, -28),
            ("waste", "污物", 39, 0),
        ],
        [
            (
                "01    公共与科内",
                "主厅开向一条东西公共街，沿街两侧布置南北向科廊。13 个单元均有单一公共接入。",
            ),
            ("02    内科 B", "B01 与 B02 确有患者门。B02 至 B06 仍各有科廊门，患者可以全部绕过候诊。"),
            ("03    分诊 A", "A01 与 A02 处于同组且共墙。原不共墙偏好被撤销，只保留不直通。"),
            (
                "04    预测证据",
                "历史 Frequency 采纳 Z01 与 Z06 的联系，实测有 1.1 m 直门。该结果未写入本轮整楼模型委托。",
            ),
            (
                "05    设计代价",
                "四科诊室均经大厅、公共街和科廊到达。科内无公共穿越，但各科只有一个接入方向。",
            ),
        ],
    )
    plate(
        c,
        legacy,
        "V2.1    /    以次厅与联系廊串接诊疗带",
        "历史智能体选案    /    unit21e · M    /    复核第 5 版试排、第 1 案。同一冻结任务，临床关系字段与本轮不同。",
        [
            ("main", "主入口", -45, 0),
            ("staff", "医护", 0, 28),
            ("logistics", "后勤", 0, -28),
            ("waste", "污物", 0, -28),
        ],
        [
            (
                "01    带间联系",
                "公共节点从大厅向东连续串接。公共交通有多个节点，诊疗带均沿南北向布房。",
            ),
            (
                "02    合并服务",
                "外科与儿科共用一条挂房走廊。多科组团按实际接入计一次，科室服务则仍按冻结房号拆开。",
            ),
            ("03    候诊", "四科的候诊均无通向本科诊室的直接患者门。图中的等候仍可经科廊到达。"),
            (
                "04    到达层级",
                "按合并分段后的通行图，从建筑主门到 8 间诊室需经 3 个交通节点，另 8 间经 6 个。",
            ),
            ("05    对照限制", "该版未存本轮逐条必须关系，不能以新版关系数为分母追算历史达标率。"),
        ],
    )


def return_trip(c, b):
    p = sheet(
        c,
        "06    /    局部与整体往返",
        "妇科六间房    /    保留其他单元，只重算冲突界面",
        "本轮第二种公共图的已解边界。研究者固定其余单元，限定妇科可用范围 12.2 × 14.4 m。此为离线对照，未调用模型。",
    )
    for i, (name, heading, txt) in enumerate(
        [
            (
                "offer1/E",
                "首个局部解    /    13.5 × 14.6 m",
                "同向外接框多出 1.3 m 与 0.2 m。仅保留该案时，允许旋转的整体模型仍无解。",
            ),
            (
                "roundE2",
                "返修局部解    /    14.4 × 12.2 m",
                "同向重算未解。交换局部边界两轴后重新求解，E06 从右侧移至上方。旋回总图，六间房正好填入限定范围。",
            ),
        ]
    ):
        x = 74 + i * 1140
        p.text(x, 1325, heading, 30, TEAL, True)
        plot(p, load(b, name) | dict(site=dict(size=[15, 15])), (x, 462, 1080, 818), True, True)
        note(p, x, 356, txt, 1040, 24)
    p.text(
        76,
        232,
        "整体复验    /    14 个其他单元和 5 个公共或专用节点保持位置。接口复排成功，随后对全楼另做医护通行修订。",
        25,
        INK,
        True,
    )
    p.text(
        76,
        171,
        "左、右均为局部坐标。首案不足以证明场地无解。后续通行审查检出 22 个节点缺医护通路，最终图见第 2 页。",
        22,
        DIM,
    )
    c.showPage()


def failures(c, batch):
    p = sheet(
        c,
        "06    /    等预算冷启动",
        "公共连接改变了占用轮廓，两图仍有封闭空隙",
        "末轮定位结果    /    红色填充为复核未通过的空隙。两图均止于轮廓检查，未生成最终门表和柱网。",
    )
    for i, text in enumerate(["甲    大厅接检查，检查接治疗", "乙    专科接检查，大厅接治疗"]):
        data = load(batch, f"paired3/{i}")
        r = data["result"]
        event = r["events"][-1]
        if "enclosure" not in event["errors"] or not r["errors"]:
            raise ValueError("expected rejected envelope")
        rects = event["position"]["boxes"]
        plan = dict(boxes=rects, parts={k: [k] for k in rects}, doors=[])
        x = 74 + 1140 * i
        p.text(x, 1325, text, 30, TEAL, True)
        site = dict(size=[110, 85], land=frozen("M")["layout_site"])
        xy, _ = plot(
            p,
            dict(graph=data["graph"], site=site, result=dict(status="occupancy", plan=plan)),
            (x, 438, 1088, 840),
        )
        gaps = event["gaps"]
        for gap in gaps:
            if gap["holes"]:
                raise ValueError("interior ring needs separate rendering")
            p.path([xy(*pt) for pt in gap["outline"]], RED, 2, "#F4BCAE", close=True)
        gap = max(gaps, key=lambda v: v["axis_m2"])
        p.text(
            x,
            344,
            f'{len(gaps)} 处未解决    /    最大 {gap["axis_m2"]:.2f} ㎡    /    8 轮共 {r["seconds"]:.1f} 秒',
            26,
            RED,
            True,
        )
        detail = [
            "两条长通道从北厅向南伸出，治疗区位于东南侧。中央不规则空隙夹在服务、妇科与检查之间。",
            "大厅与治疗沿西侧接续，检查在东侧。中央后勤与服务区相邻处仍有大块空隙，不能当成庭院。",
        ][i]
        note(p, x, 278, detail, 1040, 23)
    p.text(
        74,
        172,
        "每图局部 55 次试排中 53 次通过。整体末轮均返回 OPTIMAL，仅说明满足当轮定位模型。此页没有合格候选。",
        22,
        INK,
        True,
    )
    c.showPage()


def build(batch, output):
    if output.exists():
        raise FileExistsError(output)
    c = Canvas(str(output), pagesize=(W, H))
    c.setTitle("MediPlan  |  科室交通图与正交嵌入  ·  2026.12.23")
    legacy, old, new = whole(batch)
    opened(c, old, new)
    detail(c, legacy, old, new)
    return_trip(c, batch)
    handoffs(c, batch)
    comparisons(c, batch / "five")
    pairs(c, batch / "fill")
    failures(c, batch)
    c.save()


if __name__ == "__main__":
    folder = ACCEPTANCE / sys.argv[1]
    build(folder, folder / sys.argv[2])
