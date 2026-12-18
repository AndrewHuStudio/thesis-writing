"""Vector folio with marks keyed to published rooms, audited portals and approach polylines."""

import pymupdf as pdf
from .drawing import (
    Sheet,
    Plate,
    site,
    plan,
    scale_bar,
    north,
    ROOT,
    get,
    INK,
    MUTE,
    TEAL,
    WHITE,
    RED,
    BLUE,
    VIOLET,
    PAPER,
    FAINT,
    GREEN,
)
from . import DOC

PAGES = [
    Plate(
        "final/T",
        "T 04",
        "三向展开的候诊组团",
        "全科与内科沿街向两端展开，妇儿连接后勤廊。医护去两翼须先穿过妇儿候诊。",
        4,
    ),
    Plate(
        "final/T",
        "T 07",
        "侧翼与单院",
        "全科从主街端部进入，内科与妇儿围合一院。三处分诊台均朝向各自候诊厅。",
        7,
    ),
    Plate(
        "final/T",
        "T 01",
        "三组团围合两院",
        "三处分诊贴厅，后勤廊接三条区廊。员工去部分诊疗空间仍要穿过候诊。",
        1,
    ),
    Plate(
        "final/T",
        "T 02",
        "医护前室与专用联廊",
        "分诊台双向开门，员工穿厅降到零。为此增加了三处前室和一条贯通联廊。",
        2,
    ),
    Plate(
        "final/T",
        "T 04",
        "最长路径穿越妇儿组团",
        "红线沿普通就诊行程画至诊室。蓝线由医护入口出发，紫线从后勤入口出发。",
        4,
        True,
    ),
    Plate(
        "final/T",
        "T 02",
        "绕开候诊后的医护路径",
        "蓝线示最长员工路径。医护与患者仍共用部分门洞，紫线只示最长一条后勤路径。",
        2,
        True,
    ),
    Plate(
        "final/S",
        "S 02",
        "单入口小型门诊",
        "单候诊厅和短区廊服务七间诊室。公用与内部服务均从同一入口进入。",
    ),
    Plate(
        "final/D", "D 06", "双入口分配", "医护有独立入口，内部服务与医护共线。室外退界和缺角见右侧总图。"
    ),
    Plate(
        "final/R",
        "R 02",
        "固定庭院与新围合空间",
        "总图中的深绿地块须留空。缩短患者行程后，比原候选多出二十条员工穿厅路径。",
    ),
    Plate(
        "final/L",
        "L 05",
        "椭圆退界内的五个组团",
        "五个组团围合四个院落。诊室沿周边和内院分布，只有十一间接触外轮廓。",
    ),
    Plate(
        "final/XL",
        "XL 01",
        "七组团单侧布置",
        "七个组团沿同侧展开。院落之间保持连续的后勤廊，门诊街两端距离过长。",
        1,
    ),
    Plate(
        "final/XL",
        "XL 02",
        "七组团双侧布置",
        "最远往返缩短 68.70 m。后排服务带偏长，前排三翼缺少直达后勤的路径。",
        2,
    ),
    Plate(
        "final/XXL",
        "XXL 01",
        "十个组团与五个院落",
        "共 217 个任务书实例。主街南侧四翼仍为尽端，医护从后部前往这些诊区需借道。",
        1,
    ),
    Plate(
        "final/XXL",
        "XXL 07",
        "十个组团的连续后勤廊",
        "员工穿厅降至一条，但两条横向廊道过长。患者最远往返超过 220 m。",
        7,
    ),
    Plate(
        "revision-final-T/before",
        "T R1",
        "增设诊室前",
        "全科五间普通诊室，另有两间初诊。下页保留原有房间与开口，只延长一段区廊。",
    ),
    Plate(
        "revision-final-T/after",
        "T R2",
        "增设一间全科诊室",
        "红框为新增的 18 ㎡ 诊室。只增一樘门，局部改动覆盖 26.31 ㎡，最远往返增加 13.19 m。",
        edited=True,
    ),
    Plate(
        "revision-final-T/rebuilt",
        "T NEW",
        "同一变更的全局重排",
        "改用全局重排后最远往返回到 82.63 m。原有十间房移位，十处旧开口未保留。",
    ),
    Plate(
        "control/M/side",
        "M 06",
        "既定拓扑下的侧向组织",
        "Layout06 的同题最优候选。按相同任务书复核，最长普通往返 80.08 m。",
    ),
    Plate(
        "control/M/A",
        "M 07A",
        "联合搜索的紧凑方案",
        "07-A 全预算第十案。患者最长往返略短于新版，但中位行程较长。",
    ),
    Plate(
        "final/M",
        "M 07BF",
        "重组公共功能与分区",
        "新版第六案。患者中位行程缩短至 53.79 m，交通占比高于上一页。",
    ),
    Plate(
        "control/N/A",
        "N 07A",
        "异形退界中的短路径",
        "07-A 第十案。室外接近 16.55 m，经候诊厅到诊室再返回入口，全程最长 79.56 m。",
    ),
    Plate(
        "final/N",
        "N 07BF",
        "接近较短，室内绕行",
        "新版第五案。外部接近缩短，内部往返增加。三处分诊台贴厅仍不足以抵消长路径。",
    ),
    Plate("final/H", "H 04", "北入口与增量任务", "任务书增至五十七个空间。二十一间诊室均有外缘接触。"),
    Plate(
        "blind/U01",
        "U01",
        "梯形可建区内的小型门诊",
        "单入口服务七间诊室。室外接近 9 m，员工与患者共用门诊入口。",
    ),
    Plate(
        "blind/U02",
        "U02",
        "弧形可建区与双入口",
        "两入口从两侧接近。十七间诊室都能接触外轮廓，十一条员工路径经过候诊。",
    ),
    Plate(
        "blind/U03",
        "U03",
        "缺角场地与三个入口",
        "三组团共二十四间诊室。后勤路径未借道候诊，员工穿厅仍有二十条。",
    ),
    Plate(
        "blind/U04",
        "U04",
        "转向后的前后两列",
        "北侧独立翼与南侧三翼共用门诊街。后勤带显著伸出，室外接近仍可缩短。",
    ),
    Plate(
        "blind/U05",
        "U05",
        "两块预留庭院之间",
        "入口两侧伸出两翼，室外患者接近超过 41 m。深绿预留地与图中两个围合院分别计量。",
    ),
    Plate(
        "blind/U06",
        "U06",
        "收分边界与连续院落",
        "四十八间诊室中三十九间贴内院。共五个围合院，需后续核日照和通风。",
    ),
    Plate(
        "blind/U08",
        "U08",
        "八组团的缺角场地",
        "六十四间诊室完成就诊往返。患者室外接近 55.47 m，员工穿厅六十条。",
    ),
    Plate(
        "blind/U10",
        "U10",
        "双入口与两个内院",
        "两处分诊台贴厅，员工最长接近仍偏远。椭圆退界用折线近似，建筑保持正交。",
    ),
]


