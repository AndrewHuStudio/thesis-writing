"""Compare closed handoffs and reruns. Only audited geometry may enter the atlas."""

from .cards11b import source, W, read, Pen, ink, grey, teal, brown, fixture, pale, p, labels
from .plans10 import names, fmt
from shapely import box, union_all
from io import BytesIO
import sys, pymupdf

S = read(W / "audit.json")
A = {}
T = {}
for k, row in S.items():
    t = T[k] = source(k)
    z = t["result"]["plan"]
    ck = t["result"]["check"]
    assert ck["plan_id"] == row["id"]
    boxes = z["boxes"]
    A[k] = dict(
        plan=dict(
            bounds=union_all([box(*b) for b in boxes.values()]).bounds,
            spans={
                key: [boxes[key][j + 2] - boxes[key][j] for j in (0, 1)]
                for key in t["concept"]["hierarchy"]
            },
            gross=ck["footprint"],
            legs=list(ck["legs"]),
            public_net=row["public_net"],
            posts=ck["posts"],
            plan_id=ck["plan_id"],
        )
    )
buf = BytesIO()
q = Pen(buf, 1520, 1050)
q.c.setTitle("MediPlan 11B | Frequency 跨阶段作用")


def start(tag, title, note):
    q.text(45, 48, "MEDIPLAN  /  11B     •     FREQUENCY         " + tag, 19, teal, True)
    q.text(
        1475,
        48,
        "本机离线     /     模拟决策回复         " + str(q.c.getPageNumber()).zfill(2),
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


def cover():
    start(
        "对照结果",
        "同一栋门诊，三种接面权重给出了相同平面",
        "两套公共组织分别从空坐标启动。每套比较关闭接面目标、等权和按评议顺序加权。下图各示其中一份，完整图见第 4、5 页。",
    )
    for j, (k, label) in enumerate(
        [("TE", "西厅分支   /   树状分配"), ("CE", "环院分流   /   两条公共路径")]
    ):
        t = T[k]
        r = S[k]
        x = 45 + j * 725
        q.text(x, 218, label, 26, teal, True)
        q.graph(t, x + 68, 232, 534, 147)
        q.plan(t, x + 5, 385, 664, 451)
        lines(
            x,
            862,
            [
                f"+{r['rooms']} 间   ·   计墙 {r['area']:.1f} ㎡   ·   公共节点净面积 {r['public_net']:.1f} ㎡",
                (
                    "保留到达厅、分诊与医技之间的直接路径。"
                    if not j
                    else "四边围合 7.6 × 7.6 米院心，绕院和直行均可到分诊。"
                ),
                (
                    "三份平面逐项相同。另以两个独立项目库复算等权和顺序加权。"
                    if not j
                    else "三份平面逐项相同。院心保留在室外，不能用作通行捷径。"
                ),
            ],
            685,
            19,
            39,
        )
    end(
        "86 间、同场地、西侧来向与既定功能。两套组织由研究者提供。未使用历史坐标或旧平面。没有证据表明加权改善了建筑品质。"
    )


def mechanism():
    start(
        "几何小样",
        "候选可以翻转，患者必需门必须保留",
        "固定组团为 4 × 5 米，A 与 B 均为 2 × 5 米。前 3 个小样只有 A 与 B 间的医护门。最后一个小样单独锁定西侧患者门。",
    )
    for j, t in enumerate(read(W / "fixture.json")):
        x = 48 + j % 2 * 726
        y = 212 + j // 2 * 337
        q.rect(x, y, 690, 312, "#F5F8F8")
        q.text(
            x + 22,
            y + 45,
            ["01    关闭接面目标", "02    等权", "03    东侧权重更高", "04    高权接面不可实现"][j],
            25,
            teal,
            True,
        )
        fixture(q, x + 20, y + 84, 307, 190, t)
        lines(
            x + 347,
            y + 113,
            [
                ["A 靠西，B 靠东。", "保留原朝向。", "红线标示实际医护门。"],
                ["东、西两侧均为 120。", "两侧互斥，同分保留原向。", "当前西侧共墙 5 米。"],
                ["西侧 170，东侧 180。", "A 翻至东侧，仍与 B 相通。", "东侧没有新增开口。"],
                ["西侧患者通行约束优先。", "A 继续靠西，仍得 170。", "高权东侧接面让位。"],
            ][j],
            323,
            18,
            43,
        )
    q.text(
        48, 937, "判读范围    /    分值为合成小样。方向选择和门表由程序实际求出，未调用预测模型。", 21, grey
    )
    end(
        "初次正方形小样可旋转 90° 同时接触两侧，无法检验取舍。长方形外包令两侧互斥，才能验证偏好、同分保留及硬约束。"
    )


def table(x, y, widths, header, body, dy=56, sz=18):
    for j, row in enumerate([header] + body):
        b = x
        if j > 0 and j % 2:
            q.rect(x, y + j * dy - dy * 0.64, sum(widths), dy, "#F0F6F5")
        for i, col in enumerate(row):
            q.text(
                b + 10, y + j * dy, col, sz, teal if not j or not i else ink, not j or not i, widths[i] - 15
            )
            b += widths[i]


def prior():
    start(
        "输入与假设",
        "原始六条评议中，四条获准候选同分",
        "沿用原 Frequency 输出和评议原序，88 条候选中只评议下列六条。两项否决在三个对照中均有效。研究者加设的 P52 未进入本轮。",
    )
    review = read(W / "input.json")["allocation"]["review"]
    rows = []
    for r in review:
        k = r["id"]
        label = " / ".join(
            p["rooms"][e]["name"] if e in p["rooms"] else "主厅代理" for e in (r["a"], r["b"])
        )
        arms = [
            next((str(e["weight"]) for e in S[pair]["policy"]["edges"] if e["id"] == k), "否决")
            for pair in ("TO", "TE", "TR")
        ]
        rows.append([k, r["a"] + " / " + r["b"], label, f'{r["logit"]:.4f}', *arms])
    table(
        45,
        235,
        [99, 269, 385, 169, 182, 127, 198],
        ["候选", "原始端点", "房间 / 代理", "原 logit", "关闭目标", "等权", "顺序加权"],
        rows,
        59,
        20,
    )
    lines(
        49,
        690,
        [
            "+关闭目标组保留原始交接",
            "四条已评议的候选和所有必需关系保持不变。",
            "只有接面实验的实际系数清零，其他目标仍有效。",
            "等权组保留每条 120 的软接面偏好。",
        ],
        674,
        20,
        50,
    )
    lines(
        781,
        690,
        [
            "+顺序权重由程序分配",
            "分值相同，稳定排序保留了原评议次序。",
            "180 至 150 的差距来自排序规则。",
            "三组只检验接面目标与权重，无法分离统计模型的贡献。",
        ],
        674,
        20,
        50,
    )
    end(
        "同一 86 间任务书、结构意图、主要入口、硬图、尺寸、角色和模型输出。关闭组只关闭软接面，不取消其他设计偏好。"
    )


def zoom(key, x, y, w, h, title, caption):
    from shapely import get_parts

    t = T["TE"]
    ev = S["TE"]["pairs"][key]
    z = t["result"]["plan"]
    rooms = z["boxes"]
    parts = [t["search"]["locals"][u]["rooms"] for u in ev["units"]]
    bodies = [union_all([box(*rooms[k]) for k in keys]) for keys in parts]
    region = union_all(bodies)
    left, base, right, top = region.bounds
    public = ev["patient_route"][1]
    b = box(*rooms[public]).intersection(box(left - 3.3, base - 3.3, right, top))
    left, base, right, top = union_all(bodies + [b]).bounds
    scale = min((w - 44) / (right - left), (h - 48) / (top - base))

    def xy(a, b):
        return x + w / 2 + (a - (left + right) / 2) * scale, y + h / 2 - (b - (base + top) / 2) * scale

    q.text(x, y - 13, title, 24, teal, True, w)
    for j, keys in enumerate(parts + [[public]]):
        for k in keys:
            a, d, u, v = rooms[k] if k != public else b.bounds
            X, Y = xy(a, v)
            W, H = (u - a) * scale, (v - d) * scale
            focus = k in ev["endpoints"]
            label = p["rooms"][k]["name"] if k != public else names[k]
            q.rect(X, Y, W, H, ("#F9D78A" if focus else ["#D4E4EF", "#D9EAE6", "#B8D7CE"][j]), ink, 1.2)
            if focus:
                q.text(X + W / 2, Y + H / 2 - 2, label, 18, ink, True, W - 4, 1)
                q.text(X + W / 2, Y + H / 2 + 18, k, 14, grey, True, W - 4, 1)
            else:
                q.text(X + W / 2, Y + H / 2 + 5, label, 16, ink, False, W - 4, 1)
    for edge in get_parts(bodies[0].intersection(bodies[1])):
        if edge.geom_type == "LineString":
            q.line(*xy(*edge.coords[0]), *xy(*edge.coords[-1]), brown, 4)
    for door in z["doors"]:
        if not any(door["id"] in ids for ids in ev["route_doors"]):
            continue
        j = door["axis"]
        a, d = xy(*door["point"])
        u, v = j * door["width"] * scale / 2, (1 - j) * door["width"] * scale / 2
        q.line(a - u, d - v, a + u, d + v, "#1275B8", 6)
    lines(
        x,
        y + h + 45,
        [
            f"+组团共边 {ev['group_shared']:.1f} 米，目标房间相隔 {ev['separation']:.1f} 米。",
            caption,
            " → ".join(names.get(k, p["rooms"].get(k, {}).get("name", k)) for k in ev["patient_route"])
            + "，蓝色为沿途可通口。",
        ],
        w,
        19,
        42,
    )


def focus():
    start(
        "接面复核",
        "为什么两个组团共边，里面的候诊空间却分开",
        "截取树状等权组 TE 的真实坐标。金色标出候选房间，砖红标出两组团的共有边界。主厅、医技段只画局部，两图分别缩放。",
    )
    zoom(
        "P21",
        47,
        242,
        684,
        503,
        "P21   /   影像候诊与采血候诊",
        "心电 1 和超声 4 位于影像候诊与采血候诊之间。",
    )
    zoom("P15", 780, 242, 680, 503, "P15   /   候梯厅与综合候诊", "客梯 1 占用了两组团面向彼此的部分界面。")
    end(
        "图中只画这两组团及关联公共空间，门表只突出建议路线的实际开口。距离为轴线矩形最近边界的直线距离，未测量排队和真实步行时间。"
    )


def certificate():
    start(
        "接面与可达",
        "两种组织都保留了四对房间的间接通行",
        "从可通门表重建患者路线，只允许在原图授权的中转空间内穿行。窗口和院心不能充当捷径。下表单位为米。",
    )
    rows = []
    for k in ("TR", "CR"):
        for code, ev in S[k]["pairs"].items():
            room = " / ".join(p["rooms"][a]["name"] for a in ev["endpoints"])
            nodes = " → ".join(names[c] for c in ev["patient_route"][1:-1])
            rows.append(
                [
                    ("树状" if k == "TR" else "庭廊") + "  " + code,
                    room,
                    f'{ev["group_shared"]:.1f}',
                    f'{ev["separation"]:.2f}',
                    f'{ev["shared"]:.1f}',
                    str(len(ev["doors"])),
                    nodes,
                ]
            )
    table(
        45,
        230,
        [163, 320, 175, 178, 170, 122, 300],
        ["组别", "目标房间", "组团共边", "房间间距", "房间共边", "直通口", "实测中转节点"],
        rows,
        53,
        19,
    )
    lines(
        55,
        737,
        [
            "+树状分配",
            "P21 和 P15 的组团边界接触，房间未贴边。",
            "其他两对连所在组团都已分开。",
            "四对均经批准的分配点通达。",
        ],
        670,
        19,
        45,
    )
    lines(
        790,
        737,
        [
            "+庭廊分流",
            "四对所在组团在该版拼合中均未接触。",
            "翻转局部库存无法跨越组团之间的公共段。",
            "新增庭廊支持绕院，未改变这四对的中转关系。",
        ],
        670,
        19,
        45,
    )
    end(
        "必要通行按原角色、门位和许可核验。表中的中转路线只证明连通，不代表房间必须共墙，也不能替代医疗流程评估。"
    )


def chain():
    start(
        "搜索轨迹",
        "共同可行解先行，接面选择使用本次剩余预算",
        "每次整层拼合上限为 4 个确定性时间单位。先保留原有几何与医疗硬条件，接面比较不另开一轮，不会覆盖已经通过的解。",
    )
    stages = [
        [
            "01   发布",
            "沿用组织版本、候选原始端点、分值、否决记录与权重。",
            "用已发布的组织摘要校验 Layout 输入。审计另核对权重摘要。",
        ],
        [
            "02   并行库存",
            "为已验证的局部方案记录旋转、镜像下可用的边界面。",
            "不按分值淘汰可行库存，不预先锁定房间位置。",
        ],
        [
            "03   整层与回退",
            "用相同的硬约束和面积、柱跨偏好寻找共同可行解。",
            "若获得可接受的拼合，再在相同占地内联合比较各组团朝向。",
        ],
        [
            "04   真实接面",
            "以两个目标房间共墙达到 1.8 米计一次软分。",
            "保留原有硬关系，不增门。相同得分下，优先保留原朝向。",
        ],
        [
            "05   终验",
            "先让原平面完成墙线修复和整形。新朝向必须仍与外形相容。",
            "清点共墙和通行，核验门表、柱网、场地与角色，失败保留原解。",
        ],
    ]
    for j, row in enumerate(stages):
        y = 229 + 142 * j
        q.text(51, y, row[0], 24, teal, True, 330)
        lines(388, y, row[1:], 1060, 21, 40)
        q.line(49, y + 81, 1470, y + 81, "#D1DEDE")
    q.text(
        51,
        945,
        "第 11 轮曾只在首轮给组团外包加分，超时后没有再比较。这次只在可行拼合的剩余预算内比较房间接面。",
        20,
        ink,
        False,
        1424,
    )
    end(
        "限定范围    /    当前只比较已选局部方案的等形朝向。没有为软边跨区换位、改变组团占地、调整房间尺寸或放宽任何必要关系。"
    )


def trials():
    start(
        "运行与复现",
        "六次独立对照，两次复算",
        "每次使用独立项目库，从空坐标启动。计时涵盖 Layout 求解过程，机器负载不同，不能据此推断性能增益。",
    )
    rows = []
    for k in ["TO", "TE", "TR", "CO", "CE", "CR", "TE2", "TR2"]:
        r = S[k]
        stages = " / ".join(
            {"UNKNOWN": "未知", "OPTIMAL": "可行", "INFEASIBLE": "无解"}[v] for v in r["rounds"]
        )
        final = r["steps"][-1]
        rows.append(
            [
                k,
                ("树状" if k[0] == "T" else "庭廊") + ("复算" if k[-1] == "2" else ""),
                labels[k[1]],
                stages,
                format(final["left"], ".3f"),
                "停用" if k[1] == "O" else "0 / 4",
                f"{r['seconds']:.1f}",
                r["id"][:16],
            ]
        )
    table(
        45,
        232,
        [80, 148, 180, 255, 160, 130, 120, 350],
        ["库", "公共组织", "接面目标", "拼合状态", "剩余预算", "共墙达标", "秒数", "平面指纹前 16 位"],
        rows,
        55,
        19,
    )
    left = S["TR"]["steps"][-1]
    right = S["CR"]["steps"][-1]
    lines(
        48,
        747,
        [
            "+树状分配  /  最终一次拼合",
            f"含预筛共用 {left['primary']:.3f}，剩余 {left['left']:.3f}。",
            "原解与两次关键复算按完整平面对象逐项一致。",
            "关闭组也复测四对共墙，均为 0 米。",
        ],
        675,
        19,
        44,
    )
    lines(
        791,
        747,
        [
            "+庭廊分流  /  最终一次拼合",
            f"可行解耗用 {right['primary']:.3f}，剩余 {right['left']:.3f}。",
            "两类加权试验都穷举了同外包朝向下的接面可能。",
            "四对均无几何交集，实际得分在这组候选中恒为零。",
        ],
        680,
        19,
        44,
    )
    end(
        "上表未知为限时未决，无解仅对应当次约束。每一行均完成 86 间，全量尺寸与角色复核通过。剩余量为 CP-SAT 确定性时间单位，不是秒。"
    )


def close():
    start(
        "下一步判断",
        "可以离线接线，尚未证明模型能改善平面",
        "真实运行了 Topology 与 Layout 的角色工具、版本发布和几何求解。组织选择沿用研究者提供的两种意图，角色回复由本地脚本模拟。",
    )
    for j, (tag, title, rows) in enumerate(
        [
            (
                "01",
                "已验证的作用",
                [
                    "小样的接面与必需门相冲突时，硬约束胜出。86 间两案各有 57 个患者目标和 9 项行程通过复核。",
                    "候选传到库存、回退拼合与最终复核。接面目标关闭、等权和顺序加权均保留了相同的可行建筑。",
                ],
            ),
            (
                "02",
                "本轮未跨越的限制",
                [
                    "同一次拼合选定的边界和内部图式，已让四对房间错开。镜像和旋转无法改变这个事实。",
                    "这只限定于当前候选集。未证明其他库存或其他分区无解，未证明 Frequency 独立带来几何收益。",
                ],
            ),
            (
                "03",
                "建筑设计仍需检查",
                [
                    "树状方案西侧入口局促，庭廊东南收运段外挑。两案的护士站与观察间未形成邻面。",
                    "药事作业空间及标本运输仍需专业复核。未把通行检验当成诊疗流程认证。",
                ],
            ),
            (
                "04",
                "最小真实试验建议",
                [
                    "另获授权后，用一题匿名中型任务运行一次真实 Topology 与 Layout。沿用现有硬约束和预算。",
                    "观察模型能否解释候选取舍、识别组团边界冲突，必要时修订一次。本轮未启动完整 MediPlan 或 Rhino。",
                ],
            ),
        ]
    ):
        y = 240 + 189 * j
        q.text(50, y, tag + "     " + title, 25, teal, True)
        lines(52, y + 51, rows, 1404, 20, 40)
        if j < 3:
            q.line(49, y + 138, 1471, y + 138, "#D1DEDE")
    end()


for a, b in [("TE", "TR"), ("TE", "TO"), ("CE", "CR"), ("CE", "CO"), ("TE", "TE2"), ("TR", "TR2")]:
    assert S[a]["digests"] == S[b]["digests"]
    assert T[a]["result"]["plan"] == T[b]["result"]["plan"]
for v in S.values():
    assert all(
        not rec["shared"] and not rec["doors"] and rec["patient_route"] and not rec["compatible"]
        for rec in v["pairs"].values()
    )
    assert v["usage"]["verified_destinations"] == 57
cover()
mechanism()
prior()
full(
    "TE",
    "树状分配   /   西厅直达分诊",
    "三种权重条件下的同一完整平面。原有西侧凹口与药事前伸保留，本轮没有调整入口形体。",
)
full(
    "CE",
    "环院分流   /   四面保留室外院心",
    "三种权重条件下的同一完整平面。实际环廊由直行和绕院两条路线构成，南端收运段仍向东伸出。",
)
focus()
certificate()
chain()
trials()
close()
q.c.save()
folder = W / sys.argv[1]
folder.mkdir()
(folder / "proof.pdf").write_bytes(buf.getvalue())
doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
for j, page in enumerate(doc):
    page.get_pixmap(matrix=pymupdf.Matrix(0.58, 0.58)).save(str(folder / f"p{j+1}.png"))
print("pages", len(doc), "bytes", len(buf.getvalue()))
