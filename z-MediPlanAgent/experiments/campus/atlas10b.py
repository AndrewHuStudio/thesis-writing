"""10B evidence. Complete geometries only on accepted pages."""

from .plates10b import Pen, load, view, W, ROOT, ink, grey, teal, brown
from .audit10b import assess, probe
from .plans10 import names, court
from io import BytesIO
import pymupdf, json, sys

A = load("admission")["runs"]
audit = load("local-audit")
A["dockE"] = dict(plan=audit["dock"])
from .audit10 import footprint

t = load("hallR")
z = t["result"]["plan"]
ck = t["result"]["check"]
A["hallR"] = dict(
    plan=footprint(t, z["boxes"])
    | dict(
        gross=ck["footprint"],
        legs=list(ck["legs"]),
        public_net=sum(ck["areas"][k] for k in t["concept"]["hierarchy"]),
        posts=ck["posts"],
        plan_id=ck["plan_id"],
    )
)
T = {k: load(k) for k in A}
buf = BytesIO()
q = Pen(buf, 1520, 1050)
q.c.setTitle("MediPlan 10B | 同题整层搜索、庭廊与西入口")


def start(tag, title, note):
    q.text(45, 48, "MEDIPLAN  /  10B     •     LAYOUT         " + tag, 19, teal, True)
    q.text(
        1475,
        48,
        "中型门诊     ·     86 间     /     离线机制试验         " + str(q.c.getPageNumber()).zfill(2),
        18,
        grey,
        False,
        500,
        2,
    )
    q.text(45, 109, title, 39, ink, True, 1430)
    q.text(45, 151, note, 21, grey, False, 1430)
    q.line(45, 176, 1475, 176, teal, 2)


def end(note="研究者指定关系，求解器生成坐标。未调用模型，未正式选案，未评定医疗合规。"):
    q.line(45, 987, 1475, 987, "#C5D6D8")
    q.text(45, 1021, note, 16, grey, False, 1410)
    q.c.showPage()


def lines(x, y, rows, width=420, size=19, dy=33):
    for n, s in enumerate(rows):
        bold = s.startswith("+")
        q.text(x, y + dy * n, s.lstrip("+"), size + 2 * bold, teal if bold else ink, bold, width)


def full(k, name, comment):
    t = T[k]
    r = t["result"]
    z = r["plan"]
    a = A[k]["plan"]
    l, b, u, v = a["bounds"]
    start("房间级平面  /  " + k, name, comment)
    q.plan(t, 34, 200, 1064, 758, True, True)
    q.rect(1110, 204, 363, 742, "#F3F7F6")
    q.graph(t, 1123, 229, 333, 162)
    spans = a["spans"]
    q.text(1134, 437, "公共空间轴线尺寸    /    米", 19, teal, True)
    for j, key in enumerate(t["concept"]["hierarchy"]):
        x, y = spans[key]
        q.text(1135, 471 + j * 30, names[key], 18)
        q.text(1443, 471 + j * 30, f"{x:.1f} × {y:.1f}", 18, ink, True, 164, 2)
    lines(
        1135,
        675,
        [
            f"+楼面 {a['gross']:.1f} ㎡    ·    {len(a['legs'])} 项行程",
            f"公共节点净面积 {a['public_net']:.1f} ㎡",
            f"整层外包 {u-l:.1f} × {v-b:.1f} 米",
            f"柱 {a['posts']['count']} 根，最大实跨 {a['posts']['max_bay']:.1f} 米",
            f"平面指纹  {a['plan_id'][:16]}",
            "患者通口蓝色，其他通口紫色。",
            "服务窗口金色，室外接口砖红色。",
            "房间标注为编号和净面积。",
        ],
        318,
        16,
        31,
    )
    end(
        "青绿为患者公共节点，紫色为后台主干，黄色为候诊，浅蓝为门诊，蓝绿为医技，粉色为护理，藕色为药事。深色方点为柱。"
    )


def compare(a, b, title, subtitle, descriptions):
    start("同题比较", title, subtitle)
    for i, (k, turn, label) in enumerate([a, b]):
        X = 44 + i * 724
        item, full, status = view(T[k], turn)
        q.text(X, 222, k + "    " + label, 23, ink, True, 420)
        q.text(X + 672, 222, status, 17, teal if full else brown, True, 230, 2)
        q.graph(item, X + 132, 232, 418, 152)
        q.plan(item, X, 391, 686, 412, full)
        lines(X, 849, descriptions[i], 680, 18, 34)
    end(
        "未通过的候选仅展示当次试排。坐标与公共图均读取求解记录。标注的房间级成果通过实门、柱网、场地和围合复核。"
    )


