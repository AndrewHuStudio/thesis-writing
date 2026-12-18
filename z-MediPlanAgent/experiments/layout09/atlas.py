"""Render the issued geometry at equal scale for each comparison and inspect sources separately."""

from shapely import Polygon, union_all
import pymupdf as pdf
from experiments.layout07_atlas import transform, TEAL, MUTE, FAINT
from experiments.layout08.atlas import ZONE
from experiments.layout07bf.run import get
from .survey import cases, read as nodes, DATA
from .plates import Plate, read, render, compare, full, DARK, GREY, WALL, RED
from . import ROOT, DOC, OUT

NOTES = {
    "F": (
        "三处候诊共用一段门诊大厅",
        "挂号、取药与入口共同确定前沿。内科向内折，全科向东接入，妇儿占西侧转角，后勤入口退入北侧共用边界。",
    ),
    "D": (
        "内孔为零，外墙仍可藏着两道深槽",
        "旧案在医务区两侧留下 88.36 m² 深槽。新案把医务区转向，给两端候诊留出横向界面。同线四间以上的比例也随之上升。",
    ),
    "N": (
        "三处候诊沿短厅转折",
        "较长的翼部收回后，内科和全科共用一个后场转角。新案的普通往返中位增加，最远距离略降。",
    ),
    "T": (
        "从共用外缘转入各自的诊区",
        "三个诊区沿入口大厅展开，北面一处宽退台让诊室接触外墙。新案有 19 间诊室通过无遮挡测试，最远患者和部分员工走得更远。",
    ),
    "X01": (
        "入口换边，医务区夹在两厅之间",
        "保留面向东侧的就诊入口。医务内廊转成纵向，缩短外墙折返，同时让两个诊区各有一段完整的外缘。",
    ),
    "X03": (
        "让后勤门与相邻房间共用外墙线",
        "两端独立转入诊区。旧案 4 m 以内对向槽超过 110 m²，新案清除了两条主要切口，但普通往返中位增加约 9 m。",
    ),
    "X08": (
        "消除窄槽之后，宽凹口仍需判断",
        "五处候诊借公共支路接入。东侧入口前保留宽缺口，外凹仍有约 890 m²。形态与 L 相近，朝向随场地改变。",
    ),
    "X07": (
        "固定物与未分配的内孔分开计",
        "内孔共 197.68 m²，其中 120 m² 对应给定场地约束，其余 77.68 m² 没有功能依据。医务区与临床区共界仍然偏少。",
    ),
    "M": (
        "同一分配在另一处入口方向重复出现",
        "和 N 的房间配置相近。生成器把相同的空间关系旋转后再次采用，说明它对局部地块差异的响应仍有限。",
    ),
    "L": (
        "两侧诊区围住较宽的入口退让",
        "主入口从南侧接入。右上方员工区域向外伸出，长距离交通有所缩短，支持空间仍呈重复的双排。",
    ),
    "XL": (
        "七个诊区与集中的医务后场",
        "看西北角的医务区与主楼如何搭接。此处只保留较短接触面，南侧也有很大的开口，不能用零窄槽判断整体性。",
    ),
    "Y01": (
        "单入口地块的两端候诊",
        "两个诊区相向开口，公共服务与医务空间分居大厅两侧。后场缺少独立室外入口，按单入口任务核验。",
    ),
    "Y02": (
        "斜边用地上的纵向组织",
        "医务空间与挂号取药共用中段，两个诊区占据端部。这一例的同线比例与交通占比都略有代价。",
    ),
    "Y03": (
        "三处外门与中段医务空间",
        "把两处受控外门留在后场，临床空间在南北两端转折。旧案外墙之间出现宽窄不同的槽。",
    ),
    "Y04": (
        "弧边用地上的三个候诊厅",
        "内侧候诊靠近公共厅，两个端区利用外围房间取得外墙。弧边约束作用在场地落位上，房间保持正交。",
    ),
    "Y05": (
        "缺角条件下的后场转折",
        "医务后场折向一侧。共用外墙线减少窄槽，入口到远端诊室的往返仍长于旧案。",
    ),
    "Y06": (
        "双入口与三处候诊",
        "主体量的两级退让保留转角，前场沿一段短厅展开。比较诊室朝向与支持房的重复排列。",
    ),
    "Y07": (
        "建筑避开两处固定物",
        "新案通过错动各诊区让固定物留在建筑外部。旧案包住其中一处，两个方案都不能占用固定物。",
    ),
    "Y08": (
        "五个诊区在两条方向上分配",
        "以一处分支改写长通道。医务区伸到东侧，患者从西侧大开口抵达，仍有明显的悬伸感。",
    ),
    "Y09": (
        "弧边地块的六个服务域",
        "房间数量增加后，交通支路与候诊空间的相对位置决定远端行程。外凸的后勤组团仍需单独检查。",
    ),
    "Y10": (
        "七个服务域与缺角场地",
        "大规模对照同时检查开口朝向、后勤连续性与诊室获得外墙的机会。宽凹口不计入窄槽面积。",
    ),
}

