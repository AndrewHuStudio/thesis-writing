"""Publish the reviewed selections and a separate controlled comparison as a vector atlas."""

from pathlib import Path
import json
import sys

from reportlab.pdfgen.canvas import Canvas

from .atlas import bar, read
from .collection import record
from .draw import W, H, INK, DIM, TEAL, WHITE, RED, GOLD
from .plates import floor, page, note, diagram, stats
from .run import DATA, frozen
from .unit_review import PREVIOUS
from .unit_plates import RULE, fact, table, composition, crop, local, routes, waiting, department


def load(size, batch):
    q = record(size, batch)
    r = json.loads((DATA / batch / (size + ".units.json")).read_bytes())
    if q["review"]["replay"] != r["geometry"]:
        raise ValueError("diagnostics do not match")
    q["audit"] = r
    return q


def sizes(c, n, pair):
    p = page(
        c,
        n,
        "L    /    尺度辨析",
        "45 间诊室的总超配从 205.08 降到 45.66 平方米",
        "两版的诊室净面积目标均为 1,040 ㎡",
    )
    rows = [
        [
            "类型",
            "房间数",
            "常见面宽 × 进深  m",
            "重复数",
            "净面积平均绝对偏差",
            "长宽比中位数",
            "样本楼栋中位数",
        ]
    ]
    for k, label in [
        ("consultation", "诊室"),
        ("hall", "候诊与等候"),
        ("imaging", "影像机房"),
        ("service_work_area", "控制与工作区"),
        ("treatment", "治疗处置"),
        ("observation", "观察"),
        ("pharmacy", "药房与调剂"),
        ("resuscitation", "抢救"),
        ("staff_support", "医护辅助"),
    ]:
        t = pair[1]["audit"]["rooms"][k]
        (w, h), count = t["common"]
        rows.append(
            [
                label,
                t["n"],
                f"{w:.1f} × {h:.1f}",
                count,
                f"{t['mape']:.2f}%",
                f"{t['ratio']:.2f}",
                f"{t['reference']:.2f}",
            ]
        )
    table(p, 76, 1365, 2232, rows, [17, 10, 19, 10, 17, 13, 15], 71)
    for i, q in enumerate(pair):
        x = 76 + 1148 * i
        p.text(x, 590, ("V2   /   L3", "V2.1   /   L")[i] + "       全部功能房间的进深分布", 26, TEAL, True)
        left = x
        for index, (depth, num) in enumerate(q["audit"]["overall"]["depths"]):
            width = 1040 * num / 290
            p.rect(
                left, 466, width - 1, 69, [TEAL, "#559b96", "#8abdb5", INK, "#ceb17a", "#74859c"][index % 6]
            )
            if width > 68:
                p.text(
                    left + width / 2, 500, f"{depth:g} m", 19, WHITE if index % 6 != 2 else INK, True, "mid"
                )
            left += width
        (major, count) = q["audit"]["overall"]["depths"][0]
        p.text(
            x,
            412,
            f"最常见进深 {major:.1f} m  共 {count} 间    /    诊室轴线长宽比大于 2 的有 {q['audit']['overall']['elongated']} 间",
            22,
            DIM,
        )
    fact(
        p,
        76,
        313,
        "样本只用于比例偏好",
        "训练集 15 栋贡献 274 间标注诊室。每栋先算中位数，再取楼栋间上四分位数 1.729 作为软目标。未将像素换算为米。",
        1060,
    )
    fact(
        p,
        1224,
        313,
        "诊室改善后仍有重复",
        "34 间诊室仍为 5.7 m 进深。表内按同一派生分类统计，列出出现次数最多的轴线尺寸。面积偏差按逐间净面积相对目标的绝对值取平均。",
        1060,
    )
    c.showPage()


