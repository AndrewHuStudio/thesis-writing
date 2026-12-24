"""10 / vector page plates rendered from the immutable offline ledgers."""

from .plans10 import Pen, load, teal, ink, brown, purple, grey, pale, W, p, names, court
from .audit10 import run
from .trials10 import titles, trials
from pathlib import Path
import pymupdf, json, sys, math
from shapely import box, union_all
from io import BytesIO

A = run()
T = {k: load(k + ".json") for k in A}
buf = BytesIO()
q = Pen(buf, 1520, 1050)


def start(tag, title, note):
    q.text(45, 48, "MEDIPLAN  /  10     •     LAYOUT         " + tag, 19, teal, True)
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


def matrix(cases, title, note, detail=False):
    start("整层对照", title, note)
    w = 1440 / len(cases)
    for j, (k, label, text) in enumerate(cases):
        x = 40 + j * w
        t = T[k]
        q.text(x + 10, 220, k + "     " + label, 24, ink, True, w - 24)
        q.graph(t, x + 0.17 * w, 245, w * 0.66, 138)
        q.plan(t, x, 395, w - 12, 404, detail=detail)
        status = (
            ("仅公共图，粗排限时" if t["coarse"]["status"] == "UNKNOWN" else "仅公共图，粗排无解")
            if "boxes" not in t["coarse"]
            else "整层通过" if detail and not t["errors"] else "组团粗排"
        )
        s = A[k].get("coarse")
        if s and status == "组团粗排":
            status += f"    |    包络占地 {s['occupied']:.0f} ㎡"
        lines(x + 13, 844, ["+" + status, *text], w - 31, 18, 32)
    end(
        "图上方是患者公共图。粗排矩形表示组团与主干预留，不含室内门。绿色院心只标四边显式留院，其余空白未经认可。"
    )


def full(k, name, comment):
    t = T[k]
    r = t["result"]
    z = r["plan"]
    a = A[k]["plan"]
    l, b, u, v = a["bounds"]
    start("通过原入口复核  /  " + k, name, comment)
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


def site(k, x, y, w, h):
    from .plans10 import fmt

    t = T[k]
    plan = t["result"]["plan"]
    loc = p["layout_site"]
    s = min((w - 52) / 110, (h - 62) / 85)

    def xy(a, b):
        return (x + w / 2 + s * (a - 55), y + h / 2 - s * (b - 42.5))

    def draw(path, col, width=1):
        for a, b in zip(path, path[1:]):
            q.line(*xy(*a), *xy(*b), col, width)

    for item, col in [(loc["boundary"], ink), (loc["buildable_areas"][0], "#88A2A7")]:
        draw(item["polygon"]["exterior"], col, 1.35)
    for z, (a, b, c, d) in plan["boxes"].items():
        name, col = fmt(t, z)
        q.rect(
            *xy(a, d), (c - a) * s, (d - b) * s, teal if z in t["concept"]["hierarchy"] else col, ink, 0.38
        )
    for e in plan["doors"]:
        if e["kind"] != "interface":
            continue
        col = {"@main": brown, "@staff": purple, "@logistics": teal, "@waste": "#695F52"}[e["b"]]
        draw(e["path"], col, 2.3)
        a, b = xy(*e["point"])
        q.rect(a - 3, b - 3, 6, 6, col)
    for e in loc["entrance_anchors"]:
        l, b = xy(*e["point"])
        q.text(l, b + (20 if e["point"][1] == 0 else -8), e["label"], 13, brown, True, 68, 1)
    q.text(x + w - 4, y + 23, "北 ↑", 14, grey, True, 42, 2)


def paired(xa, xb, title, note, why):
    start("同一退界与来向", title, note)
    for j, k in enumerate([xa, xb]):
        x = 45 + 727 * j
        m = A[k]["plan"]
        e = m["enclosure"]
        q.text(x, 220, k + "    " + titles[k], 24, teal, True, 698)
        site(k, x + 4, 241, 680, 466)
        w, h = m["spans"]["TRIAGE"]
        lines(
            x,
            743,
            [
                f"+分诊横纵 {w:g} × {h:g} 米   /   公共节点净面积 {m['public_net']:.1f} ㎡",
                f"共墙 {e['shared_m']:.1f} 米，局部小错台 {len(e['short_steps'])} 处。公共主干以深绿标示。",
                f"主入口 {m['entry']['@main']} ，收运口 {m['entry']['@waste']} 。",
            ],
            680,
            18,
            32,
        )
    q.line(45, 839, 1475, 839, "#D6E2DF")
    lines(45, 881, why, 1414, 19, 34)
    end(
        "等比例场地对照。深线为地界，浅线为退界。折线来自接口记录，表达室外来向与实门关系，未模拟车行或完整室外道路。"
    )