def page_probe():
    start(
        "诊断",
        "同一组局部候选，为何出现两种结果",
        "对比上轮中型 03b 可行证据与 07b 北置失败证据，再从空坐标独立求解。历史坐标仅供独立核验。",
    )
    for i, (k, label, info) in enumerate(
        [
            ("01a", "直接加入全部形体条件", ["第三次试排留两处内缝。", "末次冻结 19 个单元，换位受限。"]),
            ("01b", "先按公共与组团接口生成", ["第三次通过相对方位筛选。", "墙线修复后无法完成支撑检查。"]),
            ("02a", "延后修复阶段的分区检查", ["仍用完整意图做独立复核。", "北置方案从空坐标通过。"]),
        ]
    ):
        x = 40 + i * 485
        e = T[k]["result"]["search"]["events"][2]
        q.text(x, 224, k + "   " + label, 21, teal, True, 455)
        item, ok, status = view(T[k], None if i == 2 else 2)
        q.plan(item, x, 244, 458, 398, ok)
        lines(x, 676, ["+" + status, *info], 454, 18, 33)
    lines(
        47,
        828,
        [
            "+只改变搜索策略，验收条件相同",
            "归一化平移、旋转和镜像后，第三次选中的 15 份局部几何全部一致。01a 有 7 个组团的朝向与已知可行试排不同。",
            "01b 与 02a 初始拼合相同。整个过程保留临床图、跨距、场地、来向与实体留院。修复候选必须通过原始意图与全部硬检查。",
            "北置的结果指纹等于原案。它证明搜索能找回原先漏掉的解，对形制多样性没有提供新证据。",
        ],
        1421,
        18,
        36,
    )
    end("图示取 01a、01b 第三次未通过试排和 02a 最终复核平面。未通过的试排没有最终门表。")


def paths():
    k = "04a"
    t = T[k]
    r = t["result"]
    z = r["plan"]
    v = A[k]["plan"]
    start(
        "实际行走",
        "入口与分诊之间有两条可通路径",
        "只采用带患者通行权限的真实开口。直达与绕院均接入分诊，之后共用同一医技段。",
    )
    boxes = z["boxes"]
    pub = t["concept"]["hierarchy"]
    left = min(boxes[u][0] for u in pub)
    right = max(boxes[u][2] for u in pub)
    bottom = min(boxes[u][1] for u in pub)
    top = max(boxes[u][3] for u in pub)
    scale = min(820 / (right - left), 674 / (top - bottom))

    def point(x, y):
        return 478 + (x - (left + right) / 2) * scale, 562 - (y - (bottom + top) / 2) * scale

    def region(b, col):
        x, y, u, h = b
        q.rect(*point(x, h), (u - x) * scale, (h - y) * scale, col, ink, 1)

    y = court(t, boxes)
    region(y.bounds, "#DBEFC9")
    a, b, c, d = y.bounds
    q.text(*point((a + c) / 2, (b + d) / 2), "室外院心", 17, teal, True, (c - a) * scale - 4, 1)
    for u in pub:
        z0 = boxes[u]
        region(z0, "#D4E9E7")
        a, b, c, d = z0
        q.text(*point((a + c) / 2, (b + d) / 2), names[u], 16, ink, True, (c - a) * scale - 4, 1)
    openings = []
    for door in z["doors"]:
        if "patient" not in door["roles"]:
            continue
        x, h = door["a"], door["b"]
        if x not in pub and h not in pub:
            continue
        a, b = point(*door["point"])
        width = door["width"] * scale / 2
        dx = width * door["axis"]
        dy = width * (1 - door["axis"])
        if x in pub and h in pub:
            openings.append([x, h])
            col = brown
        else:
            col = "#3577AC"
        q.line(a - dx, b - dy, a + dx, b + dy, col, 4)
    a, b, c, d = y.bounds
    lines(
        949,
        245,
        [
            "+室外留院",
            f"{c-a:.1f} × {d-b:.1f} 米，轴线内 {y.area:.2f} ㎡。",
            "四边由主厅、分诊、联廊和院廊连续围合。",
            "院心不计作室内交通，不设置穿院捷径。",
            "",
            "+两条路径的起讫",
            "直达   到达厅 → 分诊 → 医技",
            "绕院   到达厅 → 院廊 → 联廊 → 分诊 → 医技",
            "两条路径共享末段，不能视作两套独立疏散。",
            "",
            "+读图",
            "红色为实测公共开口，蓝色为其余患者接口。",
            "只画公共节点和院心，周边房间见整层图。",
            "审计另做两个反例，移除一条环路开口，",
            "或删除院界声明，检查器均拒绝。",
        ],
        501,
        18,
        39,
    )
    end("两条患者路径按门表和角色权限重建。院廊可作导向与等候分流的空间储备，采光、舒适性和人流密度未模拟。")


