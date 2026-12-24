"""Draw audited CLI deliveries and both recovery paths. Never solve a plan."""

from .cards12 import source, W, read, Pen, ink, grey, teal, brown, pale, p, names
from io import BytesIO
import pymupdf, sys
from shapely import box, union_all

S = {k: read(W / k / "verified.json") for k in ("treeA", "court")}
A = {}
T = {}
for k, row in S.items():
    t = T[k] = source(k)
    z = t["result"]["plan"]
    ck = t["result"]["check"]
    assert ck["plan_id"] == row["check"]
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
q.c.setTitle("MediPlan 12 | MediPlan 离线整链验证")


def start(tag, title, note):
    q.text(45, 48, "MEDIPLAN  /  12     •     DELIVERY         " + tag, 19, teal, True)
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


def end(
    note="本地脚本模拟角色回复，原角色工具发布与复核。未调用外部模型，已由 Lead 工具选案，未评定医疗合规。",
):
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
    q.text(1134, 437, "公共空间外包尺寸    /    米", 19, teal, True)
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
            f"几何指纹  {a['plan_id'][:16]}",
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


start(
    "项目概览",
    "同一份委托，两条独立交付记录",
    "300 床综合医院门诊层   /   86 间   /   角色回复由本地脚本模拟，平面取自两个新项目各自的 handoff 导出。",
)
for x, k, title, desc in [
    (45, "treeA", "A    树状分配", "外科进深冲突，修订后重排，选案后中断并恢复。"),
    (784, "court", "B    环院分配", "显式留院，沿两条公共路径到分诊，首版选案。"),
]:
    s = S[k]
    q.text(x, 221, title, 28, teal, True)
    q.text(x, 262, desc, 19, ink)
    q.graph(T[k], x + 26, 280, 620, 123)
    q.plan(T[k], x, 427, 683, 426)
    q.rect(x, 881, 685, 79, "#ECF4F2")
    q.text(
        x + 17,
        911,
        f'组织 r{s["delivery"]["study_revision"]}    /    试排 r{s["delivery"]["study_revision"]}    /    候选 1    /    floor_layout r1    /    completed',
        18,
        teal,
        True,
        649,
    )
    q.text(
        x + 17,
        942,
        f'几何 {s["check"][:20]}         {s["steps"]["used"]} / 68 步        {s["area"]:.1f} ㎡',
        17,
        ink,
    )
end(
    "每库最终只有一个可选候选。两次选案相互独立，未让 Lead 在两幅图中择优。第 4、5 页可放大核读房号、分区、门与柱。"
)
start(
    "01    角色工具",
    "从无房表的委托，到可选的完整平面",
    "mediplan.py 进入 brief09 项目运行图。仅在实验开关同时满足时，入口将结构和软接面两个选项交给既有角色工具。",
)
for j, (name, tool, a, b) in enumerate(
    [
        (
            "Lead",
            "delegate",
            "导入匿名场地与规模需求。项目初态只有委托 r1，任务书、组织、试排和交付均为空。",
            "两个库各自使用新任务与检查点，未向求解器传入任何历史候选或坐标。",
        ),
        (
            "Analyst",
            "program_ground_floor",
            "本地回复提供 09 存档的策划参数，工具发布 design_brief r1。内科、外科、耳鼻喉等共 86 间。",
            "房表和原 9 个行程逐项核对。现行版本另保留标本交接、护理观察、药事作业 3 个行程。",
        ),
        (
            "Topology",
            "consult_access  /  organize_ground_floor",
            "读取本地 Frequency 预测，核对 88 项候选与封存输出。采用 11 的研究者结构意图和 6 条原评议。",
            "工具发布 ground_organization。两条支路分别表达树状和保留室外庭院的公共通行图。",
        ),
        (
            "Layout",
            "study_ground_floor",
            "按当前组织版本从空坐标试排。不可行时留下带实体和关系的反馈，可行时登记带测量的房间级候选。",
            "树状第 2 版与庭廊第 1 版各得到 1 个可交付候选。成功试排分别耗时 78.7 秒、64.0 秒。",
        ),
        (
            "Lead",
            "select_ground_floor  /  finish",
            "选案工具校验当前试排、候选来源、完整几何和测量，刊布 floor_layout r1。完成响应引用同一几何。",
            "inspect 核对状态和版本，handoff 取得完整平面与检查结果，再与候选和原库逐项比对。",
        ),
    ]
):
    y = 230 + j * 149
    q.text(49, y, f"0{j+1}    {name}", 23, teal, True)
    q.text(333, y, tool, 21, teal, True)
    lines(333, y + 40, [a, b], 1125, 19, 35)
    q.line(48, y + 106, 1470, y + 106, "#CDDCD9")