def explain():
    start(
        "机制定位",
        "归属和通行可以分开求解",
        "检查同一个中型任务第 2 次试验 r1。仅使用原编译的第 2 个分组变体，跳过变体枚举，直接从 Layout 的整层入口求解。",
    )
    for i, (title, rows) in enumerate(
        [
            (
                "01   从标签到几何",
                [
                    "5 种标签逐一替换，两套变体中",
                    "图、尺寸、概念、分组和先验指纹",
                    "逐项相同。标签没有进入几何约束。",
                    "",
                    "09 只给公共与后台单父关系。",
                    "轴向、长度和替代方案为空。",
                    "分区邻近只代表首个子组。",
                ],
            ),
            (
                "02   从组团到建筑",
                [
                    "原内核已有入口、场地、接触长度、",
                    "支撑跨距和四边留院。全层求解",
                    "在局部库存生成前已有一次粗排。",
                    "",
                    "但粗排仅作首轮提示。后续允许漂移，",
                    "且默认只在首次整层拼合预扣面积。",
                    "合格候选返回后再试墙线细化。",
                ],
            ),
            (
                "03   这次改了什么",
                [
                    "保持临床归属。公共图另建可走边。",
                    "让服务面上的全部子组服从分区、",
                    "进深和跨距。院心预留在求解前。",
                    "",
                    "粗排、拼合和复核都读形体条件。",
                    "后续调整守住已声明的轴向与院界。",
                    "最终仍按原入口的门、柱、行程验收。",
                ],
            ),
        ]
    ):
        x = 45 + 484 * i
        q.rect(x, 225, 461, 346, "#F1F6F5")
        lines(x + 23, 268, ["+" + title, *rows], 422, 20, 36)
    lines(
        54,
        643,
        [
            "+何时局部修，何时回整层",
            "孤立夹缝先改相关墙线，再重排涉事组团及其相邻接口。局部求解保留其余单元，跨组团或断面冲突才换整层组合。",
            "相同的 5 次拼合预算内允许更换局部库存。若粗排本身不可行，后续精排没有起点。UNKNOWN 只说明预算耗尽。",
            "",
            "+相同输入，分开验证",
            "中型 300 床委托的首层，86 个房间，9 项行程，西侧公众、北侧医护、南侧补给和收运。参考柱跨 8 米，楼面 1500 至 2500 ㎡。",
            "09 的真实意图是对照。所有新组织由研究者给出条件，未调用模型。保留 Frequency 候选和原房间策划值，未指定最终坐标。",
        ],
        1410,
        20,
        40,
    )
    end(
        "04 是另一道 88 间题。经核对，8 × 14 米院对应 perimeter23a，不能与 axial53a 当作同种子对照。本次不使用其坐标。"
    )


def cap():
    start(
        "剖开失败",
        "组团能放下，房间拼合仍可能撑破楼面",
        "按试排当时的轴线矩形统计。以下各列使用同一时点，未计外墙。整层上限为 2500 ㎡。待修候选只作诊断。",
    )
    for j, (k, idx) in enumerate([("03b", 2), ("03a", 3), ("05a", 3), ("05b", 4)]):
        a = A[k]["passes"][idx]["sizes"]
        y = 254 + j * 91
        q.text(48, y + 24, k + "    " + titles[k], 18, ink, True, 293)
        u = 360
        for x, col in zip(a["distribution"], ["#81C8B6", "#C1B5DC", "#D3E8F6"]):
            q.rect(u, y, x * 0.28, 35, col)
            q.text(u + x * 0.14, y + 23, f"{x:.0f}", 15, ink, True, x * 0.28 - 3, 1)
            u += x * 0.28
        q.text(1445, y + 24, f"{a['occupied']:.1f} ㎡", 20, ink if j == 0 else brown, True, 128, 2)
    q.line(1060, 223, 1060, 582, brown, 1.3)
    q.text(1060, 212, "楼面上限", 15, brown, True, 104, 1)
    q.text(
        354,
        608,
        "从左至右为公共节点、后台主干和其余单元。03b 第三次拼合，03a 与 05a 第四次，05b 第五次。",
        17,
        grey,
    )
    lines(
        48,
        680,
        [
            "+不合格候选的具体矛盾",
            "03a 的护理与收运之间有未安排的内缝，局部重排也未消除。05a 的医护主干为 28.8 × 18 米。05b 在补给范围内找不到可落柱的墙。",
            "核对代码发现，09 默认只在首次拼合预扣整层楼面，后台只有限制面积与宽深比。后续组合可能在局部调整之前已经远超楼面。",
            "",
            "+同预算测试两种干预",
            "06a 开启全部拼合轮次的楼面预扣，06b 再限定后台横跨为半个参考跨，06c 将两项用于入口院。未取得合格整层，半跨还使双段街粗排限时。",
            "不能把这两项作为所有建筑的默认限制。下一轮回到原预算和原面积策略，改测公共分支和组团侧向。",
        ],
        1410,
        19,
        39,
    )
    end("上图是中间证据。03b 最终计墙面积为 2496.392 ㎡，另外三版均未通过独立验收，没有拿粗排充作最终平面。")