def logpage():
    start(
        "从空坐标复算",
        "固定输入与预算，分开看候选和最终平面",
        "同一 86 间任务、四类来向、9 项行程。原分组变体与 Frequency 指纹固定，参考柱跨 8 米，本层 1500 至 2500 ㎡。",
    )

    def row(y, data, col=ink, b=False):
        X = [50, 168, 558, 765, 1039, 1240, 1491]
        for j, v in enumerate(data):
            q.text(X[j], y, v, 18, col, b, X[j + 1] - X[j] - 18)

    row(241, ["试验", "本次策略", "试排状态", "楼面或终止点", "实测秒数", "平面指纹"], teal, True)
    labels = {
        "01a": "北置原入口",
        "01b": "仅候选延后筛选",
        "02a": "候选与墙线修复延后筛选",
        "02b": "庭院库存与断面",
        "03n": "北置独立复算",
        "03s": "南置回归",
        "04a": "庭廊联动修复",
        "04b": "庭廊独立复算",
    }
    for j, k in enumerate(labels):
        t = T[k]
        a = A[k]
        s = a.get("plan")
        marks = {"UNKNOWN": "?", "INFEASIBLE": "×", "OPTIMAL": "●", "FEASIBLE": "●"}
        seq = "  ".join(marks.get(e["status"], "-") for e in a["passes"])
        if j % 2 == 0:
            q.rect(46, 258 + 63 * j, 1423, 55, "#F1F6F5")
        row(
            293 + 63 * j,
            [
                k,
                labels[k],
                seq,
                f"{s['gross']:.3f} ㎡" if s else "预算内未通过",
                str(t["seconds"]),
                s["plan_id"][:16] if s else "无",
            ],
            ink if s else brown,
        )
    lines(
        51,
        809,
        [
            "● 求得试排矩形    × 当前组合不可行    ? 限时未知。仅最后一列有指纹的结果通过整层复核。",
            "种子 1。组团和每次拼合各 4 个确定性时间单位，局部 0.32，最多 5 次拼合。预算没有增加，墙钟秒数会随本机负载变化。",
            "直接调用 layout_engine.joint_search.solve。前轮原始证据与本轮脚本分离。冷启动读取冻结输入，独立复算进程另设旧图和项目库读取保护。",
        ],
        1407,
        19,
        40,
    )
    q.text(
        51,
        948,
        f"另以终版从零复算 03s，耗时 {load('southRepeat')['seconds']:.1f} 秒。完整 plan 与南置原解逐项相同。",
        18,
        teal,
        True,
        1380,
    )
    end()