end(
    "脚本仅模拟本地回复。权限、委派、工具执行、持久化、恢复和选案使用既有工作流。没有新增角色，没有改写调度或需求分析。"
)

start(
    "02    受控失败",
    "一条外科进深限制如何退回上游",
    "树状支路的研究者意图故意给出过小上限。失败由实际求解器发现，修订决定由脚本模拟。",
)
s = S["treeA"]
c = s["feedback"]["conflicts"][0]
q.rect(45, 211, 647, 404, "#F9F2EC")
lines(
    72,
    261,
    [
        "+组织 r1    /    宏观排布不可行",
        "TRIAGE 南侧外科组团    ·    SU01 至 SU09",
        "接口  " + c["relations"][0] + "    ·    上限为 0.375 个 8 米柱跨",
    ],
    590,
    21,
    43,
)
for j, (label, value, color) in enumerate(
    [("进深上限", c["available_m"], brown), ("必要下界", c["lower_bound_m"], teal)]
):
    y = 418 + j * 63
    q.text(72, y, label, 20, ink)
    q.rect(210, y - 20, 100 * value, 23, color)
    q.text(562, y, f"{value:.1f} 米", 20, color, True)
q.text(72, 550, "下界由组内最大房间最小短边和墙厚得出。", 18, ink)
q.text(72, 584, "达到下界仍不能保证整组可排。失败试排不登记平面。", 18, ink)
lines(
    744,
    253,
    [
        "+首次尝试    /    停在重复委派",
        "tree 库保留 Layout 的 INFEASIBLE 反馈。",
        "脚本随后原样重发委派，运行图拒绝重复任务。",
        "该库没有 floor_layout，也未修改去重规则。",
        "",
        "+独立重试    /    绑定具体冲突",
        "treeA 从委托重新开始，同样触发外科冲突。",
        "Lead 转交试排版次、回执和受影响实体。",
        "Topology 只将进深上限放宽到 3 跨，保留必要",
        "净尺寸、角色接入和原场地，实际进深交给求解器。",
    ],
    701,
    19,
    36,
)
q.line(45, 657, 1475, 657, teal, 1)
for j, (key, row1, row2) in enumerate(
    [
        ("01   试排 r1", "macro · INFEASIBLE", "SU01–SU09 无候选"),
        ("02   组织 r2", "原反馈与修订绑定", "试排 r1 标记过期"),
        ("03   试排 r2", "86 间完整候选 1", "核对组织和测量"),
        ("04   选案 r1", "Lead 正式刊布", "几何 " + s["check"][:12]),
    ]
):
    x = 48 + j * 365
    lines(x, 738, ["+" + key, row1, row2], 327, 20, 48)
q.text(
    48,
    931,
    "上限放宽至 24 米表示允许求解器在更大范围协调相邻边界。没有指定房间坐标，也未把 24 米设成目标进深。",
    19,
    grey,
)
end("失败与成功分别保存在 tree 和 treeA。两库均保留初始错误。第一次运行没有产出平面。")

