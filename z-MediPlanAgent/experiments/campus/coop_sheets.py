"""08. Build from immutable CLI ledgers only. A block reservation is never a final drawing."""

import re
from hashlib import sha256
from reportlab.lib.colors import HexColor
from .concept_atlas import TEAL, NAVY, GREY, INK, MINT, RED, GOLD, ICE, LILAC, HEIGHT, YELLOW
from .layer_sheets import Sheets
from .coop_audit import history
from .coop_run import BATCH, load
from layout_engine.validation import fingerprint

LABELS = {"large": "综合门诊", "medium": "多科门诊", "small": "社区诊所"}
LIGHT = "#F0F5F4"
WARM = "#FFE2D9"
NAMES = {"main": "公众", "staff": "员工", "logistics": "补给", "waste": "污物"}
DIR = {"W": "西", "N": "北", "E": "东", "S": "南"}


def clip(s, length):
    s = " ".join(s.split())
    return s[:length].rstrip("，、。") + ("…" if len(s) > length else "")


def sources(label):
    folder = BATCH / label
    r = load(folder / "ledger.json")
    path = folder / "repair" if (folder / "repair").exists() else folder
    db = path / "project.sqlite3"
    assert sha256(db.read_bytes()).hexdigest() == r["database"]
    h = history(path)
    p = load(folder / "input.json")["project"]
    assert r["project"] == fingerprint(p) == load(BATCH.parent / "05-1223" / label / "preflight.json")["project"]
    return p, r, h, path if path != folder else folder / "cold"


