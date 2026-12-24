"""Individual case drawings, journeys and decision tables for atlas 09."""

from .layer_sheets import Sheets
from .coop_sheets import Book
from .concept_atlas import TEAL, NAVY, GREY, INK, RED, GOLD, LILAC, HEIGHT, ROUTES
from .campaign09 import BATCH, load
from .cards09 import details, crop, groups, GATE, USE
from tools.campus_patterns import TYPES
from tools.group_brief import ORG, STUDY
from .audit09 import history

LITE = "#EFF4F3"
DARK = "#1C4053"


def cut(txt, n):
    msg = " ".join(str(txt).split())
    return msg if len(msg) <= n else msg[:n].rstrip("、，。") + "…"


def tag(o):
    return TYPES.get(o.get("typology_review", {}).get("pattern"), ("未选类型",))[0]


def case(d):
    return d["p"]["commission"] + "    /    " + ("本地复算" if d["replay"] else "真实测试 " + d["label"][-1])


class CaseSheets(Sheets):
    def __init__(self, path):
        super().__init__(path)
        self.pdf.setTitle("09   自主需求策划与建筑整体组织")
        self.pdf.setAuthor("MediPlan")

    def header(self, title, scope):
        self.page += 1
        dest = "page_" + str(self.page)
        self.pdf.bookmarkPage(dest)
        self.pdf.addOutlineEntry(title, dest, level=0)
        self.text(44, 44, "MEDIPLAN     /     09       自主需求策划与建筑整体组织", 15, TEAL, "bd")
        self.text(
            1638, 44, f"2026.12.24     /     研究用概念设计      {self.page:02}", 15, GREY, "bd", "right"
        )
        self.text(44, 98, title, 32, NAVY, "bd", limit=930)
        self.text(1638, 96, scope, 17, GREY, "cn", "right", 630)
        self.line(44, 122, 1638, 122, TEAL, 1.6)

    def label(self, x, y, t, w=540, col=TEAL):
        self.rect(x, y - 15, 4, 17, col)
        self.text(x + 14, y, t, 18, col, "bd", limit=w - 16)

    def draw(self, d, left, top, w, h, *, simple=False, path=None, initial=None):
        q = initial or d["plan"]
        boxes = q["boxes"] if q else d["boxes"]
        if not boxes:
            if d["b"]:
                Book.site(self, d["b"]["context"], left, top, w, h)
            self.text(left + w / 2, top + h - 12, "没有可展示的几何结果", 18, RED, "bd", "center")
            return
        factor, xy = crop(boxes, left + 38, top + 28, w - 76, h - 56)
        small = simple or not q
        for k, r in boxes.items():
            x, y = xy(r[0], r[3])
            a, b = xy(r[2], r[1])
            name, col = details(d, k)
            self.rect(x, y, a - x, b - y, col, INK, min(2.5, factor * 0.13))
        if q:
            for u, v in q.get("columns", []):
                x, y = xy(u, v)
                z = 0.18 * factor
                self.rect(x - z, y - z, 2 * z, 2 * z, NAVY)
            for door in q["doors"]:
                j = door["axis"]
                u, v = xy(*door["point"])
                dx, dy = j * door["width"] * factor / 2, (1 - j) * door["width"] * factor / 2
                outer = door["kind"] == "interface"
                col = (
                    RED
                    if outer
                    else (
                        GOLD
                        if door["kind"] == "window"
                        else "#126FAF" if "patient" in door["roles"] else "#745091"
                    )
                )
                self.line(u - dx, v - dy, u + dx, v + dy, "#FFFFFF", 0.32 * factor)
                self.line(u - dx, v - dy, u + dx, v + dy, col, 0.17 * factor)
                if outer:
                    side = 1 if abs(boxes[door["a"]][j] - door["point"][j]) < 0.01 else -1
                    tx = u - (1 - j) * side * 16
                    ty = v + j * side * 12
                    self.rect(tx - 12, ty - 6, 24, 12, "#FFFFFF")
                    self.text(tx, ty + 3.5, GATE[door["b"][1:]], 10, RED, "bd", "center")
        if path:
            pts = [xy(*pt) for pt in path["points"]]
            for col, width in [("#FFFFFF", 5.4), (ROUTES[path["role"]], 2.7)]:
                for (a, b), (u, v) in zip(pts, pts[1:]):
                    self.line(a, b, u, v, col, width)
        for k, r in boxes.items():
            x, y = xy(r[0], r[3])
            a, b = xy(r[2], r[1])
            name, col = details(d, k)
            name = name.split("（")[0].split("(")[0].split("：")[0].split("，")[0]
            u, v = (x + a) / 2, (y + b) / 2
            width, height = a - x, b - y
            if path:
                if k not in {e.lstrip("$") for leg in path["legs"] for e in leg}:
                    continue
                z = min(width - 1, 40)
                self.rect(u - z / 2, v - 5, z, 10, "#FFFFFF")
                self.text(
                    u, v + 3, k if k in d["p"]["rooms"] else name, 9, NAVY, "bd", "center", max(z - 1, 1)
                )
            elif small:
                self.text(u, v + 3, name, min(14, height * 0.65), INK, "bd", "center", max(width - 2, 1))
            else:
                key = k if k in d["p"]["rooms"] else ""
                area = d["t"]["check"]["areas"][k]
                if width < height and width < len(name) * 9 and height > 42:
                    self.pdf.saveState()
                    self.pdf.translate(u, HEIGHT - v)
                    self.pdf.rotate(90)
                    self.text(0, HEIGHT - 2, name, 12, NAVY, "bd", "center", height - 6)
                    self.text(0, HEIGHT + 10, f"{key}  {area:.1f} ㎡", 10, INK, "cn", "center", height - 6)
                    self.pdf.restoreState()
                else:
                    self.text(u, v - 1, name, min(13, height * 0.37), NAVY, "bd", "center", max(width - 4, 1))
                    self.text(
                        u,
                        v + min(13, height * 0.34),
                        f"{key}  {area:.1f} ㎡",
                        min(10.5, height * 0.32),
                        INK,
                        "cn",
                        "center",
                        max(width - 3, 1),
                    )
        self.text(left + w - 30, top + 15, "北 ↑", 12, GREY, "bd", "right")

    def spine(self, d, x, y, w, hh):
        o = d["o"]
        rows = groups(d)
        if not rows:
            return
        self.label(x, y, tag(o) + "   /   交通层级及服务范围", w)
        y += 40
        step = min(42, (hh - 42) / len(rows))
        for u in rows:
            back = "gates" in u
            targets = [USE.get(v, v) for v in u["services"]] if not back else [GATE[v] for v in u["gates"]]
            src = "室外" if o["gates"]["main"] == u["id"] else u["parent"]
            self.rect(x, y - 18, w, step - 4, LILAC if back else "#DBF0EA")
            self.text(x + 8, y, src + " → " + u["id"], 13, NAVY, "bd", limit=w * 0.32 - 13)
            self.text(x + w * 0.32, y, u["name"].split("（")[0], 13, INK, limit=w * 0.32 - 5)
            self.text(x + w * 0.66, y, "、".join(targets) or "联络", 13, INK, "bd", limit=w * 0.34 - 8)
            y += step

    def study(self, d, no, why, action):
        p, r, o, s, b = (d[k] for k in ["p", "r", "o", "s", "b"])
        self.header(f"{no:02}    {p['commission']}   /   " + d["status"], case(d))
        self.label(44, 170, "委托范围与场地来向")
        self.paragraph(44, 209, 466, p["demand"], 16, 26)
        if b:
            Book.site(self, b["context"], 45, 345, 470, 300)
        else:
            from layout_engine.site import anchors, approach_face

            st = p["layout_site"]
            Book.site(
                self,
                dict(
                    boundary=st["boundary"]["polygon"]["exterior"],
                    buildable=st["buildable_areas"][0]["polygon"]["exterior"],
                    approach={k: ["WSEN"[approach_face(p, k)], pt] for k, pt in anchors(p).items()},
                ),
                45,
                345,
                470,
                300,
            )
        self.text(44, 671, "场地与入口来向为匿名模拟条件，房间位置由本题生成。", 14, GREY, limit=460)
        if o:
            self.spine(d, 550, 170, 464, 490)
            self.label(1056, 170, "整层组织与房间" if d["plan"] else "预留位置   /   不代表完整平面")
            self.draw(d, 1046, 215, 595, 433, simple=True)
            self.paragraph(1058, 675, 568, cut(o["typology_review"]["reason"], 55), 15, 22)
        else:
            self.label(574, 170, "未完成的交接", 650, RED)
            for j, (k, t, e, msg) in enumerate(r["errors"][:6]):
                y = 238 + j * 67
                self.text(574, y, k + "   /   " + t, 15, TEAL, "bd")
                self.text(574, y + 25, e + "    " + cut(msg, 75), 16, INK, limit=1020)
        self.line(44, 730, 1638, 730)
        self.label(44, 777, "策划依据与假设")
        if b:
            cap = p["brief"]
            self.text(
                44,
                820,
                f"{len(p['rooms'])} 间    /    峰时 {cap['peak_hour']} 人次    /    到达停留 {cap['dwell_minutes']} 分钟",
                18,
                NAVY,
                "bd",
                limit=470,
            )
            self.paragraph(44, 865, 464, cut(b["analysis"]["assumptions"], 178), 15, 24)
            self.text(44, 1070, f"按本轮输入计算，门厅同时停留约 {cap['occupants']} 人。", 15, GREY)
        else:
            self.paragraph(
                44,
                820,
                465,
                "任务中没有房表。本轮生成的分析草稿未获工具接受，数据库仅有空委托。重试无进展后，实验执行端主动终止，未取得 Lead 完成回执。",
                17,
                30,
            )
        self.label(550, 777, "诊断与变化")
        self.paragraph(550, 824, 470, why, 17, 30)
        self.label(1056, 777, "保留与待解决")
        self.paragraph(1056, 824, 564, action, 17, 30)
        if d["replay"]:
            note = f'本地离线    /    {d["label"]}    /    原组织 r{d["s"]["sources"][ORG]}    /    {d["replay"]}    /    本次没有调用模型，没有正式选案。'
        else:
            note = f"模型请求 {r['requests']} 次    /    已回传用量 {r['usage']['total_tokens']:,} tokens    /    总耗时 {r['elapsed']:.0f} 秒    /    {d['label']}    /    版本摘要 {r['database'][:16]}"
        self.footer(note)

    def drawing(self, d):
        p, b, o, t = d["p"], d["b"], d["o"], d["t"]
        ck = t["check"]
        self.header(
            p["commission"] + "    /    " + d["status"],
            f"{tag(o)}    ·    {len(p['rooms'])} 间    ·    外墙包络 {ck['footprint']:.1f} ㎡",
        )
        self.draw(d, 35, 154, 1192, 922)
        self.label(1256, 177, "原组织意图", 380)
        self.paragraph(1256, 220, 370, cut(o["typology_review"]["whole"], 78), 16, 26)
        self.label(1256, 400, "四类实际入口", 380)
        for j, (k, g) in enumerate(d["q"]["entrances"]["gates"].items()):
            self.text(
                1256,
                444 + 34 * j,
                GATE[k]
                + "    "
                + dict(W="西", N="北", S="南", E="东")[g["side"]]
                + f"侧    横向偏移 {g['lateral']:.1f} m",
                16,
                INK,
            )
        self.paragraph(
            1256, 606, 362, "偏移按门中心与同侧室外来向的平行投影计算。车行、雨棚和无障碍到达需另核。", 15, 24
        )
        self.label(1256, 738, "图例与尺度", 370)
        for j, (col, msg) in enumerate(
            [
                ("#A5DCCA", "公共交通"),
                ("#FFDF99", "候诊等候"),
                ("#D9CFEC", "工作及收运交通"),
                ("#126FAF", "患者通行"),
                ("#745091", "受控门"),
                (GOLD, "服务窗"),
                (NAVY, "墙柱"),
            ]
        ):
            y = 778 + 31 * j
            self.rect(1256, y - 12, 18, 13, col)
            self.text(1287, y, msg, 15)
        self.text(1256, 1030, f"参考柱距 {d['plan']['reference_pitch']} m，室内标注净面积。", 15, GREY)
        self.footer("按实际几何等比绘制    /    方案指纹 " + ck["plan_id"][:24] + "    /    " + case(d))

    def journeys(self, d):
        q = d["q"]
        self.header("门位和室内行程   /   四类使用者", case(d))
        for j, (role, name) in enumerate(
            [("patient", "患者"), ("staff", "医护"), ("logistics", "清洁补给"), ("waste", "污物转运")]
        ):
            key, row = max(
                ((k, v) for k, v in q["journeys"].items() if v["role"] == role),
                key=lambda x: len(x[1]["legs"]),
            )
            x = 45 + (j % 2) * 810
            y = 165 + (j // 2) * 480
            self.label(x, y, name + "    /    " + key, 740, ROUTES[role])
            self.draw(d, x + 24, y + 18, 690, 370, path=row)
            trips = next(t for t in d["p"]["trips"] if t["id"] == key)
            steps = [d["p"]["rooms"][k]["name"] for k in trips["stops"] if k != "@"]
            self.paragraph(x, y + 414, 762, " → ".join(steps), 15, 23)
        self.footer(
            "各取一条已核实的多站行程。线段经门中心示意，窗口停在患者侧。共享空间与时序交叉仍需复核。"
        )

    def sessions(self, d):
        o, r, p = d["o"], d["r"], d["p"]
        f = BATCH / d["label"]
        h = history(f)
        versions = [(n, v) for (k, n), v in h.items() if k == STUDY]
        self.header("从组织构思到版本回执", case(d))
        for j, (n, v) in enumerate(versions[:2]):
            x = 44 + 802 * j
            a = h[ORG, v["sources"][ORG]]["intent"]
            design = a["typology_review"]
            self.label(x, 177, f"组织 r{v['sources'][ORG]}    →    布局 r{n}      /     " + tag(a), 750)
            self.paragraph(x, 217, 747, "取舍    " + cut(design["alternative"], 92), 15, 22)
            self.paragraph(x, 299, 747, "组团    " + cut(design["groups"], 90), 15, 22)
            self.paragraph(x, 375, 747, "科内    " + cut(design["inside"], 90), 15, 22)
            z = next((u["solver"] for u in v["search"] if "boxes" in u["solver"]["coarse"]), None)
            if z:
                self.draw(
                    d | dict(o=a, z=z, boxes=z["coarse"]["boxes"], plan=None),
                    x + 70,
                    436,
                    614,
                    350,
                    simple=True,
                )
            self.text(x, 823, "组团预排    /    只表示预留位置与服务层级", 15, GREY, "bd")
            t = v["trials"][0]
            self.text(
                x,
                859,
                f"种子 {t['control']['seed']}    ·    {t['seconds']:.1f} 秒    ·    "
                + ("未通过" if t["errors"] else "实门与几何通过"),
                16,
                NAVY,
                "bd",
            )
            for k, u in enumerate(v["report"][0]["attempts"][:2]):
                phases = [
                    str(step["errors"][0]) if step["errors"] else step["status"]
                    for step in u.get("steps", [])
                ]
                self.text(
                    x,
                    898 + k * 35,
                    "分组 "
                    + str(u["variant"])
                    + "     "
                    + u.get("coarse", "未编译")
                    + "     "
                    + ("  /  ".join(phases) or cut(u["errors"], 70)),
                    14,
                    INK,
                    limit=744,
                )
            if v["response"]:
                fb = v["response"][0]["feedback"]
                if isinstance(fb, dict):
                    self.paragraph(
                        x,
                        978,
                        750,
                        "复核    "
                        + cut(
                            fb.get("advice", "") + "  " + str(fb.get("groups", []) + fb.get("gaps", [])), 112
                        ),
                        15,
                        24,
                    )
        if len(versions) == 1:
            self.label(857, 177, "首次提交的图谱与诊疗联系", 700)
            self.spine(d, 857, 240, 720, 510)
            self.paragraph(857, 806, 687, cut(o["coordination"]["reason"], 150), 17, 27)
        self.footer(
            "UNKNOWN 表示预算内未取得解。INFEASIBLE 仅指当次条件组合。enclosure 为围合检查，post/geometry review 包含柱网与实际几何核验。"
        )

    def priorities(self, d):
        r, p, o = d["r"], d["p"], d["o"]
        self.header("从候选到组团约束   /   Frequency", case(d))
        self.label(44, 170, "真实取舍    /    最后发布的组织版本")
        for x, u in zip(
            (46, 154, 590, 732, 865, 1110),
            ("编号", "原始端点   /   本版用途", "分数", "决定", "精排映射", "取舍理由"),
        ):
            self.text(x, 220, u, 15, GREY, "bd")

        def endpoint(k):
            if k == "SPINE":
                return "公共段代理"
            if k == "FOY":
                return "入口代理"
            return p["rooms"].get(k, {}).get("name", k)

        rows = {}
        if r["revisions"] and r["revisions"][-1]["attempts"]:
            rows = {e["id"]: e for e in r["revisions"][-1]["attempts"][-1]["attribution"]["weighted"]}
        for j, rec in enumerate(o["review"]):
            y = 264 + 83 * j
            self.line(44, y - 23, 1638, y - 23)
            a, b = rec["a"], rec["b"]
            self.text(46, y, rec["id"], 16, NAVY, "bd")
            self.text(154, y, a + "    ×    " + b, 16, NAVY, "bd", limit=410)
            self.text(154, y + 28, endpoint(a) + "    /    " + endpoint(b), 15, INK, limit=410)
            row = rows.get(rec["id"])
            self.text(590, y, str(round(rec["logit"], 5)), 16, INK)
            self.text(
                732,
                y,
                "保留" if rec["action"] == "prefer" else "拒绝",
                16,
                TEAL if rec["action"] == "prefer" else GREY,
                "bd",
            )
            if row:
                self.text(
                    865,
                    y,
                    "接触偏好 " + str(row["weight"]) if row["role"] == "objective" else "同组或未落位",
                    15,
                    NAVY,
                )
                self.text(865, y + 26, "  /  ".join(str(x) for x in row["owners"]), 14, INK, limit=216)
            else:
                self.text(865, y, "未进入排序", 15, GREY)
            self.paragraph(1110, y, 503, cut(rec["reason"], 62), 14, 21)
        self.line(44, 920, 1638, 920)
        self.label(44, 963, "判读界限")
        self.paragraph(
            44,
            1003,
            750,
            "频率分数只表达直接相连的先验。仅通过角色授权和同组判断后才考虑可选接触。组团尺度按候选两端所属单元添加软偏好。各层实际通行均以审核后的门表为准。",
            16,
            25,
        )
        ranking = BATCH / d["label"] / "ranking.json"
        self.label(854, 963, "同图离线对照" if ranking.exists() else "可证范围")
        if ranking.exists():
            x = load(ranking)
            terms = f"加权 {x['ranked']['status']}，等权 {x['neutral']['status']}。"
            if "changed" in x:
                terms += f"有 {len(x['changed'])} 间房的坐标或尺寸变化。两组均未通过围合。"
            note = (
                "固定图谱、种子、候选与时间预算，仅将分数权重改成等权。"
                + terms
                + "该对照没有消除先验对上游模型的影响，不能据此判断建筑品质提升。"
            )
        else:
            note = "已比对原始端点、候选分数、取舍和目标函数。未获得本题对等预算的独立品质增益证据。"
        self.paragraph(854, 1003, 753, note, 16, 25)
        self.footer("代理绑定仅作用于本版接入策略。分数不提供开门许可，图谱偏好也不保证实际实现。")

    def table(self, d):
        r = d["q"]["rooms"]
        items = sorted(r.items())
        for offset in range(0, len(items), 60):
            self.header("逐间核对   /   策划与实测", case(d))
            for col in range(2):
                x = 44 + col * 810
                for dx, k in zip(
                    (0, 102, 336, 415, 566, 650), ("编号", "用途", "工位等", "策划区间 ㎡", "净 ㎡", "净边 m")
                ):
                    self.text(x + dx, 175, k, 15, TEAL, "bd")
                for j, (key, v) in enumerate(items[offset + 30 * col : offset + 30 * (col + 1)]):
                    y = 210 + j * 29
                    if not j % 2:
                        self.rect(x - 5, y - 19, 772, 27, LITE)
                    for dx, t in zip(
                        (0, 102, 336, 415, 566, 650),
                        (
                            key,
                            v["name"],
                            str(v["places"]),
                            "–".join(f"{k:g}" for k in v["target"]),
                            f"{v['area']:.1f}",
                            " × ".join(f"{k:.1f}" for k in v["sides"]),
                        ),
                    ):
                        self.text(
                            x + dx,
                            y,
                            t,
                            14,
                            GOLD if dx == 566 and not v["inside"] else INK,
                            limit=188 if dx == 102 else 114,
                        )
            self.footer(
                "棕色表示超出 Analyst 策划区间。净边为轴线扣除两侧墙厚，净面积另扣柱。工位等按用途表示诊位、席位、床座或设备单元。"
            )