def table(keys, label):
    start(
        "可复核记录",
        label,
        "预算按确定性求解时间配置，耗时列为本机实际秒数。不可行和预算内未取得解分列。所有行均使用同一组团变体。",
    )

    def row(y, cols, col=ink, b=False):
        X = [48, 148, 463, 635, 839, 1293, 1484]
        for j, text in enumerate(cols):
            q.text(X[j], y, text, 18, col, b, X[j + 1] - X[j] - 14)

    row(224, ["试验", "结构意图", "到医技路径", "组团粗排", "精排与复核", "总耗时"], teal, True)
    for j, k in enumerate(keys):
        t = T[k]
        e = t["errors"]
        m = A[k]
        state = {"INFEASIBLE": "不可行", "UNKNOWN": "预算内未知"}.get(t["coarse"]["status"], "已生成")
        stage = (
            "未启动"
            if t["mode"] == "macro" or "boxes" not in t["coarse"]
            else (
                "通过"
                if not e
                else {
                    "enclosure": "围合有缺口",
                    "post/geometry review": "未通过柱网或几何",
                    "UNKNOWN": "预算内未知",
                    "INFEASIBLE": "末次组合不可行",
                }.get(e[1] if e[0] == "search budget" else e[0], " / ".join(e[:3]))
            )
        )
        if "plan" in m:
            stage += f"   ·   86 间   /   {m['plan']['gross']:.1f} ㎡"
        y = 268 + j * 49
        if j % 2 == 0:
            q.rect(40, y - 29, 1437, 44, "#F2F6F6")
        row(
            y,
            [k, titles[k], str(len(t["paths"])), state, stage, f"{m['seconds']:.2f} s"],
            brown if e else ink,
        )
    end(
        "路径是主厅至医技的公共图简单路径数。完整方案另核对实门。末次组合无解不代表整个任务无解。全部试排见同编号 JSON。"
    )


def crosscheck():
    start(
        "反向检验",
        "外科北置有合格解，求解器这次却漏掉了",
        "07a 和 07b 仅外科跨侧条件相反。将两张已完成平面分别交给 measure，不做挪墙、不做再生成。",
    )
    for j, (k, title) in enumerate([("03b", "从零复算的原案"), ("07a", "新求解的南侧案")]):
        x = 45 + 728 * j
        t = T[k]
        q.text(x + 12, 226, k + "    " + title, 24, teal, True)
        q.plan(t, x, 247, 687, 439)
        r = t["result"]["plan"]["boxes"]
        y0, y1 = (r["TRIAGE"][i] for i in (1, 3))
        su = [z for z, v in p["rooms"].items() if v["service"] == "SU"]
        lo = min(r[z][1] for z in su)
        hi = max(r[z][3] for z in su)
        a = load("cross-check.json")
        lines(
            x + 8,
            722,
            [
                f"+外科整体 Y {lo:.1f} 至 {hi:.1f} m，分诊轴 Y {y0:.1f} 至 {y1:.1f} m",
                "按 07a 南置验收       " + ("拒绝，组团跨侧" if a[k + "-counter"] else "通过"),
                "按 07b 北置验收       " + ("拒绝，组团跨侧" if a[k + "-elbow"] else "通过"),
            ],
            678,
            20,
            36,
        )
    lines(
        48,
        884,
        [
            "07b 第三次试排在补给、耳鼻喉与检验之间出现 60.72 ㎡ 空隙，第四次仍有空隙，末次选项不可行。",
            "原案证明北置存在合法解。固定库存与有限组合搜索会漏解，应优先让失败接口回到整层重新协调。",
        ],
        1400,
        20,
        37,
    )
    end("反向验收不作为 07b 的生成结果。两张完成图均来自原入口从零计算，既有坐标只进入本页的独立验收。")


