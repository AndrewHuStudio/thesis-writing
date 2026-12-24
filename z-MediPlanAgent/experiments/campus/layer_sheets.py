"""Verified export drawings. Indoor paths use verified door centres only."""

import re
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from reportlab.pdfbase.pdfmetrics import stringWidth
from .concept_atlas import (
    Atlas,
    HEIGHT,
    NAVY,
    INK,
    GREY,
    TEAL,
    RED,
    GOLD,
    PURPLE,
    MINT,
    LILAC,
    ICE,
    YELLOW,
    ROUTES,
    GATES,
)
from .layer_run import BATCH, load


def short(name):
    return name.split("（")[0].split("(")[0]


class Sheets(Atlas):
    def __init__(self, path):
        super().__init__(path)
        self.pdf.setTitle("06 分层并行求解与真实任务")
        self.pdf.setAuthor("MediPlan / 真实任务")

    def header(self, title, scope):
        self.page += 1
        self.text(44, 41, "MEDIPLAN     /     06         分层并行求解与真实任务", 15, TEAL, "bd")
        self.text(1638, 41, f"2026.12.23     /     真实角色联调      {self.page:02}", 15, GREY, "bd", "right")
        self.text(44, 96, title, 32, NAVY, "bd")
        self.text(1638, 94, scope, 16, GREY, "cn", "right")
        self.line(44, 119, 1638, 119, TEAL, 1.6)

    def paragraph(self, x, y, w, text, n=15, line=25):
        row = ""
        for k in re.findall(r"[A-Za-z0-9_]+(?:[.,][0-9]+)*|.", text):
            if stringWidth(row + k, "cn", n) > w and k not in "。，、）":
                self.text(x, y, row, n, INK)
                y += line
                row = ""
            row += k
        self.text(x, y, row, n, INK)
        return y + line

    def sketch(self, p, scene, proof, x, y, scale, detail=True, trip=None):
        plan = scene["floor"]["plan"]
        i = scene["floor"]["intent"]
        g = i["graph"]
        check = scene["check"]
        site = p["layout_site"]
        hull = site["boundary"]["polygon"]["exterior"]
        h = max(t[1] for t in hull)
        c = self.pdf

        def xy(t):
            return x + t[0] * scale, y + (h - t[1]) * scale

        def path(points, colour, weight, fill=None):
            q = c.beginPath()
            for j, t in enumerate(points):
                a, b = xy(t)
                (q.lineTo if j else q.moveTo)(a, HEIGHT - b)
            if fill:
                q.close()
                c.setFillColor(HexColor(fill))
            c.setStrokeColor(HexColor(colour))
            c.setLineWidth(weight)
            c.drawPath(q, stroke=1, fill=int(bool(fill)))

        path(hull, "#C78365", 1.1)
        c.setDash(5, 3)
        path(site["buildable_areas"][0]["polygon"]["exterior"], "#8EA6A3", 1, "#F3F6F4")
        c.setDash()
        for k, r in plan["boxes"].items():
            n = g["nodes"][k]
            a, b = xy((r[0], r[3]))
            color = (
                MINT
                if n["group"] == "public"
                else (
                    LILAC
                    if n["group"] == "back"
                    else YELLOW if n["kind"] == "waiting" else "#E1E4E4" if k in i["internal"] else ICE
                )
            )
            self.rect(a, b, (r[2] - r[0]) * scale, (r[3] - r[1]) * scale, color, INK, 0.145 * scale)
        for d in plan["doors"]:
            ax = d["axis"]
            u, v = xy(d["point"])
            dx, dy = ax * d["width"] * scale / 2, (1 - ax) * d["width"] * scale / 2
            col = (
                RED
                if d["kind"] == "interface"
                else GOLD if d["kind"] == "window" else "#126FAB" if "patient" in d["roles"] else PURPLE
            )
            self.line(u - dx, v - dy, u + dx, v + dy, "#FFFFFF", 0.36 * scale)
            self.line(u - dx, v - dy, u + dx, v + dy, col, 0.16 * scale)
            if d["kind"] == "interface":
                sign = 1 if plan["boxes"][d["a"]][ax] == d["point"][ax] else -1
                a, b = u - (1 - ax) * sign * (23 if detail else 14), v + ax * sign * (14 if detail else 10)
                size = 12 if detail else 9
                if ax and sign == 1:
                    # Keep the entry label clear of either side of a narrow external recess.
                    level = d["point"][1] - (b - v) / scale
                    for left, low, right, high in plan["boxes"].values():
                        if low < level < high:
                            dist = max(left - d["point"][0], d["point"][0] - right)
                            if dist > 0:
                                size = min(size, dist * scale * 0.84)
                self.rect(a - size - 1, b - size * 0.58, 2 * size + 2, 1.16 * size, "#FFFFFF")
                self.text(a, b + size * 0.34, GATES[d["b"]], size, RED, "bd", "center")
        for post in plan["columns"]:
            a, b = xy(post)
            r = 0.18 * scale
            self.rect(a - r, b - r, 2 * r, 2 * r, NAVY)
        if trip:
            route = proof["trips"][trip]
            path(route["points"], "#FFFFFF", 6)
            path(route["points"], ROUTES[route["role"]], 3)
        for k, r in plan["boxes"].items():
            is_hub = k not in p["rooms"]
            name = short(g["nodes"][k]["name"]).split("：")[0]
            aliases = {
                "main": "到达厅",
                "hall_dx": "医技检验街",
                "hall_ns": "内外科街",
                "hall_fe": "妇幼街",
                "hall_ther": "治疗街",
                "hall_pb": "药事联络",
                "hall_pharm": "药事街",
                "hall_vert": "垂直交通",
                "st_staff": "医护工作段",
                "st_log": "清洁补给",
                "st_waste": "污物段",
                "arrive": "到达厅",
                "staffN": "医护工作段",
                "logS": "后勤接收",
                "wasteS": "污物段",
                "east": "外科及取药",
                "west": "内科",
                "south": "共享检查",
                "ped": "儿科",
                "treat": "治疗",
            }
            name = aliases.get(k, name)
            display = "" if k.startswith("_") or k in aliases else k
            a, b = xy(((r[0] + r[2]) / 2, (r[1] + r[3]) / 2))
            width = (r[2] - r[0]) * scale
            height = (r[3] - r[1]) * scale
            if not detail:
                stops = {n.lstrip("$") for n in sum(proof["trips"][trip]["legs"], [])}
                if k not in stops or k.startswith("_"):
                    continue
                label = aliases.get(k, k)
                w = min(width - 1, 19 if k in p["rooms"] else 31)
                self.rect(a - w / 2, b - 5, w, 10, "#FFFFFF")
                self.text(a, b + 3, label, 8.5, INK, "bd", "center", w - 1)
                continue
            if is_hub and width < height and width < 12 * len(name):
                c.saveState()
                c.translate(a, HEIGHT - b)
                c.rotate(90)
                self.text(0, HEIGHT - 2, (display + "   " + name).strip(), 12, NAVY, "bd", "center", height - 7)
                self.text(0, HEIGHT + 12, f'{check["areas"][k]:.1f} ㎡', 10, INK, "cn", "center", height - 7)
                c.restoreState()
            else:
                title = (display + "  " + name).strip()
                if height >= 46 and display:
                    self.text(a, b - 9, k, 11, GREY, "bd", "center", width - 6)
                    self.text(a, b + 5, name, 13, NAVY, "bd", "center", width - 6)
                    self.text(a, b + 19, f'{check["areas"][k]:.1f} ㎡', 10.5, INK, "cn", "center", width - 4)
                else:
                    self.text(a, b - 1, title, 11, NAVY, "bd", "center", width - 4)
                    self.text(a, b + 11, f'{check["areas"][k]:.1f} ㎡', 9.5, INK, "cn", "center", width - 3)

    def clinic(self):
        f = BATCH / "small"
        p = load(f / "input.json")["project"]
        proof = load(f / "audit.json")
        scene = load(f / "repair/handoff.json")
        assert proof["accepted"] and scene["floor"]["delivery"] == proof["receipt"]
        self.header(
            "社区全科诊所    /    首层平面",
            "18 间功能房     ·     S 场地     ·     A2 原幅 1∶125     ·     方案 r1",
        )
        sc = 1000 * mm / 125
        self.sketch(p, scene, proof, 84, 196, sc)
        self.text(630, 175, "社区步行街    /    北侧公众到达", 15, GREY, "bd", "center")
        self.text(85, 170, "北   ↑", 18, TEAL, "bd")
        for x, txt in [(59, "服务巷"), (1199, "街坊支路")]:
            for j, k in enumerate(txt):
                self.text(x, 524 + j * 22, k, 14, GREY, "bd", "center")
        for j in range(2):
            self.rect(84 + j * 5 * sc, 1056, 5 * sc, 7, NAVY if not j else "#FFFFFF", NAVY)
        self.text(324, 1066, "10 m", 13, GREY)
        for j, (name, col) in enumerate(
            [("公共", MINT), ("候诊", YELLOW), ("诊疗与服务", ICE), ("内部用房", "#E1E4E4"), ("受控交通", LILAC)]
        ):
            self.rect(474 + j * 143, 1054, 21, 15, col, INK)
            self.text(505 + j * 143, 1067, name, 14, INK)
        self.line(1228, 155, 1228, 1084)
        x = 1256
        self.text(x, 177, "就诊与工作", 20, TEAL, "bd")
        self.paragraph(
            x,
            216,
            368,
            "北侧进入后在到达厅分诊、挂号。患者经公共候诊厅到综合候诊 B01，再进入诊室。采血与换药另有西侧污物通道。",
            15,
            26,
        )
        self.text(x, 343, "正式交付复核", 19, TEAL, "bd")
        for j, (k, v) in enumerate(
            [
                ("建筑面积", f'{proof["footprint"]:.2f} ㎡'),
                ("净面积合计", f'{proof["net"]:.2f} ㎡'),
                ("净面积、边界与重叠", "18 间通过"),
                ("按实际开口复核行程", "7 条通过"),
                ("参考柱距与实排柱位", "7.8 m    /    16 柱"),
            ]
        ):
            y = 391 + 40 * j
            self.line(x, y - 24, 1633, y - 24)
            self.text(x, y, k, 15, GREY)
            self.text(1634, y, v, 16, NAVY, "bd", "right")
        self.text(x, 614, "读图", 19, TEAL, "bd")
        for j, (k, col) in enumerate(
            [("外门", RED), ("患者通行", "#126FAB"), ("内部通行", PURPLE), ("服务窗口", GOLD)]
        ):
            a = x + j % 2 * 190
            y = 653 + j // 2 * 35
            self.line(a, y - 5, a + 26, y - 5, col, 4)
            self.text(a + 37, y, k, 14, INK)
        self.paragraph(
            x, 732, 365, "深蓝实心方块为柱。浅棕线为场界，虚线为退线。空间标注值为扣除墙面及柱后净面积。", 14, 23
        )
        self.text(x, 849, "需要修改的空间", 19, RED, "bd")
        self.paragraph(
            x,
            889,
            365,
            "模型给诊疗支廊 CLIN 分配了 13.2 ㎡，没有房间从这条支廊进入。综合候诊前又设了 45.1 ㎡ 的候诊厅，后勤受控段占 63.4 ㎡。面积接近任务上限，下一版宜先核对两层等候和后勤空间各自的服务对象。",
            15,
            25,
        )
        self.footer(
            "正式 handoff   /   几何指纹 "
            + proof["receipt"]["geometry_sha256"][:20]
            + "    ·    北向上，未标示室外接驳段。"
        )
        self.header("患者与职工如何使用这张平面", "四条代表性行程     /     依据实体门、窗口与中转许可复核")
        for j, (trip, title, note) in enumerate(
            [
                ("T01", "初诊、采血与回诊", "挂号止于窗口服务面。到采血室和回诊均需经过 B01 与 WAIT 两层等候。"),
                (
                    "T05",
                    "医护更衣、工作与治疗",
                    "从工作区到第二诊室仍经过到达厅和公共候诊。医护与患者路径有重叠。",
                ),
                ("T06", "清洁物资接收", "从东侧补给口经 LOG 到清洁接收和医材库。内部两间库房经受控段联络。"),
                ("T07", "换药与采血污物收运", "从西侧污物口进入，分别接换药、采血和污物暂存，不经患者候诊。"),
            ]
        ):
            x = 50 + j % 2 * 807
            y = 165 + j // 2 * 461
            path = proof["trips"][trip]
            col = ROUTES[path["role"]]
            self.text(x, y, title, 19, col, "bd")
            self.text(x + 740, y, trip, 15, col, "bd", "right")
            self.sketch(p, scene, proof, x + 14, y + 34, 9.85, False, trip)
            self.paragraph(x + 518, y + 86, 228, note, 15, 25)
            self.text(x + 518, y + 249, "关键停靠", 14, GREY, "bd")
            stops = next(t["stops"] for t in p["trips"] if t["id"] == trip)
            self.paragraph(x + 518, y + 278, 229, " → ".join(t for t in stops if t != "@"), 14, 24)
        self.footer(
            "各图均为同版诊所方案。折线从实际建筑门位起，经开口和室内中心重构。重叠的往返段只显示一次，未模拟队列、家具或动态避让。"
        )
