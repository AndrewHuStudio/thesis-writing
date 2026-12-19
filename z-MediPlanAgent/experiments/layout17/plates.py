"""Vector plans at architectural scale, with site comparisons and measured journeys."""

import pymupdf as pdf

from experiments.layout10.draw import INK, PALE, SEA, View
from experiments.layout12.draw import _site_shape, bar
from experiments.layout14.batch import write
from experiments.layout14.draw_dims import measurements
from experiments.layout16.draw import base

from .analysis import issued, names
from .draw import Board, arrow, sheet
from .survey import BASE as FOLDER
from .survey import DOC as TARGET

CAMPUS = [
    (
        "Campus-2",
        "十科同址 B　庭院连接两片诊区",
        "庭廊把三个候诊区和东侧医技单元连接起来。室外庭院未计入建筑交通面积。",
    ),
    (
        "Campus-1",
        "十科同址 A　两翼共用门诊大厅",
        "三处候诊均服务本组诊室。检验与急诊围绕东侧转折点组织，连续直廊仍长。",
    ),
    (
        "Campus-3",
        "十科同址 C　横向展开的诊疗翼",
        "两端诊区各自向外延伸。入口到建筑外门较短，但患者室内往返增加。",
    ),
    (
        "Campus-4",
        "十科同址 D　围绕医技区转折",
        "诊疗区在大厅两侧展开。对照同址 C，检查两端的接入方向和后场交接。",
    ),
    ("Campus-5", "十科同址 E　侧翼转向", "入口两侧的组团转向不同，公共通道仍有较长的连续段。"),
]
LOTS = [
    ("Slender", "狭长地块", "沿长边折返布置。门诊入口离主外门较远，入院路径是这一方案的主要代价。"),
    ("Elbow", "L 形地块", "两翼分担诊区和医技。红线与工作量不变，后页单独改变入口或退线。"),
    ("Fork", "U 形地块", "可建区内凹处保留为室外空间，公共通道绕开缺口。"),
    ("Trap", "梯形地块", "以直角组团逐段收进，避免把地块斜边传给诊室。"),
    ("Diagonal", "斜边地块", "按可建区长向推算绘图基准，局部横轴相对原地块东向逆时针转约 35°。"),
    ("Polygon", "多边形地块", "角部通过组团转向消化，仍有部分室外余地没有明确功能。"),
    ("Notch", "双侧凹口地块", "交通主干在两处退让之间通过，红线凹口保持开敞。"),
    ("Curve", "曲线地块", "边界采用 80 段折线逼近椭圆。诊室维持正交，周边外部空间仍需景观设计。"),
]
ELBOW = [
    ("Turn", "仅移动主入口", "沿用同一条 L 形红线和 5 米退线，将入口由南移至西侧。"),
    ("Inset", "仅加深退线", "保留南侧主入口，退线由 5 米加深至 8 米。"),
]
AUTO = [
    ("ElbowAuto", "L 形地块", "仅输入边界、退线和一个入口。推定的科室和诊室数量须由委托方复核。"),
    ("CurveAuto", "曲线地块", "仅输入边界、退线和一个入口。不同角色共用场地入口，需复核室外交通。"),
    ("SlenderAuto", "狭长地块", "仅输入边界、退线和一个入口。两端功能分置，洁污路线仍有共段。"),
]
SCALE = [
    ("Base", "两科门诊", "比较同一套任务书下患者从外门入院、办理、候诊、诊察、检查和取药后的全程。"),
    ("Medium", "五科综合医院", "首层承担骨科和儿科，其他科室分配到上层。上层仅核对任务清单。"),
    ("Large", "七科综合医院", "门诊、急诊、医技、住院联系共享首层。增设外门仍沿用既有场地入口。"),
    ("Regional", "十三科综合医院", "首层承担四科共 32 间诊室。医护仍有穿越候诊区的路线。"),
    ("Small", "单科社区门诊", "沿用 Layout16 单元作为小规模对照。未实现单独的污物外运通道。"),
]
BLIND = [
    (
        "Blind",
        "社区卫生服务中心用地　冻结后盲测",
        "两条边界取自 3DM。按预设规则在最长边中点假定一个入口，与原图门诊入口不同。",
    ),
    ("MarkedMain", "同地块　原图门诊入口", "按原图读取西侧门诊口位置。此对照只输入门诊口，未要求设置急诊。"),
    (
        "MarkedBrief",
        "同地块　门诊和急诊分口",
        "补充五科任务后形成的对照方案。仅凭两处入口自动推算时，抢救与留观用房排不下。",
    ),
]