def rejected():
    start(
        "失败现场    /    不可选用",
        "保留实际房间试排，定位失败发生在哪里",
        "以下取自同编号 JSON 的 position.boxes。三图都没有通过整层验收。缺少最终门表和柱网，不能作完成平面。",
    )
    for j, (k, idx, title, rows) in enumerate(
        [
            (
                "03a",
                3,
                "医技强制东接",
                ["护理与收运界面有 25.41 ㎡ 内缝。", "局部重排没有解决。", "轴向可行不保证围合可行。"],
            ),
            (
                "07b",
                2,
                "外科北置",
                ["补给、耳鼻喉与检验之间有内缝。", "其中一处 60.72 ㎡。", "换库存后仍没找到北置解。"],
            ),
            (
                "08a",
                4,
                "药事庭廊",
                ["围合后仍有柱跨冲突。", "试排覆盖也超过楼面上限。", "联廊和组件必须再协调。"],
            ),
        ]
    ):
        x = 43 + j * 481
        e = T[k]["result"]["search"]["events"][idx]
        r = e["position"]
        q.text(x + 8, 232, k + f"    第 {idx+1} 次拼合   /   " + title, 20, brown, True, 449)
        q.plan(dict(T[k], coarse=r), x, 248, 469, 444, detail=False)
        area = A[k]["passes"][idx]["sizes"]["occupied"]
        lines(x + 9, 741, [f"+初始覆盖 {area:.1f} ㎡", *rows], 455, 18, 38)
    end("轴线矩形表示尚未验收的真实组合。空白可能是未安排的空洞或外部场地，绿色院心另有四边预留要求。")


def distribution():
    start(
        "功能分配    /    原案与新案",
        "公共空间增量主要去了药事，主厅反而缩小",
        "用同一批房间的净面积复核用途。左表按原服务编码汇总，右表只统计四个公共节点。共同的计量单位为平方米。",
    )

    def total(k, ids):
        return sum(T[k]["result"]["check"]["areas"][s] for s in ids)

    from .plans10 import services

    groups = {
        a: [k for k, r in p["rooms"].items() if r["service"] == a]
        for a in dict.fromkeys(r["service"] for r in p["rooms"].values())
    }

    def chart(x, rows, labels, heading):
        for i, h in enumerate([heading, "原案 03b", "新案 07a", "净变化"]):
            q.text(x + [0, 260, 410, 550][i], 240, h, 19, teal, True, 170)
        for j, (a, ids) in enumerate(rows.items()):
            y = 286 + j * 43
            if not j % 2:
                q.rect(x - 6, y - 28, 671, 41, "#F3F7F6")
            old = total("03b", ids)
            new = total("07a", ids)
            q.text(
                x,
                y,
                labels.get(a, a) + (f"  ·  {len(ids)} 间" if heading == "服务组" else ""),
                18,
                ink,
                True,
                218,
            )
            for i, v in enumerate([old, new, new - old]):
                q.text(
                    x + [260, 410, 550][i],
                    y,
                    f"{v:.1f}" if i < 2 else f"{v:+.1f}",
                    19,
                    teal if i == 2 else ink,
                )

    chart(54, groups, services, "服务组")
    chart(798, {k: [k] for k in T["07a"]["concept"]["hierarchy"]}, names, "公共节点")
    lines(
        797,
        530,
        [
            "+从真实使用看取舍",
            "主厅要同时承接登记、导诊和药事分流。面积缩小后，需要补验高峰排队。",
            "药事公共节点还连接取药等候。两者能否分工，需明确柜台与等候方式。",
            "",
            "+从建筑形体看取舍",
            "新案把治疗护理放在外科以南，影像与采血沿医技支路展开。",
            "东侧收运末端仍外挑。侧向接口只能组织相对位置，不能保证完整立面。",
            "",
            "+本轮能证明的范围",
            "改动 Layout 已能重新组织同一栋楼，但合格方案仍共享一套公共关系。",
            "有环路的可走庭廊尚未完成房间级验收，不能据此声称选型已自动化。",
        ],
        666,
        19,
        37,
    )
    end("公共节点与房表分开统计。组团内部交通、后台主干、墙体均未计入两表，因此两表之和与计墙面积不同。")