full(
    "treeA",
    "A    树状分配  /  试排 r2 选案",
    "西侧到达厅接分诊，再进入诊疗段。由实际患者通口核对这条路径。重点复核西入口空间、护理观察和药事作业。",
)
full(
    "court",
    "B    环院分配  /  试排 r1 选案",
    "7.6 × 7.6 米的院内保留室外空间。可直达分诊，也可经 WALK 和 LINK 绕院到达，行程不穿过庭院。",
)

start(
    "03    安全选案",
    "中断后重新打开，手里还有哪一版",
    "以 treeA 的实际任务为例。选案提交和任务完成是两个时点，只有收到完成状态并核对版本后才认定为当前交付。",
)
for j, (key, title, n1, n2) in enumerate(
    [
        ("01   选案已提交", "running", "floor_layout 已有 r1", "delivery.current 仍为 false"),
        ("02   中断", "choose", "保留原任务与检查点", "不发起新任务"),
        ("03   恢复", "completed", "仅补完成响应", "delivery.current 为 true"),
        ("04   重开", "inspect  /  handoff", "完整 JSON 逐项一致", "无新增成果版本"),
    ]
):
    x = 45 + j * 363
    q.rect(x, 218, 338, 208, "#EFF5F4")
    lines(x + 21, 264, ["+" + key, title, n1, n2], 298, 19, 41)
q.text(48, 490, "正式选案的五项拒绝证据", 24, teal, True)
for j, (name, key) in enumerate(
    [
        ("候选号不存在", "unknown"),
        ("候选来自无关组织", "unrelated"),
        ("所指版本已变化", "not_current"),
        ("改动已核测量", "tampered_audit"),
        ("移除平面柱信息", "tampered_geometry"),
    ]
):
    a, b = (S[k]["negatives"][key] for k in S)
    assert a == b
    y = 553 + 65 * j
    q.text(48, y, name, 20, ink)
    q.text(349, y, a, 20, brown, True)
    q.line(48, y + 22, 665, y + 22, "#D0DEDB")
lines(
    750,
    490,
    [
        "+两条路径的独立核对",
        "小样先检查重复操作、旧来源和跨版引用。",
        "再用两份真实候选做只读反事实校验，五类错误",
        "均被原选案校验拒绝，未写入新版本。",
        "",
        "+完成响应与平面对象",
        "响应给出成果引用、版次和几何指纹。",
        "房表取自 design_brief。边界、开口和柱网从",
        "handoff 的 floor.plan 取回，与库内对象相同。",
        "平面对象全文摘要另存为 full_plan。",
    ],
    704,
    19,
    39,
)
q.text(
    48,
    932,
    "另一次预检在 Analyst 发布后中断。恢复后原任务书和预测不变，按预检设定停在 blocked，未产生平面。",
    19,
    grey,
)
end("独立进程未注入模拟模型。两库均使用原命令行 inspect 和 handoff 重开。每库只刊布 1 版完整平面。")

start(
    "04    先验边界",
    "四项接面偏好均未形成共墙",
    "两库的候选、六条评议和分数一致。权重随评议顺序变化，无法据此区分模型对四条边的统计偏好。",
)
xs = [60, 215, 539, 760, 960, 1160, 1320]
for x, h in zip(xs, ["候选", "端点", "显示分值", "评议", "排序权重", "树状", "庭廊"]):
    q.text(x, 238, h, 19, teal, True)
for i, r in enumerate(s["prior"]):
    assert r == S["court"]["prior"][i]
    y = 301 + 58 * i
    selected = r["disposition"] == "selected"
    if i % 2 == 0:
        q.rect(45, y - 36, 1429, 54, "#F2F6F6")
    for x, v1 in zip(
        xs,
        [
            r["id"],
            "    /    ".join(r["endpoints"]),
            str(r["score"]),
            "软偏好" if selected else "拒绝",
            str(r["weight"]),
            *[
                (
                    ("共墙 " + str(S[k]["frequency"]["detail"][r["id"]]["wall_dm"]) + " dm")
                    if selected
                    else "未入选"
                )
                for k in S
            ],
        ],
    ):
        q.text(x, y, v1, 19, ink if selected else grey)