def heading(sh, no, code, title, subtitle):
    sh.rect(0, 0, 1500, 6, TEAL)
    sh.text(36, 35, "MEDIPLAN     /     LAYOUT 07  B–F     +     医院首层空间研究", 13, TEAL, True)
    sh.text(36, 78, title, 32, INK, True)
    sh.text(1464, 45, code, 28, INK, True, 1)
    sh.text(1464, 76, f"空间试验图集     /     {no:02}", 14, MUTE, False, 1)
    sh.text(36, 106, subtitle, 16, MUTE, False, 0, 1250)
    sh.line([(36, 122), (1464, 122)], FAINT, 0.8)


def footer(sh):
    sh.line([(36, 951), (1464, 951)], FAINT)
    sh.text(
        36,
        977,
        "脚本实测    /    合成委托    /    净空间图，未计墙厚、门扇、结构及设备管井。路径按开口中心线计算，未核工程合规。",
        13,
        MUTE,
    )
    sh.text(1464, 977, "首层  01    /    单位  m", 13, TEAL, True, 1)


def draw(doc, page):
    sh = Sheet(doc)
    data = page.load()
    c, f, m, a, s, paths = data
    heading(sh, len(doc), page.code, page.name, page.caption)
    sc, mass = plan(sh, data, (44, 151, 1160, 737), page.path, page.edited)
    scale_bar(sh, 45, 925, sc)
    north(sh, 1189, 904)
    sh.rect(1230, 137, 1465, 935, PAPER)
    site(sh, c, (1247, 157, 201, 154), a["audit"]["openings"], mass)
    sh.text(1347, 333, "红线   /   绿底可建区   /   黑色建筑", 12, MUTE, False, 0.5)
    count = sum(r["count"]["value"] for r in c["brief"]["rooms"])
    rows = [
        ("任务书  /  全部空间", f"{count}  /  {len(f['spaces'])}"),
        ("诊室  /  候诊位", f"{m['clinics']}  /  {sum(m['seats'])}"),
        ("开口数", len(a["audit"]["openings"])),
        ("交通面积占比", f"{m['traffic_share']:.1%}"),
        ("普通往返中位", f"{m['median_m']:.2f} m"),
        ("普通往返最长", f"{m['longest_m']:.2f} m"),
        ("含挂号取药最长", f"{m['extended']['longest_m']:.2f} m" if m["extended"] else "未计"),
    ]
    if "staff" in m:
        t = m["staff"]
        rows.extend(
            [
                ("员工穿厅  /  路径", f"{t['via_wait']}  /  {t['count']}"),
                ("员工最长单程", f"{t['longest_m']:.2f} m"),
                ("医患共用门对", t["shared_patient_doors"]),
            ]
        )
    for j, (k, v) in enumerate(rows):
        y = 372 + 30 * j
        sh.text(1244, y, k, 13, MUTE)
        sh.text(1451, y, v, 15, INK, True, 1)
    sh.line([(1245, 665), (1450, 665)], FAINT)
    sh.text(1245, 696, "识图" if not page.path else "分角色最长路径", 16, TEAL, True)
    for i, (col, label) in enumerate(
        [(RED, "门诊入口与患者"), (BLUE, "医护入口与员工"), (VIOLET, "后勤入口与物资")]
    ):
        y = 724 + i * 25
        if page.path:
            sh.line([(1245, y - 4), (1261, y - 4)], col, 3)
        sh.dot((1253, y - 4), 4, col)
        sh.text(1274, y, label, 13, INK)
    sh.line([(1245, 795), (1261, 795)], TEAL, 2.5)
    sh.text(1274, 800, "室内通行开口", 13, INK)
    for i, (col, name) in enumerate(
        [("FFC363", "候诊厅与座位"), ("DFEBD3", "建筑围合的内院"), ("CCD4DF", "内部服务空间")]
    ):
        sh.rect(1245, 816 + 25 * i, 1261, 827 + 25 * i, col)
        sh.text(1274, 826 + 25 * i, name, 13, INK)
    sh.text(1245, 904, "不同底色区分诊疗组团", 12, MUTE)
    sh.text(
        1245,
        922,
        "紫色短线表示取药服务口" if a.get("interfaces") else "本题未指定独立取药服务口",
        12,
        MUTE,
    )
    sh.text(
        610,
        927,
        (
            "色块按空间归属着色，诊室按清单行编号。总图标出各入口的室外接近线。"
            if not page.path
            else "红线画至诊室，表内报告完整往返。蓝线和紫线均为单程。"
        ),
        13,
        MUTE,
        False,
        0.5,
    )
    footer(sh)