def small_site(g, name, rect):
    r = issued(name)
    p = r["plan"]
    site = p["project"]["layout_site"]
    pts = site["boundary"]["polygon"]["exterior"]
    x, y = zip(*pts)
    f = View((min(x), min(y), max(x), max(y)), rect, 38)
    _site_shape(g, f, site["boundary"]["polygon"], "AA604F", "FCF5F1", 2.3)
    for obj in site["buildable_areas"]:
        _site_shape(g, f, obj["polygon"], "6F9A84", "E9F1E8")
    base(g, p, f, marks=False)
    a = next(v for v in r["clearance"]["entries"].values() if v["primary"])
    for key, e in r["clearance"]["entries"].items():
        if e["role"] in ("emergency", "ambulance") and not any(
            t["id"] == key and t.get("proposed") for t in site["entrance_anchors"]
        ):
            route = [f(t) for t in e["approach"]]
            g.path(route, "53569D", 3.3)
            g.dot(route[0], 7, "FFFFFF", "53569D")
            g.dot(route[-1], 5, "53569D")
    path = [f(t) for t in a["approach"]]
    g.path(path, "BA442D", 3.7)
    g.dot(path[0], 8, "FFFFFF", "BA442D")
    g.dot(path[-1], 5, "BA442D")
    arrow(g, r, rect[2] - 24, rect[1] + 37)
    bar(g, f, rect[0] + 12, rect[3] - 1, 125)