q.line(45, 638, 1473, 638, teal, 1)
lines(
    48,
    702,
    [
        "+两条拒绝意见的来源",
        "P4   护理候诊贴近入口可能干扰主厅排队。",
        "P31   专科候诊靠近入口会削弱分诊分配。",
        "意见取自封存评议，由本地回复带入工具。",
        "这里只核对交接，未追加人为挑战边。",
    ],
    670,
    20,
    43,
)
lines(
    759,
    702,
    [
        "+共墙、门和人实际走的路",
        "软偏好不能增设未获许可的通行口。",
        "实际患者通行图显示树状单路、庭廊双路。",
        "两案分别复核 57 个患者目的地和 12 项行程。",
        "四条软边没有兑现，不能据此宣称生成质量改善。",
    ],
    712,
    20,
    43,
)
end(
    "两库各有 88 项 Frequency 候选。六条评议均显示 3.3874。180、170、160、150 是排序权重，未观察到 Frequency 的独立增益。"
)

start(
    "05    判断与边界",
    "已证明交付过程可恢复，设计仍需复核",
    "两案均通过当前工具的必要检查。建筑使用能力、临床流程和真实模型的自主决策仍有明确证据缺口。",
)
for j, (label, desc, more) in enumerate(
    [
        (
            "西侧到达",
            "树状和庭廊的主门相对西侧来向分别横向偏移 8.1 和 2.3 米。",
            "室外到达组织、落客与候诊分配仍需结合场地判断，单一偏移值不能决定优劣。",
        ),
        (
            "护理与观察",
            "CARE07 与 CARE06 均未形成观察邻面。护理通行成立，护士能否直接观察仍待核实。",
            "医护路径经过部分公共节点，不能据此证明标本交接或洁污运输符合临床要求。",
        ),
        (
            "药事与容量",
            "RX03 和 RX04 在树状方案为 9.84 与 6.25 ㎡，在庭廊方案为 9.36 与 8.61 ㎡。",
            "策划面积允许调整。两室均需依据工位、设备和周转库存重核，现有证据无法确认容量。",
        ),
    ]
):
    y = 246 + 135 * j
    q.text(46, y, label, 23, teal, True)
    lines(315, y, [desc, more], 1138, 20, 40)
    q.line(45, y + 82, 1475, y + 82, "#D2DEDB")
q.rect(45, 651, 1428, 294, "#EDF4F2")
lines(
    73,
    703,
    [
        "+下一步建议    /    单份匿名中型任务，需另行授权",
        "从空房表开始，真实角色自主策划与选择结构。建议只跑一次冷启动，至多一次有明确回执的修订。",
        "脚本支路使用 12 和 19 步，真实调用可能更多。建议任务总上限 68 步，重复无进展即停。",
        "拟使用现有 Tokease 服务。仅传匿名委托与场地、拟议房表和流线、脱敏组织先验、候选及必要交接数据。",
        "未测量实际外部用量与费用。授权前不启动真实模型，仍需复核服务、费用上限和请求内容。",
    ],
    1360,
    20,
    44,
)
end(
    "取证目录    z-MediPlanAgent  /  workspace  /  acceptance  /  12-1224      ·      本轮没有外部模型请求，未接入 Rhino。"
)
q.c.save()
folder = W / sys.argv[1]
folder.mkdir()
(folder / "proof.pdf").write_bytes(buf.getvalue())
doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
for i, page in enumerate(doc):
    page.get_pixmap(matrix=pymupdf.Matrix(0.58, 0.58)).save(str(folder / f"p{i+1}.png"))
print(len(doc), len(buf.getvalue()))