def failed(doc):
    sh = Sheet(doc)
    heading(
        sh,
        len(doc),
        "U07  /  U09",
        "未能发布的两块场地",
        "保留冻结后的首轮结果。以下只画输入边界、可建区、固定留空与外部入口锚点。",
    )
    for i, (key, label, reason) in enumerate(
        [
            ("U07", "弧形退界", "80 个组合均未通过初步场地筛选，无可精测候选。"),
            ("U09", "双庭院与三入口", "79 个组合被初筛淘汰。唯一精测案的患者接近线碰到第二块固定物。"),
        ]
    ):
        c = get(ROOT / "blind" / key / "input.json")
        x = 44 + 730 * i
        sc = site(sh, c, (x + 25, 220, 615, 555), big=True)
        sh.text(x, 177, key + "     /     " + label, 21, INK, True)
        count = sum(r["count"]["value"] for r in c["brief"]["rooms"])
        sh.text(x, 855, f"{count} 个任务书空间     /     0 张合格平面", 17, RED, True)
        sh.text(x, 884, reason, 15, INK)
        scale_bar(sh, x, 924, sc)
        north(sh, x + 646, 896)
    footer(sh)


def court_plates(doc, toc):
    new = [
        Plate(
            "courts/M",
            "M  C1",
            "环院实验  /  一厅服务两条支廊",
            "将普通诊室与初诊室分列在同一候诊厅的两条支廊上。入口到北侧全科需沿院绕行。",
        ),
        Plate(
            "courtyard/M",
            "M  C2",
            "环院实验  /  入口对准横廊",
            "同一任务，内院一分为二。普通往返最长缩短 39.05 m，仍长于第 20 页的标准版。",
        ),
        Plate(
            "courts/T",
            "T  C1",
            "环院实验  /  端部入口的代价",
            "端部入口使员工可避开候诊，但患者需要绕过长院。最远往返达到 182.18 m。",
        ),
        Plate(
            "courtyard/T",
            "T  C2",
            "环院实验  /  重新分配临廊位置",
            "重新布置两翼诊室，按入口位置增设横廊。最远往返降至 116.25 m，交通面积仍高。",
        ),
        Plate(
            "courtyard/L",
            "L  C2",
            "环院实验  /  集中后勤的长尽端",
            "服务轴集中于北侧，后勤入口距公共环廊过远。五个组团均在各自候诊厅处分流。",
        ),
        Plate(
            "courtyard/XL",
            "XL  C2",
            "环院实验  /  过大的中心庭院",
            "庭院切分后仍有超过 250 m 的普通往返。保留此图作为放弃单一大环组织的依据。",
        ),
        Plate(
            "shared-halls/L/plain",
            "L   H1",
            "公共候诊  /  五个科的初诊均与普通诊室分开",
            "候诊厅不指定科别。最西端的 D 厅同时服务妇儿初诊和全科普通诊室。全科初诊在东面的 E 厅。",
        ),
        Plate(
            "shared-halls/L/grouped",
            "L   H2",
            "公共候诊  /  保持各厅负荷，合并同科服务",
            "同一份清单，五个科分别在自己的厅候诊。最远普通往返少 7.74 m，交通占比从 32.3% 增到 36.0%。",
        ),
        Plate(
            "shared-halls/X/plain",
            "X   H1",
            "四科三厅  /  内科和妇儿分散候诊",
            "原三科增加皮肤科。西侧 A 厅服务妇儿初诊与内科普通诊室，另外两厅也都混合使用。",
        ),
        Plate(
            "shared-halls/X/grouped",
            "X   H2",
            "四科三厅  /  只保留一个共用厅",
            "西侧内科，北侧妇儿，东侧全科与皮肤科共用 C 厅。最远普通往返增加 4.54 m，中位数缩短 2.00 m。",
        ),
    ]
    for p in new:
        draw(doc, p)
        toc.append([1, p.code + "  " + p.name, len(doc)])


