"""Publication-to-study evidence from stage 11. Draw only independently checked outputs."""

from .cards11 import source, W, read, Pen, ink, grey, teal, brown, p
from .plans10 import names, court
from .audit10 import footprint
from io import BytesIO
import pymupdf, sys

assert p == read(W / "input.json")["design_brief"]["problem"]
audit = read(W / "audit.json")
S = audit["studies"]
A = {}
T = {}
for k in ("cycleA", "courtA"):
    t = T[k] = source(k, S[k]["sources"]["ground_organization"], complete=True)
    z = t["result"]["plan"]
    ck = t["result"]["check"]
    A[k] = dict(
        plan=footprint(t, z["boxes"])
        | dict(
            gross=ck["footprint"],
            legs=list(ck["legs"]),
            public_net=sum(ck["areas"][k] for k in t["concept"]["hierarchy"]),
            posts=ck["posts"],
            plan_id=ck["plan_id"],
        )
    )
buf = BytesIO()
q = Pen(buf, 1520, 1050)
q.c.setTitle("MediPlan 11 | Topology 与 Layout 离线协同")


def start(tag, title, note):
    q.text(45, 48, "MEDIPLAN  /  11     •     TOPOLOGY  +  LAYOUT         " + tag, 19, teal, True)
    q.text(
        1475,
        48,
        "中型门诊     ·     86 间     /     离线模拟回复         " + str(q.c.getPageNumber()).zfill(2),
        18,
        grey,
        False,
        500,
        2,
    )
    q.text(45, 109, title, 39, ink, True, 1430)
    q.text(45, 151, note, 21, grey, False, 1430)
    q.line(45, 176, 1475, 176, teal, 2)


def end(note="本地脚本模拟角色回复，原角色工具发布与复核。未调用外部模型，未正式选案，未评定医疗合规。"):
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