class Book(Sheets):
    def __init__(self, dst):
        super().__init__(dst)
        self.pdf.setTitle("08   从自主构思到试排反馈")
        self.pdf.setAuthor("MediPlan")
        self.patterns = load(BATCH / "training.json")["patterns"]

    def header(self, title, scope):
        self.page += 1
        self.text(44, 42, "MEDIPLAN    /    08      多智能体自主构思与拓扑—几何双向协同", 15, TEAL, "bd")
        self.text(1638, 42, f"2026.12.23      /      同题冷启动       {self.page:02}", 15, GREY, "bd", "right")
        self.text(44, 95, title, 32, NAVY, "bd")
        self.text(1638, 94, scope, 16, GREY, "cn", "right", 660)
        self.line(44, 119, 1638, 119, TEAL, 1.6)

    def tag(self, x, y, t, col=TEAL, w=660):
        self.text(x, y, t, 18, col, "bd", limit=w)

    def site(self, s, x, y, w, h, boxes=None, nodes=None, focus=(), outline=None):
        boundary = s["boundary"]
        high = max(a[1] for a in boundary)
        right = max(a[0] for a in boundary)
        k = min((w - 100) / right, (h - 72) / high)

        def xy(a, b):
            return x + w / 2 + (a - right / 2) * k, y + h / 2 + (high / 2 - b) * k

        def poly(data, col, fill, width):
            c = self.pdf
            q = c.beginPath()
            for j, point in enumerate(data):
                u, v = xy(*point)
                (q.lineTo if j else q.moveTo)(u, HEIGHT - v)
            q.close()
            c.setLineWidth(width)
            c.setStrokeColor(HexColor(col))
            c.setFillColor(HexColor(fill))
            c.drawPath(q, stroke=1, fill=1)

        poly(boundary, "#C48259", "#FFF9EF", 1.1)
        self.pdf.setDash(5, 3)
        poly(s["buildable"], "#8FABA3", "#F5F8F7", 1)
        self.pdf.setDash()
        if outline:
            poly(outline["envelope"]["vertices"], NAVY, ICE, 1.6)
            for e in outline["entry_faces"]:
                u, v = xy(*e["point"])
                self.rect(u - 4, v - 4, 8, 8, RED)
                if e["id"] == "gate/main":
                    self.line(u - 61, v, u, v, RED, 2)
                    self.text(u - 64, v + 4, "主门", 12, RED, "bd", "right")
        if boxes:
            grouped = {}
            for n, meta in nodes.items():
                grouped.setdefault(meta["group"], []).append(n)
            for a, b in boxes.items():
                u, v = xy(b[0], b[3])
                ww = (b[2] - b[0]) * k
                hh = (b[3] - b[1]) * k
                group = nodes.get(a, {}).get("group")
                pub = group == "public"
                marked = a in focus
                fill = WARM if marked else MINT if pub else LILAC if group == "back" else ICE
                self.rect(u, v, ww, hh, fill, RED if marked else NAVY, 1.3 if marked else 0.62)
                names = [n for n in grouped.get(a, []) if not n.startswith("_")]
                name = a if not names else names[0] + ("+" if len(names) > 1 else "")
                self.text(
                    u + ww / 2,
                    v + hh / 2 + 3,
                    name,
                    min(12, hh - 2),
                    RED if marked else NAVY,
                    "bd",
                    "center",
                    max(ww - 2, 3),
                )
        for key, (side, point) in s["approach"].items():
            u, v = xy(*point)
            dx, dy = dict(W=(-26, 0), E=(26, 0), N=(0, -20), S=(0, 20))[side]
            self.rect(u - 3, v - 3, 6, 6, GOLD)
            self.text(u + dx, v + dy + 4, NAMES[key], 12, GOLD, "bd", "center")
        self.text(x + w - 36, y + 28, "北 ↑", 13, GREY, "bd", "right")

    def first(self, records):
        self.header("一次真实委托能走到哪一步", "三份冻结任务    /    四个真实角色    /    每题最多两个试排版本")
        count = sum(q[1]["accepted"] for q in records.values())
        self.text(44, 188, f"{count} / 3", 48, TEAL, "bd")
        self.text(210, 181, "取得正式交付回执", 23, NAVY, "bd")
        self.text(
            1638, 180, "只有 Lead 选案、handoff 同版导出且独立复核通过，才计入正式交付。", 17, INK, "cn", "right"
        )
        for x, t in zip(
            [52, 306, 508, 715, 923, 1144, 1335],
            ["原任务", "06", "07", "08 图谱", "Layout 试排", "模型步数", "08 交付状态"],
        ):
            self.tag(x, 248, t)
        for j, (label, (p, r, h, path)) in enumerate(records.items()):
            y = 286 + 71 * j
            self.rect(44, y - 15, 1594, 61, LIGHT if j % 2 == 0 else "#FAFBFB")
            for x, t in zip(
                [52, 306, 508, 715, 923, 1144, 1335],
                [
                    LABELS[label] + f"  /  {r['rooms']} 间",
                    "正式交付" if label == "small" else "离线有图",
                    "离线细化",
                    str(len(r["designs"])) + " 版",
                    str(len(r["revisions"])) + " 版",
                    f"{r['requests']} / 68",
                    "正式交付" if r["accepted"] else "受阻，未出正式图",
                ],
            ):
                self.text(
                    x,
                    y + 23,
                    t,
                    18,
                    TEAL if x == 1335 and r["accepted"] else RED if x == 1335 else INK,
                    "bd" if x in (52, 1335) else "cn",
                )
        self.tag(44, 540, "为何重做整楼构思")
        self.paragraph(
            44,
            584,
            745,
            "07 调整了各组团的外墙和进深，旧图中 CT、DR 机房和控制室仍分处不同位置，西侧主门前的退进也没有入口设计依据。08 从原房表和来向重启，先让角色讨论配对、候诊分配、入口与后场，再决定房间几何。",
            18,
            32,
        )
        self.tag(44, 772, "88 间的反馈经过了哪一层", RED)
        self.paragraph(
            44,
            816,
            745,
            "第一次试排把影像与内科组退回。第二版改变了公共分支和入口，但两处局部后检仍失败。用原请求重放，发现必需服务关系和安静候诊冲突。这个信号在原反馈中只剩组名，Topology 因而改了别的层级。",
            18,
            32,
        )
        self.paragraph(
            44,
            1014,
            742,
            "下文的高亮组团是送审时的预留或冲突对象。标有正式交付的图页才表示已按真实门表和冻结行程通过检查。",
            15,
            26,
        )
        p, r, _, _ = records["large"]
        self.tag(869, 540, "07   /   88 间旧轮廓与实际入口", GREY)
        self.site(
            r["requirements"][0]["site"],
            843,
            563,
            789,
            480,
            outline=load(BATCH.parent / "07-1223/r5/comparison.json")["large"]["after"],
        )
        self.text(1239, 1080, "红点为原出入口，金色为任务来向。旧轮廓只在本页回看。", 15, GREY, "cn", "center")
        self.footer("06 与 07 的几何未参与 08 求解。三题分别建库，真实调用均使用 Tokease。")

    def prior(self):
        self.header(
            "怎样从真实标注得到六类组织线索", "训练分区 88 份平面标注    /    第三章六类组织    /    特征可重叠"
        )
        hints = [
            "大厅直接连接至少三类服务范围",
            "厅廊子图中出现三向以上的走廊分支",
            "标注中明确命名医疗街",
            "至少两段公共交通靠近标注庭院",
            "相邻公共段服务的非空范围互不重叠",
            "公共分支各自服务一个范围中的多个房间",
        ]
        for j, (k, row) in enumerate(self.patterns.items()):
            x = 44 + (j % 2) * 815
            y = 160 + (j // 2) * 229
            self.rect(x, y, 775, 207, LIGHT)
            self.text(x + 22, y + 44, row["name"], 23, NAVY, "bd")
            self.text(x + 748, y + 44, f"{row['matched']} / {row['train']}  份", 18, TEAL, "bd", "right")
            self.rect(x + 24, y + 68, 721, 4, "#DCEAE5")
            self.rect(x + 24, y + 68, 721 * row["matched"] / row["train"], 4, TEAL)
            self.text(x + 23, y + 109, hints[j], 16, GREY)
            self.paragraph(x + 23, y + 150, 712, row["rule"], 17, 28)
        self.tag(44, 900, "采用方式")
        self.paragraph(
            44,
            945,
            755,
            "Analyst 读取任务场地与需求，Topology 通过 consult_access 取得同版的六类摘要和直接连通候选，比较至少两种组织。类型只供解释，实际几何由公共节点、组团归属和操作关系决定。",
            17,
            29,
        )
        self.tag(860, 900, "证据边界")
        self.paragraph(
            860,
            945,
            770,
            "六类特征由图关系与标注几何近似提取，不能当作互斥类型标签或优劣排名。Frequency 衡量直接连通倾向。将门厅代理 FOY 绑定到主厅，对未落到具体节点的 SPINE 不施加临面偏好。",
            17,
            29,
        )
        self.footer("原始标注与逐样本核对表保留在本地。没有外发案例图、名称、绝对坐标或历史方案。")

    def rank_page(self):
        self.header("排序改变了这次几何选择吗", "事后离线对照    /    同一图谱、同一局部候选池与同一求解预算")
        self.paragraph(
            44,
            179,
            1540,
            "固定智能体已经形成的图谱与取舍，只改变首轮精排中已采纳候选的临面权重。排序时按先验分数降序，同分依提交顺序。等权时每项取 120。两组共用一次生成的局部候选，单线程求解，确定性时限均为 4。",
            18,
            32,
        )
        for j, label in enumerate(["medium", "small"]):
            z = load(BATCH / label / "ranking.json")
            x = 44 + 814 * j
            self.rect(x, 290, 774, 512, LIGHT)
            self.tag(x + 25, 342, LABELS[label] + "   /   种子 " + str(z["ranked"]["seed"]))
            for k, key in enumerate(["ranked", "neutral"]):
                t = z[key]
                y = 407 + k * 142
                self.text(x + 26, y, "分数排序" if k == 0 else "等权对照", 17, NAVY, "bd")
                self.text(
                    x + 27, y + 36, "     ".join(e + " × " + str(a) for e, a in t["rank"]), 15, INK, limit=710
                )
                reason = (
                    "通过首轮几何复核"
                    if not t["errors"]
                    else "围合复核未过" if "enclosure" in t["errors"] else "未通过  " + str(t["errors"][:2])
                )
                self.text(
                    x + 27,
                    y + 72,
                    t["status"] + "    /    " + reason,
                    17,
                    RED if t["errors"] else TEAL,
                    "bd",
                    limit=705,
                )
            self.line(x + 27, 684, x + 742, 684)
            self.text(
                x + 27,
                725,
                "排序组" + ("复现" if z["ranked"]["reproduced"] else "未复现") + "正式首轮精排坐标",
                16,
                INK,
            )
            self.text(x + 27, 763, "候选池指纹  " + z["inventory"][:24], 14, GREY)
        self.tag(44, 882, "能确认的影响")
        self.paragraph(
            44,
            928,
            738,
            "46 间里，影像、采血和取药等候至入口厅的偏好排到挂号服务之前。两组都得到可行位置，只有分数排序通过此次围合检查。18 间也出现同样的围合差异，三个 SPINE 代理未落到具体走道。",
            17,
            30,
        )
        self.tag(858, 882, "不能外推的结论", RED)
        self.paragraph(
            858,
            928,
            756,
            "两组都保留了模型看到过的先验，不能估计完全关闭 Frequency 的效果。每题只比较一个种子的第一轮，也不能证明独立收益。88 间在精排前受阻，没有参与此项对照。",
            17,
            30,
        )
        self.footer("原始模型决策、正式回执均未改变。这里比较首轮试排，尚未经过后续墙线细化与选案。")

    def analysis(self, label, p, r):
        title = LABELS[label]
        d = r["requirements"][-1]
        s = d["site"]
        a = d["analysis"]
        self.header(
            f"{title}   /   场地与任务怎么读",
            f"Analyst    /    任务 r{d['rev']}    /    {r['rooms']} 间    /    {len(p['trips'])} 条指定行程",
        )
        self.site(s, 44, 145, 720, 473)
        self.tag(44, 646, "冻结输入    /    来向与规模")
        facts = "    ".join(NAMES[k] + " " + DIR[v[0]] for k, v in s["approach"].items())
        self.text(44, 691, facts, 18, INK)
        u = s["peak"]
        self.text(
            44,
            737,
            f"峰时 {u['peak_hour']} 人次    同时到达估计 {u['occupants']} 人    门厅策划 {u['lobby']} ㎡",
            17,
            INK,
        )
        seats = "    ".join(
            k + " " + v["name"] + " " + str(v["places"]) + " 座"
            for k, v in p["rooms"].items()
            if any(t in v["name"] for t in ("候诊", "等候"))
        )
        self.paragraph(44, 783, 713, seats or "座位数以冻结房表为准。", 16, 27)
        self.tag(44, 907, "复核时需要纠正的理解", RED)
        self.paragraph(
            44,
            952,
            707,
            {
                "large": "分析把 200 ㎡写成了硬条件。几何入口仍用弹性策划口径。候诊到诊室等三条服务被定为 must，比普通可达多出中转条件。",
                "medium": "分析文本混用了座位数和面积。上表按原始 places 字段取数。工作关系被模型提升为硬门时，仍需回查任务依据，不能当作通用规范。",
                "small": "小诊所允许共用候诊。是否能容纳陪同人、轮椅转向及家具仍需专项复核，面积筛查不能证明完整容量。",
            }[label],
            17,
            30,
        )
        for j, (key, t) in enumerate(
            [
                ("boundary", "边界与退让"),
                ("arrival", "来向分配"),
                ("workflows", "医疗使用"),
                ("assumptions", "假设与待查项"),
            ]
        ):
            y = 163 + j * 197
            self.tag(835, y, f"0{j+1}    {t}    /    分析摘录")
            self.paragraph(835, y + 38, 787, clip(a[key], 151), 16, 27)
        self.line(835, 919, 1638, 919)
        self.tag(835, 956, "写入任务书的房间对")
        req = d["requirements"]
        self.paragraph(
            835,
            994,
            790,
            "  ·  ".join(
                f"{e['a']}—{e['b']} {e['mode']}" + (" 必须" if e["level"] == "must" else " 偏好")
                for e in sorted(req, key=lambda e: e["level"])[:7]
            ),
            15,
            25,
        )
        self.footer(
            "右侧为 Analyst 写入的设计摘要节选，可能含未确认主张。门厅与普通房间面积由柱网、功能和行程协调。"
        )

    def topology(self, label, p, r, design):
        n = design["rev"]
        t = design["choice"]
        c = design["concept"]
        name = self.patterns.get(t["pattern"], {}).get("name", "自主组合")
        self.header(
            f"{LABELS[label]}   /   图谱 r{n}   ·   {name}",
            f"Topology    /    任务 r{design['source']['design_brief']}    /    构思 {design['binding'][:12]}",
        )
        self.tag(44, 162, "从入口到组团    /    左列为上级，右列为本段服务组")
        root = next(
            x["id"]
            for x in c["public"]
            if x["parent"] == "main" and (x["id"] == "main" or "main" not in {j["id"] for j in c["public"]})
        )
        nodes = c["public"] + c["back"]
        pitch = min(56, 494 / len(nodes))
        for j, z in enumerate(nodes):
            y = 186 + j * pitch
            incoming = "公众入口" if z["id"] == root else z["parent"]
            self.text(48, y + pitch * 0.6, incoming, 14, INK, "bd", limit=103)
            self.line(165, y + pitch * 0.5, 207, y + pitch * 0.5, TEAL, 1.5)
            self.text(199, y + pitch * 0.5 + 4, "›", 16, TEAL)
            self.rect(218, y, 381, pitch - 4, LILAC if "gates" in z else MINT)
            self.text(
                230,
                y + pitch * 0.6,
                z["id"] + "   " + clip(re.split("[（：:]", z["name"])[0], 16),
                15,
                NAVY,
                "bd",
                limit=350,
            )
            right = (
                "  ".join(NAMES[k] for k in z["gates"]) if "gates" in z else "  ".join(z["services"]) or "联络"
            )
            self.text(617, y + pitch * 0.6, right, 15, INK, "bd", limit=171)
        y = 720
        self.tag(
            44,
            y,
            f"参考柱距 {c['pitch']} m    /    "
            + ("候诊参与分配" if c["waiting"] == "distribute" else "安静候诊")
            + "    /    "
            + ("入口靠前" if design["coordination"]["entrance"] == "face" else "入口前场"),
        )
        self.paragraph(44, y + 39, 738, clip(design["coordination"]["reason"], 166), 16, 26)
        self.tag(44, 899, "调整依据" if design["responds"] else "整体取舍")
        self.paragraph(44, 936, 738, clip(design["decision"] if design["responds"] else t["reason"], 210), 16, 27)
        self.tag(836, 162, "对照方案")
        self.paragraph(836, 201, 791, clip(t["alternative"], 104), 16, 26)
        self.tag(836, 299, "Frequency   /   真实取舍与原始分数")
        for j, e in enumerate(design["review"]):
            y = 337 + j * 62
            take = e["action"] == "prefer"
            self.text(836, y, e["id"] + "    " + e["a"] + " — " + e["b"], 16, NAVY, "bd", limit=273)
            self.text(1138, y, f"{e['logit']:.4f}", 15, GREY)
            self.text(1253, y, "优先" if take else "拒绝", 15, TEAL if take else RED, "bd")
            self.text(836, y + 24, clip(e["reason"], 60), 14, INK, limit=785)
            self.line(836, y + 36, 1635, y + 36)
        self.tag(836, 977, "实际传入的软偏好")
        row = next((v for v in r["revisions"] if v["sources"]["ground_organization"] == n), None)
        text = "图谱未进入 Layout。"
        if row and row["attempts"]:
            z = row["attempts"][0]["attribution"]
            used = "、".join(e["id"] for e in z["weighted"] if e["role"] == "objective") or "无"
            text = (
                f"可映射到组团临面的候选为 {used}。"
                + ("已进入首轮精排目标。" if z["coordinate_attempted"] else "未进入精排，只有离线目标编译证据。")
                + "代理未落点或两端同组时不加临面代价。"
            )
        self.paragraph(836, 1016, 780, text, 16, 27)
        self.footer("高分候选可拒绝。临面是整组边界接触的软偏好，不能从中推断房间已开门或患者可穿行。")