def assemble():
    from .details import EXTRA, room

    doc = pdf.open()
    toc = []
    for p in PAGES:
        print(p.code, flush=True)
        draw(doc, p)
        toc.append([1, p.code + "  " + p.name, len(doc)])
    failed(doc)
    toc.append([1, "U07 / U09  未发布的场地", len(doc)])
    for j, p in enumerate(EXTRA):
        print(p.code, flush=True)
        draw(doc, p)
        toc.append([1, p.code + "  " + p.name, len(doc)])
        if j == 1:
            room(doc, heading, footer)
            toc.append([1, "全科诊室与候诊入口详图", len(doc)])
    failed_pair(doc)
    toc.append([1, "V04 / V07  分流试验未通过的场地", len(doc)])
    court_plates(doc, toc)
    doc.set_toc(toc)
    doc.set_metadata({"title": "MediPlan  |  Layout07 B–F 医院首层空间研究", "author": "MediPlan"})
    doc.subset_fonts()
    dest = DOC / "Layout07BF.pdf"
    doc.save(dest, deflate=True, garbage=4)
    doc.close()
    with pdf.open(dest) as d:
        assert len(d) == len(toc)
        for i, p in enumerate(d):
            text = p.get_text()
            assert "MEDIPLAN" in text and len(text) > 200 and "\ufffd" not in text
            assert all(
                0 <= z[0] < z[2] <= 1500.01 and 0 <= z[1] < z[3] <= 1000.01 for z in p.get_text("words")
            )
    print(dest)


def failed_pair(doc):
    sh = Sheet(doc)
    heading(
        sh,
        len(doc),
        "V04  /  V07",
        "分流原型的适用边界",
        "两块地均未产出分流原型。标准版在 V07 通过，在 V04 同样失败。下图只表示输入。",
    )
    for j, (label, title, note) in enumerate(
        [
            ("V04", "两块固定留空", "两种方法均未找到满足退界和固定物约束的组合。"),
            ("V07", "十一组团与缺角边界", "20 案未落位，12 案的端部房间无法为医护口保留足够开门长度。"),
        ]
    ):
        x = 44 + 730 * j
        case = get(ROOT / "paired" / "inputs.json")[label]
        sc = site(sh, case, (x + 25, 220, 615, 555), big=True)
        sh.text(x, 177, label + "     /     " + title, 21, INK, True)
        sh.text(x, 855, note, 15, INK)
        scale_bar(sh, x, 924, sc)
        north(sh, x + 646, 896)
    footer(sh)


if __name__ == "__main__":
    assemble()
