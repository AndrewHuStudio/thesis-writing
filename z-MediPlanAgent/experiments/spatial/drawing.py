"""Measured site and architectural sheets. Coordinates come directly from each trial."""

from itertools import pairwise
from math import dist

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A2, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from shapely import box, union_all

from layout_engine.site import anchors, domain
from layout_engine.use import travel

W, H = landscape(A2)
INK = "#18313D"
MUTED = "#516A73"
GREY = "#91A5A9"
TEAL = "#00746C"
RED = "#BA4941"
LINE = "#D4DFDF"
PAPER = "#FFFFFF"
GOLD = "#AA6C1C"
ZONES = {
    "Z01": "#FCECCE",
    "Z02": "#D3EAE5",
    "Z03": "#D9E7F9",
    "Z04": "#F6DDD2",
    "Z05": "#E4EAD0",
    "Z11": "#DFD9EB",
    "Z12": "#E3DFEC",
    "Z13": "#D5D9DF",
    "Z14": "#D8E0E3",
}
PATHS = {
    "patient": ("#B44229", "患者"),
    "staff": ("#2051A1", "医护"),
    "logistics": ("#09826C", "物资"),
    "waste": ("#984A97", "污物"),
}
KEYS = {"main": "主入口", "staff": "医护及物资", "waste": "污物"}
for font, filename in [("CN", "msyh"), ("Bold", "msyhbd")]:
    pdfmetrics.registerFont(TTFont(font, f"C:/Windows/Fonts/{filename}.ttc", subfontIndex=0))


def space_title(plan, key):
    if key not in plan["groups"] or plan["kinds"][key] == "room":
        return plan["names"][key]
    group = plan["groups"][key]
    return {"work": "后勤", "tech": "医技", "public": "公共服务"}.get(group, group) + "联系廊"