def audit(c, n, runs):
    p = page(
        c,
        n,
        "L  M  S    /    建筑边界与接入",
        "小错台减少，外墙连续性仍要结合庭院与凹隙判断",
        "外周长沿轴线计，不含封闭内院边界",
    )
    rows = [
        ["版本", "外周长 m", "小错台 m", "疑似凹隙 ㎡", "未分配孔洞", "离墙柱 / 总柱", "门柱冲突", "廊内柱"]
    ]
    for k, pair in runs.items():
        for j, q in enumerate(pair):
            a = q["audit"]
            e = a["faces"]
            col = e["columns"]
            steps = "、".join(f"{z:.1f}" for x, y, z in e["steps"]) or "无"
            rows.append(
                [
                    k + ("   V2.1" if j else "   V2"),
                    e["outer"],
                    steps,
                    f"{e['voids']:.1f}",
                    e["holes"],
                    f"{col['free_posts']} / {col['count']}",
                    len(col["door_hits"]),
                    a["posts"],
                ]
            )
    table(p, 76, 1370, 2232, rows, [10, 11, 20, 14, 13, 14, 10, 9], 74, 22)
    fact(
        p,
        76,
        826,
        "疑似小错台的读法",
        "沿外轮廓寻找同向平行、各长至少 2 m 的相邻墙段，标出 0 至 2 m 之间的横向错位。该尺度仅为诊断阈值。L 的两处标记已在第 4 页圈出。",
        1050,
    )
    fact(
        p,
        1220,
        826,
        "内院以外仍有凹隙",
        "L 预留五处庭院。闭合检查另发现 174.5 ㎡ 疑似凹隙，在第 1 页单独着红色。M 多出 1.3 m 错台。柱距只参与软协调，离墙柱按柱心距轴墙超过 0.18 m 统计。",
        1080,
    )
    rows = [["本轮", "医护与公众", "供应与公众", "污物与公众", "直连门", "服务窗", "首达"]]
    for k, (_, q) in runs.items():
        a = q["audit"]
        shared = a["paths"]["shared_with_public"]
        rows.append(
            [
                k,
                *[shared[r] for r in ("staff", "logistics", "waste")],
                a["overall"]["doors"]["direct"],
                a["overall"]["doors"]["window"],
                stats(q)[6],
            ]
        )
    table(p, 76, 550, 2232, rows, [12, 17, 17, 17, 12, 12, 12], 73)
    p.text(
        76,
        217,
        "共享数只统计两类冻结行程都走过的厅廊单元。计数随空间切分变化，不能据此判断同时交叉。窗口为患者停靠点，工作门另计。",
        22,
        DIM,
    )
    p.text(
        76,
        151,
        "M 的污物入口实际先到妇科廊。医护与公众仍共享路径。角色权限仅验证可达及禁入，尚未实现洁污分流，不能据此判断医疗流程合格。",
        23,
        RED,
        True,
    )
    c.showPage()


def feedback(c, n, q):
    p = page(
        c,
        n,
        "M    /    四智能体联合运行",
        "从两翼超宽到六带贴建",
        "同一项目    /    两版组织、五次试排，选定第 5 次的候选 1",
    )
    history = q["review"]["history"]
    p.text(76, 1385, "01    Analyst 核对服务容量", 29, TEAL, True)
    note(
        p,
        76,
        1318,
        "保留 88 间房与 2,564 ㎡ 目标净面积。核对六工位取药与 28 座取药等候，确认两处挂号收费和取药的服务类型。",
        1000,
        24,
        INK,
    )
    p.text(76, 1160, "02    第一版组织无法落地", 29, TEAL, True)
    p.text(76, 1099, "首轮各带最小面宽估计    /    可用上限约 74 m", 22, DIM)
    for i, length in enumerate([80.2, 42, 39.2, 29.3, 22.8]):
        y = 1017 - 67 * i
        p.text(78, y, f"带 {i+1}", 21, DIM)
        p.rect(164, y - 18, length * 9.4, 36, RED if i == 0 else TEAL)
        p.text(183 + length * 9.4, y, f"{length:.1f} m", 20, INK)
    p.path([(860, 708), (860, 1060)], GOLD, 2, dash=[8, 4])
    p.text(76, 658, "四次试排均无解。第 4 次首带下界仍为 75.3 m。", 23, RED, True)
    p.text(1210, 1385, "03    Topology 撤翼，Layout 重算", 29, TEAL, True)
    diagram(c, q, (1220, 827, 1040, 484), "zones")
    note(
        p,
        1210,
        746,
        "首带仍含 A、C、D。实图撤去外伸翼，将 E、B 分列末两带。第二版组织按紧凑与面积优先两组控制量求解，均通过几何复核。",
        1070,
        23,
        INK,
    )
    rows = [["04    Lead 比选", "参考进深 m", "深处房间", "诊室总超配", "室内均程 m", "选择"]]
    for t in history[-1]["feedback"]:
        rows.append(
            [
                t["control"]["balance"],
                t["control"]["depth"],
                t["deep"],
                f"{t['clinic_extra_pct']:.2f}%",
                t["mean"],
                "选定" if t["candidate"] == q["info"]["selected"]["candidate"] else "保留对照",
            ]
        )
    table(p, 76, 531, 2232, rows, [23, 15, 15, 16, 17, 14], 78)
    p.text(
        76,
        245,
        "选定方案少 3 间深处房间，诊室总超配少 0.87 个百分点，代价是室内均程增加约 18 m。污物入口首达和辅助房面积仍待处理。",
        23,
        TEAL,
        True,
    )
    p.text(
        76,
        170,
        "复核以实际组织和门表为准。Topology 的说明曾称 C、D 已移出首带，交付数据仍保留这两个单元。图上只展示已通过验证的几何。",
        22,
        DIM,
    )
    c.showPage()