def paths():
    k = "courtA"
    t = T[k]
    r = t["result"]
    z = r["plan"]
    v = A[k]["plan"]
    start(
        "实际行走",
        "到达厅与分诊之间有两条可通路径",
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


def overview():
    start(
        "同题验证",
        "从同一份任务书发布两种公共组织",
        "冻结 86 间房表、西侧到达条件、临床关系和角色权限。模拟回复提供结构，两个角色的原工具分别发布组织与试排。",
    )
    for j, (k, label) in enumerate(
        [("cycleA", "直接分配   /   组织 r2"), ("courtA", "庭廊分流   /   组织 r1")]
    ):
        x = 47 + j * 727
        t = T[k]
        item = S[k]
        q.text(x, 223, label, 25, teal, True)
        q.graph(t, x + 115, 242, 428, 154)
        q.plan(t, x, 390, 678, 438, True)
        lines(
            x,
            860,
            [
                f"+计墙 {item['area']:.3f} ㎡    ·    患者公共节点净 {item['public_net']:.1f} ㎡",
                [
                    "西侧到达后，一支通往药事，另一支经分诊进入医技。",
                    "新增院廊和联廊在分诊汇合，四边保留室外院心。",
                ][j],
                "86 间与 9 项行程复核通过，第二个独立库复现相同平面。",
            ],
            674,
            18,
            39,
        )
    end(
        "采用 10B 的两组结构意图，均从空坐标求解。图形与既有设计相同，验证范围是上游交接。西入口再分配与收运末端调整未调用。"
    )


def conflict():
    start(
        "版本与冲突",
        "一项进深冲突怎样回到原组织工具",
        "研究者主动设置受控冲突。整层求解器返回不可行，具体实体和必要下界由同一组约束计算。",
    )
    r = audit["feedback"]
    hit = r["detail"]["conflicts"][0]
    for i, (tag, body) in enumerate(
        [
            (
                "01    Topology 发布组织 r1",
                [
                    "分诊南侧承接外科，分诊服务进深上限设为 0.375 跨。",
                    "8 米参考跨下，仅有 3.0 米，房间尺寸由程序编译。",
                ],
            ),
            (
                "02    Layout 发布失败试排 r1",
                [
                    "整层预留 INFEASIBLE。冲突接口 " + hit["relations"][0] + "。",
                    "SU01 至 SU09 中，必要短边最大 3.1 米，加墙厚需 3.3 米。",
                ],
            ),
            (
                "03    模拟回复接收实际反馈并发布 r2",
                [
                    "回执 " + r["ack"]["receipt"][:16] + "。仅把进深上限改到 3 跨。",
                    "保留分区、组团、房表、门表要求、权限和先验选择。",
                ],
            ),
            (
                "04    Layout 重新从空坐标求解",
                ["原试排标为过期，旧组织的版本请求被拒绝。", "新组织 r2 对应试排 r2，所有室内行程重新核验。"],
            ),
        ]
    ):
        y = 246 + i * 182
        q.text(52, y, tag, 22, teal, True, 708)
        lines(53, y + 44, body, 794, 18, 37)
        if i < 3:
            q.line(50, y + 123, 795, y + 123, "#D0E3DF")
    q.graph(T["cycleA"], 887, 213, 500, 184)
    q.plan(T["cycleA"], 824, 408, 647, 471, True)
    q.text(1147, 926, "修订后的房间级平面    /    r1 无可用几何", 18, grey, False, 588, 1)
    end("3.3 米只是单间必要下界。调整到 3 跨是研究者模拟的选择。真实角色模型能否自主修订仍待验证。")


def handoff():
    start(
        "公共结构",
        "归属决定服务分工，通行图决定人能走到哪里",
        "原流程只把父子关系转成公共边，形制名称未约束几何。实验接口同时发布归属、公共通路、相对方位和室外用途。",
    )
    for j, k in enumerate(("cycleA", "courtA")):
        x = 46 + 729 * j
        t = T[k]
        q.text(x, 222, ["树状试排    /    宏观预留", "庭廊试排    /    宏观预留"][j], 22, teal, True)
        q.plan(t, x + 15, 236, 621, 422, False)
        q.text(x, 687, "宏观候选，仅示组团边界。房间和最终开口见整层页。", 17, grey)
    lines(
        47,
        754,
        [
            "+同一分诊组团",
            "内科、外科、耳鼻喉归属分诊，外科在南侧。",
            "分诊沿东西向展开，医技向南，整体进深与组团上限以柱跨表达。",
            "归属图单独保留。另做接入替换小样，药事归属仍为主厅，",
            "实际接入可以改为分诊。该小样只核对编译。",
        ],
        673,
        18,
        38,
    )
    lines(
        775,
        754,
        [
            "+增加一条回路",
            "入口及服务范围不变。新增两段公共空间、三条通路，",
            "与原厅和分诊共同围院。院心为室外采光和导向空间。",
            "规则来自 88 份训练标注的公共子图。街巷式匹配 47 份，",
            "庭廊式匹配 24 份，可重叠。选型由研究者模拟。",
        ],
        666,
        18,
        38,
    )
    end("厅、街巷、医院街、庭廊、板块和组团是可组合的描述语汇。六类中只验证本页两种结构。")


def prior():
    start(
        "Frequency",
        "排序改变了接面选择，几何增益尚未得到验证",
        "在 88 条现有直接连通候选中，研究者保留存档六项评议，前置一项较低分挑战候选。两次发布只切换排序开关。",
    )
    rows = [source(k)["intent"]["selection"] for k in ("preOff", "preA")]

    def row(y, cells, col=ink, b=False):
        xs = [50, 163, 407, 823, 1002, 1190, 1474]
        for j, cell in enumerate(cells):
            q.text(xs[j], y, cell, 19, col, b, xs[j + 1] - xs[j] - 19)

    row(237, ["编号", "原始两端", "服务对象", "分值", "等权次序", "Frequency 排序"], teal, True)
    for j, (left, right) in enumerate(zip(*rows)):
        top = 297 + j * 60
        changed = left["disposition"] != right["disposition"]
        if changed:
            q.rect(44, top - 36, 1423, 54, "#DEF0EB")
        ids = left["endpoints"]
        cells = [
            left["id"],
            " / ".join(ids),
            " / ".join(p["rooms"][k]["name"] if k in p["rooms"] else "主厅代理" for k in ids),
            f"{left['score']:.4f}",
        ]
        for e in (left, right):
            cells.append(
                "选入  " + str(e["weight"])
                if e["weight"]
                else "拒绝" if e["disposition"] == "reject" else "候补"
            )
        row(top, cells, teal if changed else ink, changed)
    lines(
        50,
        753,
        [
            "+可验证的影响",
            "7 项中 2 项明确拒绝。其余最多选四项。等权时沿用评议顺序。",
            "按分值排序后 P2 进入，P52 退出。核对发布内容、组团映射和",
            "CP-SAT 目标系数，硬图、角色与权限均未改变。",
        ],
        677,
        18,
        42,
    )
    lines(
        770,
        753,
        [
            "+为什么没有证据表明空间更好",
            "带软接面目标的首次整层拼合均限时未决。后续拼合采用",
            "可行性目标。两张最终平面均未出现这四对房间的直接共墙。",
            "分值仅用于接面排序，不能推出实体门、庭院或形制。",
        ],
        690,
        18,
        42,
    )
    end("等权组只发布并重建目标函数。分值为冻结的原始 logit，权重是程序采用的相对优先级。同分按输入顺序。")


def evidence():
    start(
        "独立复算",
        "两个角色的发布回执都能追到具体平面",
        "树状和庭廊各使用两个独立项目库。项目与任务书均为 r1。合计 6 次患者行程、医护、补给及污物各 1 次。",
    )

    def row(y, cells, b=False):
        xs = [48, 242, 488, 782, 997, 1208, 1491]
        for j, cell in enumerate(cells):
            q.text(xs[j], y, cell, 18, teal if b else ink, b, xs[j + 1] - xs[j] - 18)

    row(243, ["独立库", "组织 → 试排", "整层拼合", "计墙面积 ㎡", "求解秒数", "指纹前 16 位"], True)
    row(306, ["cycleA", "r1 → r1", "整层预留不可行", "无", "未进入精排", "无"])
    for j, (k, d) in enumerate(S.items()):
        y = 368 + j * 62
        if j % 2 == 0:
            q.rect(44, y - 38, 1426, 56, "#EFF6F5")
        states = {"OPTIMAL": "成", "FEASIBLE": "成", "UNKNOWN": "未知", "INFEASIBLE": "无解"}
        row(
            y,
            [
                k,
                "r{0} → r{0}".format(d["sources"]["ground_organization"]),
                " / ".join(states[x] for x in d["rounds"]),
                f"{d['area']:.3f}",
                f"{d['seconds']:.1f}",
                d["id"][:16],
            ],
        )
    lines(
        48,
        646,
        [
            "+同一预算，分开看每个状态",
            "种子 1，参考跨 8 米，组团局部 0.32，粗排和每次整层拼合分别 4 个确定性时间单位，最多 5 次拼合。秒数为工具记录耗时。",
            "表中“成”指该次拼合找到候选，“未知”为限时未决，“无解”只适用于当次约束组合。仅最右列带指纹的是已复核房间级平面。",
            "两对结果均逐项比对坐标、开口、柱网和院界。57 个患者目标可达，9 项行程走通，实测补给与污物任务没有共用路径节点。",
            "每个候选均通过角色工具、版本库及独立几何核验，未发布最终选案。没有把原图、局部扩厅或旧柱网作为求解输入。",
        ],
        1420,
        19,
        55,
    )
    end("同种子复现证明本试验可重复，不能外推到其他分组、场地或随机种子。")


def limits():
    start(
        "准入判断",
        "先验证模型能否主动修订，暂缓全系统验收",
        "这轮证实了结构能从 Topology 传到 Layout，也证实具体冲突能送回上游。决策回复和改动方向由研究者模拟。",
    )
    for i, (tag, body) in enumerate(
        [
            (
                "01    工具链已验证",
                [
                    "consult_access 读取先验，organize_ground_floor 写入意图，study_ground_floor 做整层求解。",
                    "两种组织的公共图与真实开口一致。修订前后的试排、上游绑定与反馈摘要分别留存。",
                ],
            ),
            (
                "02    建筑问题仍在",
                [
                    "两个方案都沿用冷启动结果。西侧药事前伸，庭廊东南收运段外挑。10B 局部处理没有并入本轮冷启动。",
                    "树状方案调剂与药库分别为 9.84 和 6.25 ㎡，庭廊为 9.36 和 8.61 ㎡。周转库存与操作容量未核实。",
                ],
            ),
            (
                "03    使用约束仍需复核",
                [
                    "护士站与观察间未形成相邻面，护理视线尚无证据。两案均有标本经公共段的提示，本轮未处理。",
                    "未把上述建议伪装成强制开门。室外前场、指定退进、受保护留空仅做小样，真实整层只验证四边围院。",
                ],
            ),
            (
                "04    下一步",
                [
                    "先核实多组团邻近偏好与后续拼合的接面权重，再观察真实角色能否选择结构、理解反馈并作出合法调整。",
                    "需另获授权才可发起真实模型测试。未改 Lead、Analyst、Core、MediGraph 或 Rhino。",
                ],
            ),
        ]
    ):
        y = 243 + 184 * i
        lines(50, y, ["+" + tag], 1400, 22)
        lines(50, y + 50, body, 1403, 20, 42)
        if i < 3:
            q.line(48, y + 127, 1463, y + 127, "#C7D8D9")
    end()


overview()
handoff()
conflict()
full(
    "cycleA",
    "树状分配  /  分诊南侧承接外科",
    "修订版组织 r2 发布后独立生成，保留医疗功能与使用权限。候诊和诊室仍按各自服务组编译。",
)
full(
    "courtA",
    "庭廊分流  /  明确室外院心",
    "组织 r1 直接发布两段额外公共空间。没有加载旧图与回收收运端的局部候选，东南外挑如实保留。",
)
paths()
prior()
evidence()
limits()
q.c.save()
folder = W / sys.argv[1]
folder.mkdir()
(folder / "proof.pdf").write_bytes(buf.getvalue())
doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
for i, page in enumerate(doc):
    page.get_pixmap(matrix=pymupdf.Matrix(0.6, 0.6)).save(str(folder / f"p{i+1}.png"))
print(len(doc), folder)