class Sheet:
    method = "建筑空间组织自主构思"
    number = "02"

    def __init__(self, file):
        self.c = Canvas(str(file), pagesize=(W, H), pageCompression=1)
        self.c.setTitle(f"MediPlan   {self.method}   测试平面图")
        self.c.setAuthor("MediPlan V2")
        self.page = 0

    def label(self, x, y, s, size=11, color=INK, bold=False, align="left", limit=None):
        font = "Bold" if bold else "CN"
        c = self.c
        s = str(s)
        if limit:
            size = min(size, limit * size / max(0.01, pdfmetrics.stringWidth(s, font, size)))
        c.setFont(font, size)
        c.setFillColor(HexColor(color))
        {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[align](x, y, s)

    def line(self, a, b, color=INK, width=0.8, dash=None):
        self.c.setDash(dash or [])
        self.c.setStrokeColor(HexColor(color))
        self.c.setLineWidth(width)
        self.c.line(*a, *b)
        self.c.setDash([])

    def rect(self, x, y, w, h, fill=None, stroke=None, weight=0.6):
        if fill:
            self.c.setFillColor(HexColor(fill))
        if stroke:
            self.c.setStrokeColor(HexColor(stroke))
            self.c.setLineWidth(weight)
        self.c.rect(x, y, w, h, fill=int(bool(fill)), stroke=int(bool(stroke)))

    def poly(self, points, color, width, dash=None):
        for a, b in pairwise(points):
            self.line(self.xy(*a), self.xy(*b), color, width, dash)

    def tag(self, x, y, s, color=TEAL, r=10):
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, y, r, fill=1, stroke=0)
        self.label(x, y - 3, s, 9, PAPER, True, "center", r * 1.75)

    def xy(self, x, y):
        return self.ox + x * self.sc, self.oy + y * self.sc

    def site(self):
        p = self.info["p"]
        _, _, w, h = box(*self.parcel).bounds
        a, b, u, v = domain(p).bounds
        x, y = self.xy(0, 0)
        self.rect(x, y, w * self.sc, h * self.sc, "#F2F6F2", RED, 1.25)
        self.c.setDash(8, 4)
        self.rect(*self.xy(a, b), (u - a) * self.sc, (v - b) * self.sc, PAPER, TEAL, 1)
        self.c.setDash([])
        self.dimension(x, y - 30, w * self.sc, w)
        self.dimension(x - 38, y, h * self.sc, h, True)
        for k, coord in anchors(p).items():
            xx, yy = self.xy(*coord)
            self.tag(xx, yy, k, TEAL if k in "ABC" else MUTED)
        self.label(x + 8, y + h * self.sc - 20, "北侧服务路", 10, MUTED)
        self.label(x + w * self.sc - 7, y + 11, "南侧主要到达", 10, TEAL, True, "right")
        for j, marks in enumerate(self.info["plan"]["grid"]):
            for i, t in enumerate(marks):
                xx, yy = self.xy(t, v) if not j else self.xy(u, t)
                if j:
                    xx += 12
                else:
                    yy += 12
                self.label(xx, yy - 3, str(i + 1) if not j else chr(65 + i), 8, MUTED, False, "center")
                if i > 0:
                    delta = (t - marks[i - 1]) * self.sc
                    self.label(
                        xx if j else xx - delta / 2,
                        yy - delta / 2 - 3 if j else yy - 3,
                        str(round((t - marks[i - 1]) * 1000)),
                        7,
                        MUTED,
                        False,
                        "center",
                        delta - 10,
                    )
        court = self.info["plan"].get("court")
        if court:
            x0, y0, x1, y1 = court
            self.rect(*self.xy(x0, y0), (x1 - x0) * self.sc, (y1 - y0) * self.sc, "#E2EFDA", "#77A575")
            self.label(*self.xy((x0 + x1) / 2, (y0 + y1) / 2), "留院", 10, TEAL, True, "center")

    def dimension(self, x, y, length, value, vertical=False):
        self.c.saveState()
        self.c.translate(x, y)
        if vertical:
            self.c.rotate(90)
        self.line((0, 0), (length, 0), MUTED, 0.5)
        for a in (0, length):
            self.line((a - 3, -4), (a + 3, 4), MUTED, 0.9)
        self.label(length / 2, 4, f"{value:g} m", 10, MUTED, True, "center")
        self.c.restoreState()

    def geometry(self, analysis):
        plan = self.info["plan"]
        rooms = self.info["p"]["rooms"]
        boxes = plan["boxes"]
        for k, (x, y, u, v) in boxes.items():
            r = rooms.get(k)
            fill = ZONES.get(r["zone"], "#F0F3F5") if r else "#F4F2EB"
            if r and r["kind"] == "hall":
                fill = "#FADE9D"
            if k == "$hall":
                fill = "#F8D998"
            if plan["kinds"][k] == "staff":
                fill = "#E7E2ED"
            self.rect(
                *self.xy(x, y), (u - x) * self.sc, (v - y) * self.sc, "#F1F3F3" if analysis and r else fill
            )
        for j, marks in enumerate(plan["grid"]):
            x, y, u, v = domain(self.info["p"]).bounds
            for t in marks:
                pts = [(t, y), (t, v)] if not j else [(x, t), (u, t)]
                self.poly(pts, "#BBC8C9", 0.37, [6, 2, 1, 2])
        wall = GREY if analysis else INK
        for k, (x, y, u, v) in boxes.items():
            self.rect(
                *self.xy(x, y), (u - x) * self.sc, (v - y) * self.sc, None, wall, max(0.8, 0.13 * self.sc)
            )
        mass = union_all([box(*r) for r in boxes.values()])
        for ring in [mass.exterior, *mass.interiors]:
            self.poly(list(ring.coords), INK, 0.25 * self.sc)
        for x, y in plan["columns"]:
            self.rect(*self.xy(x - 0.18, y - 0.18), 0.36 * self.sc, 0.36 * self.sc, INK)
        self.tags = []
        for d in plan["doors"]:
            x, y = self.xy(*d["point"])
            w = d["width"] * self.sc
            kind = d["kind"]
            color = TEAL
            if kind == "entry":
                color = TEAL if d["b"][1:] not in ("staff", "waste") else "#735384"
                if self.historical:
                    self.poly(d["path"], color, 1.6, [5, 2])
                p, q = (self.xy(*t) for t in d["path"][-2:])
                ux, uy = [(j - i) / dist(p, q) for i, j in zip(p, q)]
                tx, ty = x - ux * 17, y - uy * 17
                for shift in (0, 18, -18, 36, -36):
                    here = (tx + uy * shift, ty - ux * shift)
                    if all(dist(here, other[:2]) >= 17 for other in self.tags):
                        break
                self.tags.append((*here, len(self.tags) + 1, color, d))
            self.c.saveState()
            self.c.translate(x, y)
            self.c.rotate(90 if not d["axis"] else 0)
            self.line((-w / 2, 0), (w / 2, 0), PAPER, 0.30 * self.sc)
            if kind == "window":
                self.line((-w / 2, 0), (w / 2, 0), GOLD, 0.21 * self.sc)
            elif kind == "entry":
                self.line((-w / 2, 0), (w / 2, 0), color, 2.2)
            elif kind != "open" and not analysis:
                # Mark jambs, not invented hinge sides or door sweeps.
                for u in (-w / 2, w / 2):
                    self.line((u, -0.13 * self.sc), (u, 0.13 * self.sc), INK, 0.8)
                self.line((-w / 2, 0), (w / 2, 0), MUTED, 0.45, [1, 1])
            self.c.restoreState()
        for k, (x, y, u, v) in boxes.items():
            viewport = getattr(self, "label_viewport", None)
            if viewport:
                xx, yy = self.xy((x + u) / 2, (y + v) / 2)
                if not (
                    viewport[0] + 32 < xx < viewport[2] - 32 and viewport[1] + 32 < yy < viewport[3] - 32
                ):
                    continue
            self.c.saveState()
            self.c.translate(*self.xy((x + u) / 2, (y + v) / 2))
            a, b = (u - x) * self.sc, (v - y) * self.sc
            rotated = b > a * 1.45
            if rotated:
                self.c.rotate(90)
                a, b = b, a
            title = plan["names"][k] if k in rooms else space_title(plan, k)
            r = rooms.get(k)
            color = MUTED if analysis else INK
            fs = min(13 if not r else 11.8, b * 0.28)
            # Only move annotation, never geometry. Keep clear of structural posts.
            posts = [
                ((px - (x + u) / 2) * self.sc, (py - (y + v) / 2) * self.sc)
                for px, py in plan["columns"]
                if x < px < u and y < py < v
            ]
            if rotated:
                posts = [(dy, -dx) for dx, dy in posts]
            if posts:
                sw = min(a - 5, max(pdfmetrics.stringWidth(title, "Bold", fs), fs * 3))
                sh = fs * (2.55 if r and not analysis else 1.3)
                clearance = 0.18 * self.sc + 1

                def free(dx, dy, sw=sw, sh=sh, clearance=clearance, posts=posts):
                    return all(
                        abs(px - dx) > sw / 2 + clearance or abs(py - dy) > sh / 2 + clearance
                        for px, py in posts
                    )

                choices = [
                    (dx, dy)
                    for dx in range(-int((a - sw) / 2) + 2, int((a - sw) / 2) - 1, 2)
                    for dy in range(-int((b - sh) / 2) + 2, int((b - sh) / 2) - 1, 2)
                ]
                if not free(0, 0):
                    dx, dy = min(
                        (pt for pt in choices if free(*pt)), key=lambda pt: dist(pt, (0, 0)), default=(0, 0)
                    )
                    self.c.translate(dx, dy)
            if r and not analysis:
                self.label(0, 1, title, fs, color, True, "center", a - 5)
                self.label(
                    0,
                    -fs * 0.99,
                    f"{k}  {self.info['check']['clear'][k]:.1f}",
                    fs * 0.83,
                    MUTED,
                    False,
                    "center",
                    a - 5,
                )
            else:
                self.label(
                    0, -fs * 0.34, title, fs * 0.89 if analysis else fs, color, not analysis, "center", a - 5
                )
            self.c.restoreState()

    def routes(self, roles):
        self.routes_drawn = []
        for role in roles:
            color, _ = PATHS[role]
            rows = [t for t in self.info["routes"] if t["role"] == role]
            if not rows:
                continue
            row = max(rows, key=lambda t: travel(t, self.historical))
            self.routes_drawn.append(row)
            gate = next(d for *_, d in self.tags if d["b"] == "@" + row["port"])
            self.c.saveState()
            self.c.setStrokeAlpha(0.83)
            self.c.setLineJoin(1)
            self.c.setLineCap(1)
            points = row["points"]
            if self.historical:
                points = gate["path"] + points + gate["path"][::-1]
            self.poly(points, color, 2.6 if role != "waste" else 2, [4, 5] if role == "waste" else None)
            self.c.restoreState()
        for x, y, i, color, d in self.tags:
            if dist((x, y), self.xy(*d["point"])) > 18:
                self.line((x, y), self.xy(*d["point"]), color, 0.8)
            self.tag(x, y, i, color, min(8, d["width"] * self.sc * 0.45))

    def panel(self, roles):
        x = 1284
        info = self.info
        usage = info["usage"]
        self.label(x, 1038, "场地与建筑", 16, INK, True)
        self.label(x, 1010, info["p"]["commission"].split("。")[1], 11, MUTED, limit=338)
        self.label(x, 987, "红线", 10, RED, True)
        self.label(x + 38, 987, "退线", 10, TEAL, True)
        self.label(x + 80, 987, "A 南    B 西    C 东    D / E 北侧服务", 10, INK)

        def stat(y, label, value):
            self.label(x, y, label, 11, MUTED)
            self.label(W - 48, y, value, 12, INK, True, "right")

        stat(
            958,
            "可建范围  /  建筑占地",
            f"{domain(info['p']).area:.0f}  /  {info['check']['footprint']:.1f}  ㎡",
        )
        stat(932, "任务房间  /  净面积", f"{len(info['p']['rooms'])} 间  /  {info['check']['net']:.1f}  ㎡")
        stat(906, "本科候诊直连诊室", " / ".join(map(str, usage["direct_wait"])))
        if "proof" in info:
            bd = info["proof"]["boundary"]
            stat(880, "疑似余隙  /  短错台", f"{bd['unassigned_m2']:.2f} ㎡  /  {len(bd['short_steps'])} 处")
        else:
            stat(
                880,
                "主厅短边  /  窄凹槽",
                f"{usage['lobby_short']:.1f} m  /  {usage['narrow_recess_m2']:.1f} ㎡",
            )
        self.line((x, 857), (W - 48, 857), LINE)
        self.label(x, 828, "实际入口", 16, INK, True)
        self.label(
            W - 48,
            828,
            "接驳点至门位 · 单程" if self.historical else "服务对象与首达空间",
            10,
            MUTED,
            False,
            "right",
        )
        for xx, yy, i, col, d in self.tags:
            role = d["b"][1:]
            k = d["a"]
            gate = usage["arrivals"][role]
            y = 827 - i * min(26, 126 / len(self.tags))
            self.tag(x + 9, y + 3, i, col, 7)
            name = KEYS.get(role, role.replace("split:", "分流 "))
            if role.startswith("split:"):
                from layout_engine.site import clinical_group

                services = [
                    s
                    for s, a in info["org"]["entries"].items()
                    if a == d["anchor"] and clinical_group(info["p"], info["plan"]["parts"], s) == role[6:]
                ]
                name = "、".join(services) + "入口"
            target = (
                info["plan"]["names"][k]
                if k in info["p"]["rooms"] or self.historical
                else space_title(info["plan"], k)
            )
            self.label(x + 27, y, f"{d['anchor']}   {name}  →  {target}", 11, INK, limit=235)
            if self.historical:
                self.label(W - 48, y, f"{gate['m']:.1f} m", 11, col, True, "right")
        y = 805 - min(126, 26 * len(self.tags))
        self.line((x, y), (W - 48, y), LINE)
        self.label(x, y - 31, "实际行程", 16, INK, True)
        self.label(W - 48, y - 31, "平均 / 最长（m）", 11, MUTED, False, "right")
        for i, (key, name) in enumerate(
            [
                ("patient", "患者全程"),
                ("from_wait", "候诊至诊室"),
                ("staff", "医护"),
                ("logistics", "物资"),
                ("waste", "污物"),
            ]
        ):
            j = usage["journeys"][key]
            stat(y - 61 - i * 25, name, f"{j['mean']:.1f}  /  {j['max']:.1f}")
        self.label(
            x,
            y - 190,
            "全程含室外往返，按任务书各条行程等权计算。"
            if self.historical
            else "从建筑实际门位起算，各条室内行程等权计算。",
            10,
            MUTED,
        )
        self.label(
            x,
            y - 210,
            f"污物与物资室内共段超过 0.1 m 的行程对数为 {usage['shared_waste_supply']}。",
            10,
            MUTED,
        )
        self.line((x, y - 230), (W - 48, y - 230), LINE)
        if roles:
            self.label(x, y - 263, "各类最长行程", 15, INK, True)
            for j, r in enumerate(self.routes_drawn):
                col, name = PATHS[r["role"]]
                entry = (
                    r["entry"]
                    if self.historical
                    else next(f"门{i}" for _, _, i, _, d in self.tags if d["b"] == "@" + r["port"])
                )
                z = y - 283 - j * 51
                self.line((x, z + 4), (x + 29, z + 4), col, 3, [4, 3] if r["role"] == "waste" else None)
                self.label(
                    x + 40, z, f"{name}    {r['id']}     {travel(r, self.historical):.1f} m", 12, col, True
                )
                self.label(
                    x,
                    z - 22,
                    " → ".join(entry if k == "@" else k for k in r["stops"]),
                    10,
                    INK,
                    limit=335,
                )
            self.label(x, 141, "重走段原位叠绘。相交不代表同时冲突。", 10, MUTED)
        else:
            self.label(x, y - 263, "功能与构造", 15, INK, True)
            for i, (key, name) in enumerate(
                [
                    ("01", "公共服务"),
                    ("02", "门诊诊察"),
                    ("03", "检查医技"),
                    ("04", "治疗处置"),
                    ("05", "药事"),
                    ("11", "医护办公"),
                    ("12", "后勤保障"),
                    ("14", "交通核"),
                ]
            ):
                xx = x + i % 2 * 166
                yy = y - 292 - i // 2 * 25
                self.rect(xx, yy - 2, 15, 12, ZONES["Z" + key], GREY, 0.4)
                self.label(xx + 23, yy, name, 11)
            self.label(x, y - 405, "深黄为主厅及候诊，浅灰为公共联系空间。", 10, MUTED)
            self.label(x, y - 425, "黑方块为柱，墙上留口为门洞，棕色段为服务窗。", 10, MUTED)
            self.label(x, y - 445, "房名下为编号与净面积（㎡），轴间尺寸为 mm。", 10, MUTED)
            if "proof" in info:
                movement = info["proof"]["movement"]
                self.label(
                    x,
                    y - 472,
                    f"工作穿候诊 {len(movement['through_wait'])} 条    污物与物资共段去重 {movement['shared_unique_m']:.1f} m",
                    11,
                    TEAL,
                    True,
                )
                self.label(
                    x,
                    y - 494,
                    f"首达不符 {len(info['proof']['mismatches'])} 项    第二工作门 {len(info['proof']['links']['work'])} 处",
                    11,
                    TEAL,
                    True,
                )
        self.label(x, 115, "离线复核   ·   未核验规范、消防与设备布置", 10, RED, True)

    def draw(self, size, info, kind, subtitle, roles=()):
        self.info = info
        self.historical = "journey_scope" not in info["usage"]
        self.page += 1
        self.parcel = (0, 0, *info["p"]["layout_site"]["boundary"]["polygon"]["exterior"][2])
        _, _, w, h = self.parcel
        ratio = dict(L=300, M=180, S=100)[size]
        self.sc = mm * 1000 / ratio
        self.ox = 653 - w * self.sc / 2
        self.oy = 579 - h * self.sc / 2
        self.rect(44, H - 94, 64, 62, TEAL)
        self.label(76, H - 79, size, 35, PAPER, True, "center")
        self.label(130, H - 60, kind, 25, INK, True)
        self.label(130, H - 87, subtitle, 12, MUTED)
        self.label(W - 48, H - 56, "MediPlan   /   " + self.number, 18, TEAL, True, "right")
        self.label(W - 48, H - 85, self.method + "     ·     首层实验图", 12, MUTED, False, "right")
        self.line((44, H - 115), (W - 48, H - 115), INK, 1)
        self.line((1251, 88), (1251, H - 115), LINE, 1)
        self.site()
        self.geometry(bool(roles))
        self.routes(roles)
        self.panel(roles)
        self.line((44, 79), (W - 48, 79), LINE, 1)
        self.label(48, 43, f"A2     1 ∶ {ratio}", 12, INK, True)
        step = 1 if size == "S" else 2 if size == "M" else 4
        for i in range(5):
            self.rect(185 + i * self.sc * step, 42, self.sc * step, 5, INK if i % 2 == 0 else PAPER, INK, 0.6)
        self.label(186, 53, "0", 8)
        self.label(185 + 5 * self.sc * step, 53, str(5 * step) + " m", 8, INK, False, "center")
        self.label(481, 43, "几何标识   " + info["check"]["plan_id"][:16], 11, MUTED)
        self.label(1160, 43, "正北向上   ↑", 11, TEAL, True)
        self.label(W - 48, 43, f"{self.page:02d}", 15, INK, True, "right")
        self.c.showPage()

    def close(self):
        self.c.save()