def entrance():
    from .plans10 import fmt

    start(
        "西侧主入口  /  同尺度放大",
        "西门前移 8.5 米，厅内向北、东、南分配",
        "红色标记为 3 米主门，蓝色为患者开口，深色小方点为柱。北向朝上，公众由西侧进入。",
    )
    for j, k in enumerate(("03n", "hallR")):
        t = T[k]
        z = t["result"]["plan"]
        l = 47 + j * 730
        q.text(l, 220, ("03n    原门位在两翼之间", "hallR    入口翼共同调整")[j], 23, ink, True)
        q.text(l + 680, 220, ("净 103.1 ㎡", "合计净 137.8 ㎡")[j], 20, teal, True, 230, 2)
        sc = 18.1

        def pt(x, y):
            return (l + sc * (x - 39.2), 243 + sc * (57.8 - y))

        q.c.saveState()
        pp = q.c.beginPath()
        pp.rect(l, q.h - 837, 685, 595)
        q.c.clipPath(pp, stroke=0)
        q.rect(l, 242, 685, 595, "#F1F5F5")
        if not j:
            v = T["hallR"]["result"]["trace"]["site"]["strip"]
            q.rect(*pt(v[0], v[3]), sc * (v[2] - v[0]), sc * (v[3] - v[1]), "#F8DFC9")
            q.text(*pt(50.35, 43.5), "原凹口", 18, brown, True, 124, 1)
            q.text(*pt(50.35, 42.2), "63.2 ㎡", 16, brown, False, 123, 1)
        for u, (a, b, c, d) in z["boxes"].items():
            txt, col = fmt(t, u)
            x, y = pt(a, d)
            w, h = (c - a) * sc, (d - b) * sc
            q.rect(x, y, w, h, col, ink, 1.4)
            if y + h / 2 < 263 or y + h / 2 > 820 or x + w / 2 > l + 672:
                continue
            q.text(
                x + w / 2,
                y + h / 2 + 5,
                txt,
                20 if u in names else 16,
                ink,
                u in names or u == "PUB05",
                max(1, min(w - 6, 2 * (l + 684 - x - w / 2))),
                1,
            )
        for x, y in z["columns"]:
            a, b = pt(x, y)
            q.rect(a - 3, b - 3, 6, 6, ink)
        for e in z["doors"]:
            x, y = pt(*e["point"])
            s = e["width"] * sc / 2
            dx, dy = s * e["axis"], s * (1 - e["axis"])
            for col, width in [
                ("#FFFFFF", 7),
                (
                    (
                        brown
                        if e["kind"] == "interface"
                        else (
                            "#AD7223"
                            if e["kind"] == "window"
                            else "#0063AF" if "patient" in e["roles"] else "#684E82"
                        )
                    ),
                    4,
                ),
            ]:
                q.line(x - dx, y - dy, x + dx, y + dy, col, width)
            if e["b"] == "@main":
                q.line(x - 11, y - 5, x - 3, y, brown, 2)
                q.line(x - 11, y + 5, x - 3, y, brown, 2)
                q.text(x - 16, y + 5, "西侧主门", 16, brown, True, 96, 2)
        q.c.restoreState()
    lines(
        49,
        881,
        [
            "+原门位 (54.4, 45.2)",
            "原厅轴线 5.0 × 21.7 米，抵达后沿窄边分流。",
            "入口凹口没有指定的前场或留院用途。",
        ],
        680,
        18,
        36,
    )
    lines(
        778,
        881,
        [
            "+新门位 (45.9, 44.2)",
            "主段 13.5 × 5.8 米，北接综合候诊，东接分诊。",
            "南向 3 米开口通往候梯厅及药事，分配段宽 4.9 米。",
        ],
        680,
        18,
        36,
    )
    end(
        "厅与两翼共同利用凹区，南翼轴线仍有 0.1 米错位。图为局部截取，新厅只适用于明确释放的凹区。原有入口前场与庭院需单独保留。"
    )