def ablation(c, n):
    p = page(
        c,
        n,
        "M    /    离线消融",
        "仅改类型标签，两组几何结果都没有变化",
        "同一任务书、五带意图和柱距   /   6 组 × 2 档进深",
    )
    data = json.loads((DATA / "unit21d/ablation.json").read_bytes())
    results = data["rows"]
    rows = [["改动", "诊室超配", "全部房间偏差", "均程 m", "诊室超配", "全部房间偏差", "均程 m"]]
    for i, name in enumerate(
        [
            "A    原求解",
            "B    只改类型",
            "C    新求解，统一比例",
            "D    加类型比例与权重",
            "E    加工作门、侧廊及服务窗",
            "F    加端墙和柱距协调",
        ]
    ):
        r = [name]
        for t in (results[i], results[6 + i]):
            if t["errors"]:
                raise ValueError("unsolved comparison")
            r.extend([f"{t['metrics']['extra']:.2f}%", f"{t['metrics']['mape']:.2f}%", f"{t['mean']:.2f}"])
        rows.append(r)
    p.text(1070, 1373, "控制进深    6.4 m", 26, TEAL, True, "mid")
    p.text(1860, 1373, "控制进深    6.2 m", 26, TEAL, True, "mid")
    table(p, 76, 1274, 2232, rows, [30, 11, 14, 10, 11, 14, 10], 91)
    fact(
        p,
        76,
        603,
        "对照边界",
        "固定中型任务书、五带组织、柱距与种子。每组都重算几何、门位及行程。A 与 B 继续使用原算法，C 至 F 使用同一个增强求解器。",
        660,
    )
    fact(
        p,
        850,
        603,
        "两档结果并不一致",
        "C 到 D 在 6.4 m 档的诊室偏差下降 2.37 个百分点，6.2 m 档却上升 0.57 个百分点。两档全部房间的平均绝对偏差均下降。",
        665,
    )
    fact(
        p,
        1620,
        603,
        "连接有代价",
        "E 同时加入候诊居中、影像侧廊、工作联系与窗口。相较 D，均程增加约 15 至 17 m。F 对均程的改善小于 0.4 m。",
        680,
    )
    p.path([(76, 319), (2308, 319)], RULE, 1)
    p.text(
        76,
        243,
        "行程任务和停靠编号保持不变。窗口改变患者实际停靠点，D 到 E 的距离变化同时受到路径、接口及排布影响。",
        23,
        TEAL,
        True,
    )
    p.text(
        76,
        166,
        "全部房间偏差取各房间净面积相对目标偏差的绝对值平均。诊室超配按总净面积与总目标计算。十二次均通过当前几何检查。",
        22,
        DIM,
    )
    c.showPage()