def comparison(doc, items, title, tag, columns=3):
    rows = (len(items) + columns - 1) // columns
    h = 310 + rows * 700
    g = Board(
        doc,
        title,
        tag,
        "红线为用地边界，绿线为可建区。朱红色路径从场地入口连至门诊外门。蓝紫色为给定急诊口的接近路径。各图按比例尺读取。",
        h,
    )
    width = 2196 / columns
    for j, (k, label, _) in enumerate(items):
        x = 54 + (j % columns) * width
        y = 171 + (j // columns) * 700
        r = issued(k)
        q = r["review"]["metrics"]
        g.text(x + 6, y + 25, label, 28, INK, True, limit=width - 28)
        small_site(g, k, (x + 8, y + 46, x + width - 20, y + 590))
        a = next(v for v in r["clearance"]["entries"].values() if v["primary"])
        from math import dist

        length = sum(dist(a, b) for a, b in zip(a["approach"], a["approach"][1:]))
        g.text(
            x + 7,
            y + 646,
            f"室外接近  {length:.1f} m     /     患者室内往返  {q['outpatient_m']:.1f} m",
            21,
            SEA,
            True,
            limit=width - 22,
        )
        g.line((x + 6, y + 673), (x + width - 21, y + 673), PALE, 1.6)
    g.finish()


def journeys(doc):
    g = Board(
        doc,
        "同一份五科任务的实际行程",
        "Layout16   /   Layout17",
        "上排为各诊室患者室内全程，下排为医护、物流和污物路径。线条重合与交点均需结合分时管理复核。",
        1970,
    )
    for i, k in enumerate(["Old-Medium", "Medium"]):
        r = issued(k)
        p = r["plan"]
        x = 54 + i * 1112
        q = r["review"]["metrics"]
        label = ("Layout16   围院基线", "Layout17   组团折转")[i]
        g.text(x, 209, label, 30, INK, True)
        g.text(
            x + 1060,
            209,
            f"患者平均  {q['outpatient_m']:.2f} m    /    医护穿候诊  {q['staff_wait']} 条",
            21,
            SEA,
            True,
            1,
        )
        for j, roles in enumerate([["patient"], ["staff", "logistics", "waste"]]):
            y = 236 + j * 770
            f = View(measurements(p)["bounds_m"], (x + 5, y, x + 1060, y + 737), 22)
            base(g, p, f, marks=False, quiet=True)
            for role in roles:
                width = {"patient": 3.0, "staff": 1.8, "logistics": 3.1, "waste": 4.4}[role]
                color = {"patient": "AD4D32", "staff": "3D6C95", "logistics": "088268", "waste": "A6346A"}[
                    role
                ]
                for t in r["review"]["journeys"]["routes"][role]:
                    g.path([f(a) for a in t["points"]], color, width)
                    g.dot(f(t["points"][-1]), 3.6, color)
    for j, (color, name) in enumerate(
        [("AD4D32", "患者"), ("3D6C95", "医护"), ("088268", "净物流"), ("A6346A", "污物")]
    ):
        x = 58 + j * 410
        g.line((x, 1828), (x + 70, 1828), color, 6)
        g.text(x + 98, 1836, name, 24, INK)
    g.finish()


def main():
    TARGET.mkdir(exist_ok=True, parents=True)
    labels = {}
    with pdf.open() as doc:

        def plans(items, series):
            for key, title, note in items:
                print(key, flush=True)
                labels[key] = sheet(doc, key, series + title, note)

        plans(CAMPUS[:1], "")
        comparison(
            doc,
            [("Old-Campus", "Layout16　围院基线", "")] + sorted(CAMPUS),
            "一块场地，同一份十科任务",
            "01   /   组织比较",
        )
        plans([CAMPUS[1], *CAMPUS[2:]], "")
        comparison(doc, LOTS[:4], "相同医疗任务下的边界适应", "02   /   五科任务", 2)
        plans(LOTS[:4], "五科同题　")
        comparison(doc, LOTS[4:], "斜向、折线和曲线边界", "02   /   五科任务", 2)
        plans(LOTS[4:], "五科同题　")
        comparison(doc, [LOTS[1], *ELBOW], "同一块 L 形用地的两次单项改变", "03   /   控制变量")
        plans(ELBOW, "场地对照　")
        journeys(doc)
        plans(SCALE, "规模对照　")
        comparison(doc, AUTO, "仅给出用地边界、退线与入口", "04   /   自主推算")
        plans(AUTO, "自主推算　")
        comparison(doc, BLIND, "社区医疗地块与入口条件", "05   /   留出地块")
        plans(BLIND, "")
        pairs = []
        for k, caption, _ in LOTS:
            if (FOLDER / "arrival" / (k + ".json")).is_file():
                pairs.extend([(k, caption + "　初选", ""), ("Alt-" + k, caption + "　复选", "")])
        comparison(doc, pairs[:4], "门诊外门与场地入口的距离", "06   /   加计室外往返", 2)
        comparison(doc, pairs[4:], "室内与室外行程的取舍", "06   /   加计室外往返", 2)
        plans(
            [
                (
                    "Alt-Slender",
                    "狭长用地的第二种接入方式",
                    "从入口至建筑外门缩短至 30.25 m，室内平均往返缩短至 123.43 m。最长直通段增至 73.72 m。",
                ),
                ("Alt-Polygon", "多边形用地的第二种接入方式", "室外接近缩短 2.13 m，室内往返仍为 108.66 m。"),
            ],
            "复选　",
        )
        assert set(names()) == set(labels)
        doc.set_metadata({"title": "MediPlan Layout17  /  多模式空间组织与场地适应", "author": "MediPlan V2"})
        doc.set_toc([[1, doc[i].get_text().splitlines()[1], i + 1] for i in range(len(doc))])
        doc.subset_fonts()
        doc.save(TARGET / "Layout17.pdf", garbage=4, deflate=True)
    write(FOLDER / "labels.json", labels)


if __name__ == "__main__":
    main()