compare(
    ("03s", None, "南置外科 · 公共树"),
    ("04a", None, "南置外科 · 四边庭廊"),
    "同一份 86 间房表，生成两种公共组织",
    "同一场地、外科方位、四类来向和功能分组。两种研究意图均通过 Layout 求解，庭廊从空坐标独立复算两次。",
    [
        [
            "+直接分配",
            "由西侧到达厅接入分诊，再转向医技，药事在厅侧。",
            "患者公共节点净面积 306.9 ㎡。外科与内科共享分诊。",
        ],
        [
            "+环绕室外院心",
            "绕院支路在分诊汇合，院两侧有独立的室内路径。",
            "患者公共节点净面积 418.8 ㎡。东南端凸出，见第 4 页。",
        ],
    ],
)
full(
    "04a",
    "庭廊整层  /  从空坐标拼合 86 间",
    "院西为到达厅，南侧分诊承接门诊，院廊与联廊围成另两边。保留东南收运外挑，供下一步邻域试验对照。",
)
paths()
compare(
    ("04a", None, "整层初解"),
    ("dockE", None, "东南邻域调整"),
    "收运末端回到主体，院界和四个入口保持不动",
    "只释放收运端及接收侧的一个房间边界。按实测内缝逐次补充邻接条件，远处房间位置全部冻结，门表与柱网重新生成。",
    [
        [
            "+末端沿南边拖出",
            "04a 计墙 2484.988 ㎡。最初 4 轮局部候选均留下内缝。",
            "最小一处只剩 0.02 ㎡，仍未通过围合检查。",
        ],
        [
            "+调整四间房和两段交通",
            "dockE 计墙 2463.058 ㎡。接收侧 CARE02 增宽 0.8 米。",
            "共墙处未增通行权限。洁污隔离和运营需另行核查。",
        ],
    ],
)
full(
    "dockE",
    "庭廊整层  /  局部复核版",
    "同一邻域在 04b 的独立复算结果上再做一次，得到相同指纹。西侧药事仍前伸，局部退进保留，不能据此判断入口体验达标。",
)
entrance()
compare(
    ("03n", None, "原西入口"),
    ("hallR", None, "门厅与两翼调整"),
    "西门接入公共厅，保留原有九项行程",
    "研究者明确释放西入口凹口。把原厅表达为两个用 3 米开口相连的空间，折合回一个厅后，门表端点、权限和行程序列均一致。",
    [
        [
            "+计墙 2496.392 ㎡",
            "直接扩厅会超限。全层放开时，护理侧又出现 2.99 ㎡ 内缝。",
            "只放开门厅周边则分配空间不足，改按入口带联动。",
        ],
        [
            "+计墙 2499.854 ㎡",
            "26 间房平移，所有房间宽深不变。补给门向北移 3.4 米。",
            "医护门向南移 1 米，污物门不动。西入口保留原来向。",
        ],
    ],
)
full(
    "hallR",
    "西向门厅  /  入口带重排后的整层",
    "主厅与分配段合计净 137.8 ㎡。重排柱位后单间净面积变化介于 −0.035 与 +0.037 ㎡。上限余量仅 0.146 ㎡，后续深化必须重算。",
)
page_probe()
compare(
    ("02b", 1, "第 2 次房间试排"),
    ("04a", None, "通过最终复核"),
    "相同的庭廊拼合，墙线能否共同移动决定成败",
    "两次使用同一组局部选项，原始试排矩形逐项相同。先看接触是否有实际共享边，再决定哪些端点可移动。",
    [
        [
            "+用旧墙线约束修复",
            "试排经过围合和支撑处理后计墙 2827.06 ㎡，超出上限。",
            "图中为未通过的试排，不附交付门表。",
        ],
        [
            "+允许点接触滑移，保留必要的墙面次序",
            "按面积压力释放可动墙线，保留真实共墙和外露面关系。",
            "重新生成实际开口、柱网，按原上限复核通过。",
        ],
    ],
)
logpage()
start(
    "结论与边界",
    "可以开始小范围拓扑交接试验",
    "本轮验证了指定组织意图在单一任务中的求解能力。自主选择、通用性和建筑可用性仍需要独立证据。",
)
for i, (heading, txt) in enumerate(
    [
        (
            "01    已验证的能力",
            [
                "组团朝向与墙线筛选分开后，原来漏掉的北置解可被再次求得，南置结果也与历史指纹一致。",
                "庭廊增加两个真实公共节点和三条通路。删除其中一条环路开口或删除院界声明，复核都会拒绝。",
            ],
        ),
        (
            "02    仍有建筑问题",
            [
                "庭廊西入口仍受药事前伸影响，北侧医护带和医技带仍较深。局部回收收运端没有解决所有立面退进。",
                "新门厅候选仅对应北置案。能走通不代表支持高峰吞吐量、洁污隔离或疏散。柱网仍需结构深化。",
            ],
        ),
        (
            "03    谁决定，谁执行",
            [
                "研究者明确公共连接、外科方位、庭院服务边和尺寸范围，或标记可用凹口。求解器决定坐标与门位。",
                "既有 Frequency 先验始终固定，未测其独立增益。未训练模型、未运行多智能体、未接入 Rhino。",
            ],
        ),
        (
            "04    下一阶段的接口",
            [
                "由 Topology 提供可替换的公共图、组团归属与方向、室外空间用途和保护范围，区分必须与偏好。",
                "Layout 回传具体组合、冲突接面、不可行或限时未知。下一阶段先做有限交接，保留人工审阅。",
            ],
        ),
    ]
):
    top = 237 + i * 188
    lines(58, top, ["+" + heading], 1370, 23)
    lines(58, top + 52, txt, 1375, 20, 42)
    if i != 3:
        q.line(55, top + 130, 1460, top + 130, "#C0D7D5")
end("可复现命令、原始回执与限制见同目录 README 和工作区 10B-1224。")
q.c.save()
doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
folder = W / sys.argv[1]
folder.mkdir()
(folder / "proof.pdf").write_bytes(buf.getvalue())
for i, page in enumerate(doc):
    page.get_pixmap(matrix=pymupdf.Matrix(0.62, 0.62)).save(str(folder / f"p{i+1}.png"))
    if i == 5:
        page.get_pixmap(matrix=pymupdf.Matrix(1.25, 1.25)).save(str(folder / "entrance.png"))
print(len(doc), folder)