def proto(c, n):
    p = page(
        c,
        n,
        "M    /    离线原型",
        "短侧廊让工作间可以布置在第二排",
        "仅验证几何表达能力    /    不计入正式选案或 A 至 F 消融",
    )
    q = json.loads((DATA / "unit21d/prototype.json").read_bytes())
    if q["project"] != frozen("M") or len(q["lengths"]) != len(q["project"]["trips"]):
        raise ValueError("wrong prototype")
    for j, (a, b, title) in enumerate(
        [("B07", "B08", "内科处置与工作间"), ("G02", "G03", "CT 机房与控制室")]
    ):
        x = 76 + j * 1148
        p.text(x, 1392, title, 31, TEAL, True)
        spur = q["plan"]["access"][a]
        keys = [a, b, spur]
        frame = (x, 628, 1075, 650)
        span = tuple(v + 4 for v in crop(c, q, keys, None))
        m = crop(c, q, keys, frame, span)
        bar(p, m.scale, x, 565)
        p.text(
            x, 459, f"{a}    {q['clear'][a]:.1f} ㎡      /      {b}    {q['clear'][b]:.1f} ㎡", 27, INK, True
        )
        p.text(x, 382, "蓝线为医护直连门，两间房各有独立的侧廊门。", 22, DIM)
    p.path([(76, 315), (2308, 315)], RULE, 1)
    p.text(
        76,
        240,
        "在同一冻结任务书下人为指定两对前后关系。工具搜索分割位置、共用面宽和侧廊位置，复核门柱冲突、净面积与 15 条行程。",
        23,
        TEAL,
        True,
    )
    p.text(
        76,
        168,
        "当前每条短侧廊只支持一对房间。该验证未处理多机共用控制室、设备运输、受控缓冲、独立医护后廊及设备防护要求。",
        22,
        DIM,
    )
    c.showPage()


def results(c, n, runs):
    p = page(
        c,
        n,
        "L  M  S    /    结果与限制",
        "房间尺度和工作联系改善，入口与总行程仍有退步",
        "四角色真实联合运行    /    事后独立复核",
    )
    rows = [
        ["场地", "02 均程 m", "03 均程 m", "本轮均程 m", "诊室总超配", "全房间平均偏差", "入口首达", "行程"]
    ]
    for k, pair in runs.items():
        original = read(k, "frontage")
        a, b = pair
        old, new = [q["audit"]["overall"] for q in pair]
        rows.append(
            [
                k,
                original["info"]["mean"],
                a["info"]["mean"],
                b["info"]["mean"],
                f"{old['extra']:.2f}% → {new['extra']:.2f}%",
                f"{old['mape']:.2f}% → {new['mape']:.2f}%",
                stats(a)[6] + " → " + stats(b)[6],
                f"{len(b['walks'])} / {len(b['project']['trips'])}",
            ]
        )
    table(p, 76, 1350, 2232, rows, [9, 12, 12, 13, 19, 20, 14, 9], 93)
    fact(
        p,
        76,
        933,
        "L    大型综合医院",
        "选择有五庭和五个独立交通环的运行，展示外墙界面与急救取舍。不同组织的单次结果不能分解出某个算法的独立贡献。",
        675,
    )
    fact(
        p,
        845,
        933,
        "M    中型医疗建筑",
        "CT 至控制室从 13.30 m 降至 8.15 m。内科候诊至首诊室从 12.80 m 降至 9.29 m。全房间面积偏差上升。",
        680,
    )
    fact(
        p,
        1610,
        933,
        "S    小型社区医疗建筑",
        "前四版组织未通过试排。第五版将九个服务单元合并到两条贴建带中，维持两处窗口与两樘工作门，保留 95.44 m 的候选。",
        690,
    )
    p.path([(76, 635), (2308, 635)], RULE, 1)
    rows = [["研究批次", "Analyst", "Topology", "Layout", "Lead", "组织版本数", "试排版本数", "选案"]]
    for k, (_, q) in runs.items():
        calls = q["info"]["model_requests"]
        r = q["review"]["revision"]
        s = q["info"]["selected"]
        rows.append(
            [
                k + "    " + q["info"]["batch"],
                *[calls[t] for t in ("analyst", "topology", "layout", "lead")],
                r["ground_organization"],
                r["ground_study"],
                f"{s['study_revision']}.{s['candidate']}",
            ]
        )
    table(p, 76, 551, 2232, rows, [16, 10, 12, 10, 10, 14, 14, 10], 70)
    p.text(
        76,
        220,
        "上表以模型请求数记四个角色的实际参与。选案编号为试排版本和候选序号。未启用 Reviewer。所有入册平面均由 Lead 选定，未手工修图。",
        21,
        DIM,
    )
    p.text(
        76,
        151,
        "下一步应使抢救、急诊 CT、病床梯的实走分段及污物入口成为改构依据，并让多房二维单元与公共交通同时参与求解。",
        23,
        TEAL,
        True,
    )
    c.showPage()


