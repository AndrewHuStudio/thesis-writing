"""Issue vector floor plans first. Use the same scale within each comparative spread."""

import pymupdf as pdf

from core.workspace import ROOT
from experiments.layout10.draw import BASE, GREY, INK, PALE, SEA, View
from experiments.layout12.draw import keyplan
from experiments.layout12.draw_symbols import portals
from experiments.layout14.batch import read, write
from experiments.layout14.draw_dims import measurements

from .draw import Board, base, issued, sheet
from .survey import BASE as FOLDER

TARGET = ROOT / "../docs/layout/layout16"
CASES = [
    (
        "Campus-cross",
        "十科综合医院  /  首层平面",
        "骨科和全科分列主入口两侧，耳鼻喉科接次入口。急诊与影像在西翼，住院联系与检验在东翼。",
    ),
    (
        "Regional-cross",
        "十三科综合医院  /  首层平面",
        "首层容纳 32 间诊室。骨科、儿科、全科与内科留在本层，其余 72 间诊室保留在上层任务中。",
    ),
    (
        "Campus-ring",
        "十科同址  /  单院与分区服务厅",
        "诊区沿内庭北侧集中，首层就诊往返平均 197.7 m。此方案的公共直行段短于入口双翼，患者往返更远。",
    ),
    (
        "Campus-bridge",
        "十科同址  /  两庭之间的横向联系",
        "连桥连接医技和生活服务两条纵向通道。急诊、影像与住院侧互换，北部采用前后两类候诊位置。",
    ),
    (
        "Campus-twin",
        "十科同址  /  诊廊尽端候诊",
        "候诊厅移入诊区深处。按先候诊、再就诊的顺序行走，平均往返 253.4 m，为同址五案中最长。",
    ),
    (
        "Campus-court",
        "十科同址  /  两座错位内庭",
        "折廊从内庭侧边接入，连接两条纵向通道。折廊增加了路径选择，也增加了交通面积。",
    ),
    (
        "Regional-ring",
        "十三科同址  /  集中诊区与侧向接驳",
        "四个门诊单元集中在西侧，连续公共直行段约 48 m。分散服务仍未消除诊区与药房间的折返。",
    ),
    (
        "Notch-bridge",
        "缺角场地  /  急诊与住院分侧到达",
        "委托提供六个独立的场地入口。急诊由东侧到达，住院从西侧进入，建筑外门与场地边界之间仍需组织室外交通。",
    ),
    (
        "Regional-site-ring",
        "单入口场地  /  由用地推定医疗需求",
        "仅给红线、退线和一个场地入口。推定 14 科、111 间诊室，首层保留 5 科。增设外门共用唯一场地入口。",
    ),
    (
        "Campus-site-ring",
        "单入口场地  /  不等深的诊区",
        "四个诊区的实际房间数不同。局部加深诊前廊，接通后勤通道。上层只列需求，不绘制平面。",
    ),
    (
        "Medium-ring",
        "五科委托  /  儿科与骨科留在首层",
        "保留指定骨科到达点，配置采血、检验、影像和急诊。新增服务使本层就诊往返长于原五科方案。",
    ),
    (
        "Mixed-ring",
        "三科委托  /  小型缺角场地",
        "8.4 m 基准柱距未能落位，改用 8.1 m。内科和儿科留在首层，眼科分至二层。",
    ),
    (
        "Skew-ring",
        "双科门诊  /  斜边场地",
        "保留影像和药房。未预设急诊、住院联系与独立检验中心，入口前场和内庭随服务量缩小。",
    ),
    (
        "Small-ring",
        "单科门诊  /  最小规模对照",
        "按三间诊室委托生成。医护与患者仍共用部分走道，污物运输仍经过公共区。",
    ),
]

COLORS = {
    "patient": "087B72",
    "emergency": "D44E2F",
    "inpatient": "7B51A0",
    "staff": "3569A2",
    "logistics": "AD691D",
    "waste": "A91F58",
}


def comparison(doc, code, title):
    g = Board(
        doc,
        title + "  /  同一场地与全院任务",
        "布局对照    /    同比例",
        "只比较两版都保留的首层科室，按诊室等权计算。往返包含挂号、候诊、就诊、检查、结算、取药和返回入口。上层行程未计。",
        1590,
    )
    records = [issued(code + "-" + form) for form in ("linked", "cross")]
    match = read(FOLDER / "comparison.json")[code + "-cross"]["matched"]
    bounds = [measurements(r["plan"])["bounds_m"] for r in records]
    scale = min(min(1010 / (u - x), 987 / (v - y)) for x, y, u, v in bounds)
    g.line((1152, 171), (1152, 1465), PALE, 1.7)
    for i, (r, box) in enumerate(zip(records, bounds, strict=True)):
        p = r["plan"]
        m = r["review"]["metrics"]
        x = 65 + 1146 * i
        g.text(
            x,
            204,
            ["Layout15    /    全部门诊置于首层", "Layout16    /    首层分翼，上层分担门诊"][i],
            31,
            INK,
            True,
        )
        g.text(
            x,
            244,
            f"首层 {m['ground']} 科    ·    {m['clinics']} 间诊室    ·    {m['count']} 间非交通房间",
            21,
            GREY,
        )
        a, b, c, d = box
        w, h = (c - a) * scale, (d - b) * scale
        f = View(box, (x + 512 - w / 2, 790 - h / 2, x + 512 + w / 2, 790 + h / 2))
        base(g, p, f, marks=False)
        g.line((x, 1320), (x + 1026, 1320), PALE, 1.6)
        g.text(x, 1362, "共同科室    /    " + "、".join(match["groups"]), 21, GREY)
        for j, (name, value) in enumerate(
            [
                ("同科室就诊往返", f"{match[['linked', 'updated'][i]]:.1f} m"),
                ("最长公共直行段", f"{m['straight']['m']:.1f} m"),
                ("相似组团占比", f"{m['repeat_fraction']:.0%}"),
            ]
        ):
            g.text(x + 340 * j, 1410, name, 20, GREY)
            g.text(x + 340 * j, 1463, value, 39, SEA, True)
    g.finish()