REFERENCES = [
    (
        "01",
        "山东省立医院儿科综合楼",
        "F",
        "连续前厅可以有转折",
        [
            "原图上部宽厅转向右侧，沿途连接多个服务区。",
            "右侧的窄绿带有明确标注，不能只凭形状判为缺陷。",
            "F 将三个候诊接入短厅，但缺少类似的采光组织。",
        ],
    ),
    (
        "18",
        "东营市人民医院急诊急救中心暨内科病房综合楼",
        "T",
        "多个功能区共用较长的分界线",
        [
            "图中部不同色块沿长界面紧邻，右侧有宽阔公共区。",
            "分界连续只说明位置接近，门的位置决定能否通行。",
            "T 中后场与诊区共界充分，员工仍需多次穿过候诊。",
        ],
    ),
    (
        "30",
        "佛山市禅城区中心医院",
        "X07",
        "有具体用途的留空与余量分开看",
        [
            "房间边界围绕中间的绿地和天井布置。",
            "标注中有两处庭院和四处景观，空间用途有依据。",
            "X07 内孔超出固定物的部分仍算未分配面积。",
        ],
    ),
    (
        "10",
        "石家庄第一医院新建赵卜口院区",
        "XL",
        "大体量的外缘与内部留空可以并存",
        [
            "图中部的绿地被交通与房间包围，外墙整体连续。",
            "完整外缘并不意味着需要把所有空间排满。",
            "XL 的宽开口仍在外缘，尚未生成有明确用途的内院。",
        ],
    ),
    (
        "35",
        "阳春京伦妇产医院",
        "N",
        "公共空间与建筑入口一起成形",
        [
            "原图下部的公共厅随入口后退，转角依场地改变。",
            "标注中的庭院与外部退让需要分别阅读。",
            "N 已将三个诊区靠拢，但公共厅仍是定宽通道。",
        ],
    ),
]


def reference(doc, key, name, k, headline, lines):
    sh = Plate(doc)
    sh.head(
        "实图 " + key + "    /    " + k,
        headline,
        name + "     ·     左为资料原图，中为按功能范围重绘的标注，右为合成任务首案。",
        "资料来自本地 110 例标注集。三图分别适配画框，原图方向沿用数据源。颜色按单图分区，绿色描边为标注景观或庭院。",
        "真 实 案 例",
    )
    row = next(r for r in get(OUT / "survey.json")["rows"] if r["sample"] == key)
    s = next(r for r in get(DATA / "manifest.json")["samples"] if r["sample_id"] == key)
    p = ROOT.parent / s["files"]["image"]["path"]
    sh.p.insert_image(pdf.Rect(44, 212, 553, 671), filename=str(p))
    for x, label in [
        (44, "01    /    原始平面"),
        (580, "02    /    功能范围与显式留空"),
        (1040, "03    /    生成平面     " + k),
    ]:
        sh.text(x, 188, label, 17, TEAL, True)
    parts, shapes, garden, _ = cases(nodes(key))
    pts = shapes + [Polygon(g["polygon_px"]) for g in garden]
    _, pt = transform(union_all(pts), 580, 220, 424, 437)

    def flip(x, y):
        a, b = pt(x, y)
        return a, 877 - b

    scopes = sorted({t["scope"] for t in parts})
    for ob, g in zip(parts, shapes):
        color = ZONE[scopes.index(ob["scope"]) % len(ZONE)]
        sh.poly(g, flip, color, WALL, 0.52)
    for g in garden:
        sh.poly(Polygon(g["polygon_px"]), flip, "C5DFB3", "36805A", 1.7)
    b = read(k, "09")
    render(sh, b, (1040, 220, 412, 437), "key")
    sh.line([(44, 694), (1456, 694)], FAINT, 1)
    for j, t in enumerate(lines):
        sh.text(47, 753 + 58 * j, t, 20, DARK, j == 2, w=843)
    sh.rect(940, 720, 1455, 917, GREY)
    stats = row["levels"]["0.05"]
    for j, (label, val) in enumerate(
        [
            ("标注房间   /   功能范围", f"{row['rooms']}   /   {row['scopes']}"),
            ("不同范围邻近边界对", str(row["joins"]["0.05"]["pairs"])),
            ("主连片凸包覆盖率", f"{stats['hull_fill']:.1%}"),
            ("达到一个房间尺度的内孔", str(stats["major_holes"])),
        ]
    ):
        sh.text(968, 758 + 43 * j, label, 16, MUTE)
        sh.text(1424, 758 + 43 * j, val, 18, TEAL, True, 1)