def build(path):
    cases = {
        "L": ("unit21d", "大型综合医院"),
        "M": ("unit21e", "中型医疗建筑"),
        "S": ("unit21c", "小型社区医疗建筑"),
    }
    runs = {k: (load(k, PREVIOUS[k]), load(k, batch)) for k, (batch, _) in cases.items()}
    c = Canvas(str(path), pagesize=(W, H), pageCompression=1, invariant=1)
    c.unit_book = True
    c.edition = "MediPlan V2.1     /     2026.12.22"
    c.setTitle("MediPlan V2.1    医疗空间设计条件与几何生成")
    c.setAuthor("MediPlan")

    def mark(title):
        n = c.getPageNumber()
        c.bookmarkPage(str(n))
        c.addOutlineEntry(title, str(n))
        return n

    for k, (_, title) in cases.items():
        floor(c, mark(k + "  " + title), k, title, runs[k][1])
    for k, pair in runs.items():
        composition(c, mark(k + "  组织与轮廓"), k, pair)
    l = runs["L"]
    local(
        c,
        mark("内科局部"),
        l,
        "B",
        "内科诊室缩短进深，候诊面仍然偏长",
        ("内科候诊至诊室 1    /    12.99 m", "内科候诊至诊室 1    /    14.75 m"),
        ["B01", "B02", "B12", "B15"],
        (
            "L3 中 45 间诊室均为 3.5 × 8.6 m，处置与医护工作间也沿同一走廊布置。面积目标不同，进深却由整带共同决定。",
            "面宽和进深随功能条件调整。候诊 B01 仍沿走廊拉长，21 m 左右的长边与多间诊室相对，首间诊室的实际访问距离略有上升。",
        ),
    )
    local(
        c,
        mark("影像局部"),
        l,
        "G",
        "CT 与控制室之间形成工作门",
        ("CT 机房 1 至控制 1    /    20.01 m", "CT 机房 1 至控制 1    /    7.40 m"),
        ["G02", "G05", "G03", "G06"],
        (
            "G02 与 G05 分别开向科室走廊。医护须通过两樘走廊门，房间相邻程度不能直接代表可达距离。",
            "G02 与 G05 共墙，工作门限医护通行。其余机房没有自动复制这条关系，另两台 CT 的控制联系仍待逐台安排。",
        ),
    )
    local(
        c,
        mark("药事局部"),
        l,
        "J",
        "取药窗口成立，调剂与取药之间仍需绕行",
        ("取药等候至取药    /    11.88 m", "取药等候至窗口    /    29.29 m"),
        ["J01", "J02", "J03", "J05"],
        (
            "患者原先按公共门进入 J02 的房内停靠点。调剂 1 到取药间的医护路径为 19.80 m。所有房间都依赖科室走廊。",
            "J02 有独立工作门和公众窗口。J03 与 J04 两间调剂室相通，但 J03 到 J02 仍走 29.52 m。给两间调剂室开门未解决完整配药流程。",
        ),
    )
    routes(c, mark("急救与转运"), l)
    sizes(c, mark("面积与尺度"), l)
    audit(c, mark("边界与权限"), runs)
    waiting(c, mark("候诊容量与服务界面"), runs)
    department(c, mark("五间诊室逐门补测"), runs["M"])
    feedback(c, mark("从失败到交付"), runs["M"][1])
    ablation(c, mark("受控消融"))
    proto(c, mark("二维单元离线原型"))
    results(c, mark("综合判断"), runs)
    c.save()


if __name__ == "__main__":
    build(Path(sys.argv[1]))