def render():
    full(
        "07a",
        "首层方案   /   外科南置，医技沿分诊东端向南展开",
        "西侧到达，经东西分诊轴分发至外科、耳鼻喉与东侧内科。医技患者沿南向分支进入治疗、采血和检查。",
    )
    paired(
        "03b",
        "07a",
        "同一公共树，科室分区与入口位置发生变化",
        "两图按同一场地比例绘出。诊疗房表、组团、来向、面积区间及候选先验相同。图上方为北。",
        [
            "外科从北侧转到南侧，耳鼻喉移到北侧。主入口西移，药事公共节点从 21.3 增至 72.0 ㎡，到达厅从 103.1 降至 78.4 ㎡。",
            "主次结构仍是同一棵树。东侧收运末端仍有突出，内科候诊面积较大，取药等候与药事公共区是否重复需要复核。",
            "新案没有未分配内缝，但不能据此认定外轮廓、服务效率或柱网最优。临床标本跨区路径不在本轮验收范围。",
        ],
    )
    full(
        "03b",
        "对照   /   原机制从零复算",
        "平面指纹与 09 中型第 2 次任务一致。外科在分诊北面，耳鼻喉在南面，药事与主厅形成较短的西侧支路。",
    )
    crosscheck()
    distribution()
    explain()
    trials(matrix)
    matrix(
        [
            ("04e", "分诊与医技同向", ["东西向连续分发，主厅在西。", "05a 进入精排，未通过。"]),
            ("04f", "分诊南北，医技东西", ["沿分诊轴转向检查与治疗。", "仅测试粗排。"]),
            ("06b", "双段街加后台半跨", ["同一粗排预算未取得解。", "不能判定整体不可行。"]),
            ("06c", "入口院加后台半跨", ["粗排可行，精排限时。", "容量控制未带来合格解。"]),
        ],
        "公共骨架方向与后台横跨分别进入求解",
        "04e 与 04f 采用不同轴向、组团进深和整层范围。06a 与 04e 的粗排相同，容量预扣从精排起生效。",
    )
    cap()
    rejected()
    matrix(
        [
            ("07a", "医技南折，外科南置", ["粗排后继续到房间级。", "完整结果见首页。"]),
            ("07b", "只把外科移到北侧", ["粗排可放下。", "本次精排未通过。"]),
            ("07c", "医技南折并增设庭廊", ["医技路径由一条变为两条。", "柱网、围合相继失败。"]),
        ],
        "主轴从东接改为南折，分区影响全层",
        "三图均为此次求解得到的粗排。07a 与 07b 是单变量对照。07c 另改轴向要求和环路，不能分离每一项的贡献。",
    )
    matrix(
        [
            ("08a", "保留南置，药事侧院", ["主厅至药事增加一条路径。", "到医技仍有一条路径。"]),
            ("08b", "保留南置，入口侧院", ["主厅至分诊增加一条路径。", "到医技有两条路径。"]),
        ],
        "院廊服务哪个分支，决定绕行是否有用",
        "两案都只完成组团粗排。08a 柱跨未通过，08b 第四次拼合出现内缝，末次组合无解。",
    )
    for k in ("08a", "08b"):
        if "plan" in A[k]:
            full(k, titles[k], "四边预留仅作室外开敞空间。通行检查按实际室内接口重建，庭院不作为交通捷径。")
    keys = list(A)
    table(keys[:13], "第一至第四轮    /    可比性与宏观意图")
    table(keys[13:], "第四至第八轮    /    逐次验收")
    q.c.save()
    raw = buf.getvalue()
    doc = pymupdf.open(stream=raw, filetype="pdf")
    for page in doc:
        assert all(
            min(x, y) >= -2 and u <= 1522 and v <= 1052 for x, y, u, v, *rest in page.get_text("blocks")
        ), page.number
    print("pages", len(doc), "bytes", len(raw))
    return raw, doc


if __name__ == "__main__":
    folder = W / (sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].isalnum() else "qaFinal")
    raw, doc = render()
    folder.mkdir(exist_ok=True)
    with (folder / "preview.pdf").open("xb") as fp:
        fp.write(raw)
    for page in doc:
        page.get_pixmap(matrix=pymupdf.Matrix(0.68, 0.68)).save(str(folder / f"p{page.number+1}.png"))