def flow(doc):
    r = issued("Campus-cross")
    p = r["plan"]
    g = Board(
        doc,
        "十科入口双翼  /  六类室内行程",
        "路径复算    /    室内",
        "每格仅绘一条实际行程，选取最接近该类均值的路线。空心点为起点，实心点为终点。检查患者与急诊转运共用部分影像通道。",
        1770,
    )
    journeys = r["review"]["journeys"]
    names = ["门诊患者", "急诊患者", "住院患者", "医护人员", "物资运输", "污物运输"]
    box = measurements(p)["bounds_m"]
    for i, (role, color) in enumerate(COLORS.items()):
        x, y = 60 + 743 * (i % 3), 168 + 751 * (i // 3)
        listed = journeys["routes"][role]
        avg = journeys["summary"][role]["mean_m"]
        t = min(listed, key=lambda a: abs(a["length_m"] - avg))
        g.text(x, y + 34, names[i], 29, color, True)
        g.text(x + 680, y + 34, f"{len(listed)} 条   /   均值 {avg:.1f} m", 21, GREY, False, 1)
        g.line((x, y + 55), (x + 682, y + 55), PALE, 1.5)
        f = View(box, (x + 12, y + 80, x + 669, y + 659))
        base(g, p, f, False, True)
        pts = [f(pt) for pt in t["points"]]
        g.path(pts, BASE, 6.1)
        g.path(pts, color, 3.5)
        g.dot(pts[-1], 6, color, BASE)
        g.dot(pts[0], 7, BASE, color)
        g.dot(pts[-1], 3, color)
        rooms = {a["id"]: a["name"] for a in p["rooms"]}
        stop = [rooms.get(k, "出入口") for k in t["stops"]]
        g.text(x + 340, y + 700, " → ".join(stop), 18, INK, False, 0.5, 688)
    g.finish()


def site(doc):
    g = Board(
        doc,
        "场地入口与建筑外门  /  室外共享路径",
        "到达分析    /    北向上",
        "实线为场地给定点至建筑门口的可见折线路径。未模拟车道、转弯半径、救护车落客或室外洁污隔离。",
        1290,
    )
    report = read(FOLDER / "comparison.json")
    for i, (n, title) in enumerate(
        [("Campus-cross", "十科双翼"), ("Notch-bridge", "缺角场地"), ("Regional-site-ring", "单点输入")]
    ):
        r = issued(n)
        p = r["plan"]
        a = 57 + 743 * i
        g.text(a, 216, title, 31, INK, True)
        entries = r["clearance"]["entries"]
        f = keyplan(g, p, p["project"], (a + 12, 283, a + 676, 956), portals(p))
        for e in entries.values():
            pts = [f(pt) for pt in e["approach"]]
            color = COLORS[e["role"]]
            g.path(pts, color, 2.7)
            g.dot(pts[-1], 5, color, BASE)
            g.dot(pts[0], 6, BASE, color)
        gates = len({tuple(e["point"]) for e in entries.values()})
        g.text(a, 263, f"{gates} 个场地入口   /   {len(entries)} 道建筑外门", 23, GREY)
        g.text(
            a,
            1012,
            f"不同角色室外路径相交或共点    {len(report[n]['exterior']['overlap'])} 对",
            23,
            INK,
            True,
        )
        g.text(
            a,
            1052,
            ["新增外门仍与原有到达点相连。", "急诊、住院各有独立场地入口。", "全部外门共用一个场地入口。"][i],
            20,
            GREY,
        )
    for j, (role, name) in enumerate(
        zip(COLORS, ["门诊", "急诊", "住院", "医护", "物资", "污物"], strict=True)
    ):
        a = 62 + j * 368
        g.line((a, 1137), (a + 52, 1137), COLORS[role], 5)
        g.text(a + 72, 1146, name, 22, INK)
    g.finish()


def main():
    TARGET.mkdir(exist_ok=True, parents=True)
    labels = {}
    with pdf.open() as doc:
        for i, (n, title, note) in enumerate(CASES):
            print(n, flush=True)
            labels[n] = sheet(doc, n, title, note)
            if i == 1:
                comparison(doc, "Campus", "十科委托")
                comparison(doc, "Regional", "十三科委托")
                flow(doc)
                site(doc)
        doc.set_metadata(
            {"title": "MediPlan Layout16  /  综合医院首层功能与空间组织", "author": "MediPlan V2"}
        )
        doc.set_toc([[1, doc[i].get_text().splitlines()[1], i + 1] for i in range(len(doc))])
        doc.subset_fonts()
        doc.save(TARGET / "Layout16.pdf", garbage=4, deflate=True)
    write(FOLDER / "labels.json", labels)


if __name__ == "__main__":
    main()