def balance(doc):
    sh = Plate(doc)
    sh.head(
        "Y01 – Y10",
        "外墙趋于连续，长行列仍在",
        "10 组未参与调试的合成任务。表内为各题首案的中位数，最后一列按题配对计数。",
        "实际发布的两代首案均为 10 份。6 m 测试只看本层外墙外的几何遮挡。逐项原值见 pairs.csv。",
        "独 立 对 照",
    )
    r = get(OUT / "fresh/findings.json")["summary"]
    headings = [
        ("open", "外凹面积", "m²", False),
        ("slit8", "净宽不超过 8 m 的对向槽", "m²", False),
        ("all_gaps", "不限宽度的对向留空", "m²", False),
        ("excess", "较凸包增周", "%", False),
        ("interface_ratio", "跨区共界占比", "%", True),
        ("traffic_share", "交通面积占比", "%", False),
        ("access6", "外侧 6 m 无遮挡诊室占比", "%", True),
        ("row4", "同线连续四间及以上占比", "%", False),
        ("median_m", "题内患者往返中位", "m", False),
        ("longest_m", "题内最远往返", "m", False),
        ("staff_wait", "中途穿过候诊的员工路径", "条", False),
    ]
    for x, n in zip(
        (45, 547, 751, 1003, 1433),
        ("指标", "单位", "Layout 08", "Layout 09", "改善    /    持平    /    回退"),
    ):
        sh.text(x, 198, n, 17, MUTE, True, 0 if x == 45 else 1)
    for j, (k, name, unit, more) in enumerate(headings):
        y = 259 + j * 59
        if j % 2 == 0:
            sh.rect(42, y - 35, 1458, y + 18, GREY)
        lo, hi = r[k]["lower"], r[k]["higher"]
        win, loss = (hi, lo) if more else (lo, hi)
        sh.text(56, y, name, 19, DARK, True)
        sh.text(547, y, unit, 16, MUTE, False, 1)
        for i, x in enumerate([751, 1003]):
            a = r[k]["medians"][i]
            sh.text(
                x,
                y,
                f"{a * 100 if unit == '%' else a:.2f}",
                20,
                DARK if not i else (TEAL if win > loss else RED),
                True,
                1,
            )
        x = 1089
        for count, color in zip([win, 10 - win - loss, loss], [TEAL, "B7C7C7", RED]):
            if count:
                sh.rect(x, y - 15, x + count * 16, y - 1, color)
                x += count * 16
        sh.text(1433, y, f"{win}    /    {10 - win - loss}    /    {loss}", 18, DARK, True, 1)
    sh.text(
        45,
        916,
        "同线比例和穿候诊的员工路径均有反弹。面积减少与距离变化分开评价，未合并为总分。",
        17,
        MUTE,
    )


def draw():
    doc = pdf.open()
    toc = []

    def mark(title):
        toc.append([1, title, len(doc) + 1])

    mark("50 间首案与交通")
    full(doc, "F", *NOTES["F"])
    compare(
        doc,
        "F",
        "50 间同题  /  门诊大厅与受控通道",
        "两代净面积相同。总占用减少约 127 m²，通过 6 m 测试的诊室由 11 增至 14，候诊席位从 29 降至 24。",
    )
    full(
        doc,
        "F",
        "医务内廊缩短，员工仍经过候诊区",
        "31 条员工路径中有 18 条途中穿过候诊厅，旧案为 12 条。下图每类只画一条代表路径，所有路径的坐标保存在 drawing.json。",
        "route",
    )
    mark("十组独立比较")
    balance(doc)
    for args in REFERENCES:
        mark(args[0] + "  " + args[1])
        reference(doc, *args)
    for k, (title, caption) in NOTES.items():
        if k == "F":
            continue
        mark(k + "  " + title)
        compare(doc, k, title, caption)
        group = "独立抽样" if k.startswith("Y") else "历史任务"
        stats = get(OUT / ("fresh" if k.startswith("Y") else "known") / "findings.json")["details"][k][
            "09"
        ]
        desc = (
            f"{group}   /   {stats['halls']} 处候诊，{stats['direct_hall']} 间诊室直接开向候诊厅。"
            f"跨区共界 {stats['shared']:.1f} m，外凹 {stats['open']:.1f} m²，其中对向留空 {stats['all_gaps']:.1f} m²。"
        )
        full(doc, k, title, desc)
        if k == "X07":
            full(
                doc,
                k,
                "绕过固定物的通道",
                "入口大厅与医务内廊在内孔边缘相接。北侧两厅与南侧两厅的远端路径仍要汇入同一公共空间。",
                "route",
            )
        if k == "Y09":
            full(
                doc,
                k,
                "跨区路径与远端服务",
                "员工、后勤画出最长的单程，患者画出往返最远的一例去程。是否交叉应结合时序和通行规则另作验证。",
                "route",
            )
    if (OUT / "sensitivity/X08/09/selection.json").exists():
        mark("X08  宽凹口的另选案")
        supplement(doc)
    doc.set_toc(toc)
    doc.set_metadata(dict(title="Layout09  /  建筑整体性与多层级空间协同生成", author="MediPlan V2"))
    doc.subset_fonts()
    DOC.mkdir(exist_ok=True, parents=True)
    doc.save(DOC / "Layout09.pdf", garbage=4, deflate=True)
    print(len(doc), "pages")


def supplement(doc):
    full(
        doc,
        "X08-B",
        "若优先缩小宽凹口",
        "另选第 5 号候选。不限宽度的对向留空由约 370 降至 41 m²，6 m 无遮挡诊室由 26 减至 22 间。此案在读图后另行发布，未替换首案。",
    )


if __name__ == "__main__":
    draw()
