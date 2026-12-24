"""Vector plates from verified wall coordinates. Neither source nor replay is published."""

import sys
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from layout_engine.validation import measure
from .concept_atlas import INK, TEAL, NAVY, GREY, RED, GOLD, PURPLE, MINT, LILAC, ICE, YELLOW, HEIGHT, ROUTES
from .layer_sheets import Sheets
from .form_probe import source
from .form_sources import ROOT07, OBSERVED
from .scale_run import local_env, offline, load

TEXT = {
    "small": (
        "社区全科诊所",
        "北侧到达口落在两翼之间",
        (
            "北侧门厅两边反复退进，南侧登记、公共廊与街角后勤各有自己的边界。污物、补给和医护均有门位，却读不出整栋诊所的外墙线。",
            "西侧检查、换药与后勤归入同一翼部，南侧公共用房与医护段对齐。两翼保留不同进深，北侧退进对应公众入口，西南角让出补给门。",
        ),
        (
            "北侧到达厅联系公共候诊与西侧检查。综合候诊 B01 后接全科诊室，医护从东侧进入，污物从西侧离开。",
            "图谱仍要求公共候诊再接科内候诊。南侧 CLIN 是独立支廊，没有直接服务的诊室。平直的外墙没有消除这段冗余。",
            "医护从更衣到全科诊室仍穿越公共候诊。没有新增专属医护通道。短边、座位与设备只做概念筛查。",
        ),
    ),
    "medium": (
        "多科门诊组团",
        "让医护段的两侧都有房间承接",
        (
            "西侧三组房间单侧挂在医护段，北侧公共服务与儿科之间留有深口，南侧观察像独立端头。医护入口正对组团间隙。",
            "标本接收与检验翻到医护段另一侧，调剂与取药形成共墙，北侧接收段贴合儿科边界。南侧观察并入治疗翼端部，西侧公众退口保留。",
        ),
        (
            "由西面进入到达厅。内科在南侧，外科及取药在西，儿科与共享检查在东。分翼由同一到达厅分配，空间方位以实图为准。",
            "J03 调剂紧邻 J02 取药，两者经医护段联系，没有直门。北侧 J04 药库仍远。护士站与治疗隔着大厅，配液和护理不能直接照看患者。",
            "内科工作 B08 与取药等候 J01 偏大。北侧药库仍有凸出，南侧后勤和内科边缘仍有退台。共墙改善只解决了部分问题。",
        ),
    ),
    "large": (
        "综合门诊",
        "影像与公共服务共墙，西侧仍是深入口",
        (
            "影像与后勤之间有西侧公众到达路径。影像东侧还有一处深入医技街的空隙。北侧内外科、检验和治疗之间出现多段与入口无关的退台。",
            "影像与公共服务重新拼接，原先深入医技街的缺口闭合，北翼墙线趋于连续。两翼仍夹出很深的室外到达空间，不能据此认定已形成合宜的前院。",
        ),
        (
            "公众由西面进入，向北接医技、内外科及治疗，东接妇幼，向南接药事。主厅的西侧界面与影像、后勤两翼共同限定入口。",
            "G02、G04 机房在西北，G03、G05 控制室在西南，无法就近操作。K05 护士站远离输液，取药等候与窗口分处药事街两端。",
            "东侧药库与邻室贴合，污物入口移回服务面。医护 T10 返回借用污物段。C03 诊室、H03 采血与 A07 卫生间偏大。",
        ),
    ),
}
LAYERS = dict(
    A="#ADCDCF",
    B="#B9D4F0",
    C="#B9D4F0",
    D="#B9D4F0",
    E="#B9D4F0",
    G="#A7DCC8",
    H="#A7DCC8",
    K="#FFD99C",
    J="#EFB9B1",
)
HUB = "#137F7D"
STAFF = "#82709F"


class Book(Sheets):
    def __init__(self, path, folder):
        super().__init__(path)
        self.pdf.setTitle("07 建筑形体与组团空间协同")
        self.pdf.setAuthor("MediPlan · 离线复算")
        self.pairs = load(folder / "comparison.json")
        self.scenes = {}
        for label, r in self.pairs.items():
            p, d, _ = source(label)
            s = load(folder / (label + ".json"))["study"]
            new = dict(intent=s["intent"], plan=s["trials"][0]["plan"])
            self.scenes[label] = [p]
            for tag, floor in (("before", d), ("after", new)):
                check = measure(p, floor["intent"], floor["plan"])
                assert not check["errors"] and check["plan_id"] == r[tag]["plan_id"]
                self.scenes[label].append(dict(floor=floor, check=check))

    def header(self, title, scope):
        self.page += 1
        self.text(44, 41, "MEDIPLAN     /     07         建筑形体与组团空间协同", 15, TEAL, "bd")
        self.text(1638, 41, f"2026.12.23     /     封存意图离线复算      {self.page:02}", 15, GREY, "bd", "right")
        self.text(44, 96, title, 32, NAVY, "bd")
        self.text(1638, 94, scope, 16, GREY, "cn", "right")
        self.line(44, 119, 1638, 119, TEAL, 1.6)

    def trace(self, pts, color, width):
        c = self.pdf
        path = c.beginPath()
        for k, (x, y) in enumerate(pts):
            (path.lineTo if k else path.moveTo)(x, HEIGHT - y)
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(width)
        c.drawPath(path, stroke=1, fill=0)

    def zone(self, label, index, x, y, scale, trip=None):
        p, *scenes = self.scenes[label]
        floor = scenes[index]["floor"]
        proof = self.pairs[label][("before", "after")[index]]
        plan = floor["plan"]
        site = p["layout_site"]
        border = site["boundary"]["polygon"]["exterior"]
        height = max(q[1] for q in border)

        def xy(t):
            return (x + t[0] * scale, y + (height - t[1]) * scale)

        def path(points, col, width):
            self.trace([xy(t) for t in points], col, width)

        if not trip:
            path(border, "#C1876A", 1.15)
            self.pdf.setDash(5, 3)
            path(site["buildable_areas"][0]["polygon"]["exterior"], "#8CA6A1", 1)
            self.pdf.setDash()
        for k, (l, b, r, t) in plan["boxes"].items():
            group = floor["intent"]["graph"]["nodes"][k]["group"]
            fill = (
                HUB
                if group == "public"
                else STAFF if group == "back" else LAYERS.get(p["rooms"].get(k, {}).get("service"), "#DFE3E3")
            )
            if trip:
                fill = MINT if group == "public" else LILAC if group == "back" else "#ECF0F1"
            self.rect(*xy((l, t)), (r - l) * scale, (t - b) * scale, fill, "#FFFFFF", 0.85)
        path(proof["envelope"]["vertices"], INK, 1.7)
        for d in plan["doors"]:
            if d["kind"] != "interface":
                continue
            u, v = xy(d["point"])
            a = d["axis"]
            n = max(5, scale * d["width"] / 2)
            self.line(u - a * n, v - (1 - a) * n, u + a * n, v + (1 - a) * n, RED, 4)
        if trip:
            route = proof["trips"][trip]
            path(route["points"], "#FFFFFF", 5)
            path(route["points"], ROUTES[route["role"]], 2.6)
            for k in next(q["stops"] for q in p["trips"] if q["id"] == trip):
                if k not in plan["boxes"]:
                    continue
                l, b, r, t = plan["boxes"][k]
                u, v = xy(((l + r) / 2, (b + t) / 2))
                self.rect(u - 10, v - 6, 20, 12, "#FFFFFF")
                self.text(u, v + 3, k, 9, INK, "bd", "center", 19)

    def compare(self, label):
        name, title, notes, _ = TEXT[label]
        small = label == "small"
        data = self.pairs[label]
        self.header(
            title, f'{name}    /    {data["after"]["rooms"]} 间     ·     同场地、同方向、同图谱     ·     北 ↑'
        )
        scale = 15 if small else 6.75
        for idx, (x, tag, caption) in enumerate(
            [(55, "before", "06  原平面"), (871, "after", "07  组团协同复算")]
        ):
            row = data[tag]
            state = ("正式交付" if small else "封存真实组织的离线图") if not idx else "离线改排，未选案"
            self.text(x, 167, caption, 22, TEAL if idx else NAVY, "bd")
            self.text(x + 746, 167, state, 15, GREY, "cn", "right")
            self.zone(label, idx, x, 206, scale)
            self.line(x, 817, x + 746, 817)
            self.paragraph(x, 859, 737, notes[idx], 18, 30)
            env = row["envelope"]
            self.text(
                x,
                965,
                f'建筑面积  {env["gross"]:,.1f} ㎡      功能房净面积  {env["net_rooms"]:,.1f} ㎡      {row["plan_id"][:12]}',
                14,
                GREY,
            )
        for j, (txt, col) in enumerate(
            [
                ("主要公共空间", HUB),
                ("受控交通", STAFF),
                ("公共服务", LAYERS["A"]),
                ("门诊", LAYERS["B"]),
                ("医技检查", LAYERS["G"]),
                ("药事", LAYERS["J"]),
                ("治疗护理", LAYERS["K"]),
                ("其余及科内交通", "#DFE3E3"),
                ("出入口", RED),
            ]
        ):
            x = 55 + j * 176
            self.rect(x, 1027, 21, 15, col)
            self.text(x + 30, 1041, txt, 14, INK)
        self.text(
            55,
            1090,
            "深色轮廓按实际占用空间并集绘制，未补画院落和缺口。棕线为场地边界，虚线为可建范围。分色表示服务归属，不表示可穿行。",
            15,
            GREY,
        )
        self.footer(f'06 组织版本  {data["source"][:20]}     /     本次复算保留原概念、门窗关系和通行权限。')

    def plan07(self, label):
        name, _, _, notes = TEXT[label]
        p, _, scene = self.scenes[label]
        row = self.pairs[label]
        a = row["after"]
        small = label == "small"
        n = 125 if small else 275
        self.header(
            name + "    /    首层平面",
            f'{a["rooms"]} 间功能房     ·     {"S" if small else "M"} 场地     ·     A2 原幅 1∶{n}     ·     离线复算',
        )
        scale = 1000 * mm / n
        x, y = (84, 196) if small else (58, 164)
        self.sketch(p, scene, a, x, y, scale)
        self.text(x, 155, "北   ↑", 16, TEAL, "bd")
        self.text(1138, 153, "北侧公众到达" if small else "西侧公众到达", 14, GREY, "bd", "right")
        for j in range(2):
            self.rect(x + j * scale * 5, 1065, scale * 5, 7, NAVY if not j else "#FFFFFF", NAVY)
        self.text(x + scale * 10 + 10, 1074, "10 m", 12, GREY)
        for j, (s, col) in enumerate(
            [("公共", MINT), ("候诊", YELLOW), ("诊疗与服务", ICE), ("内部用房", "#E1E4E4"), ("受控交通", LILAC)]
        ):
            self.rect(465 + j * 145, 1062, 20, 15, col, INK)
            self.text(494 + j * 145, 1075, s, 14, INK)
        self.line(1222, 154, 1222, 1090)
        x = 1250
        for j, caption in enumerate(["到达与分配", "保留的功能矛盾", "使用限制"]):
            self.text(x, 178 + j * 152, caption, 19, TEAL if not j else NAVY, "bd")
            self.paragraph(x, 210 + j * 152, 375, notes[j], 15, 24)
        self.text(x, 636, "房间与结构复核", 19, TEAL, "bd")
        grid = [b - a for ax in a["grid"] for a, b in zip(ax, ax[1:])]
        example = a["consultation"]["B02"]
        keys = ["G03", "K02"] if small else ["J03", "J04"]
        stats = [
            ("B02 内墙间尺寸", f'{example["short"]:.1f} × {example["depth"]:.1f} m'),
            ("实际参考轴距", f"{min(grid):.1f} 至 {max(grid):.1f} m"),
            ("通过原检查的室内行程", str(len(a["trips"])) + " 条"),
        ]
        for k in keys:
            stats.append(
                (
                    k + " " + p["rooms"][k]["name"] + "   策划 / 净面积",
                    f'{p["rooms"][k]["area"]} / {a["actual"][k]:.1f} ㎡',
                )
            )
        for j, (title, value) in enumerate(stats):
            self.text(x, 675 + 35 * j, title, 14, GREY)
            self.text(1630, 675 + 35 * j, value, 15, INK, "bd", "right")
        self.paragraph(
            x,
            870,
            378,
            "轴距来自参考网格，深色方点为移至墙边后的实际柱位。间距与净面积均需结合结构、设备和家具复核。",
            14,
            23,
        )
        for j, (desc, col) in enumerate(
            [("公众可用门或开敞口", "#126FAB"), ("受控门", PURPLE), ("服务窗", GOLD), ("对外入口", RED)]
        ):
            self.line(x, 974 + j * 30, x + 32, 974 + j * 30, col, 3.6)
            self.text(x + 46, 979 + j * 30, desc, 14, INK)
        self.footer(
            f'07 几何版本  {a["plan_id"][:20]}     /     计算门位与净面积取自 Layout 原工具，未生成正式交付回执。'
        )

    def flows(self):
        self.header("沿实际门位检查四类行程", "门位、房间中心与服务窗落点     ·     室内路径示意     ·     北 ↑")
        rows = [
            (
                "small",
                "T02",
                "患者   /   诊所预约换药",
                "公众入口进入公共候诊，经过 B01 至 B03，就诊后返回公共候诊，经检查段到 K02。",
            ),
            (
                "medium",
                "T10",
                "补给   /   多科门诊清洁入库",
                "从后勤入口到 W01、W02，再到 J04。任务没有继续追踪从库房到调剂和取药的补货。",
            ),
            (
                "large",
                "T10",
                "医护   /   综合门诊治疗返回",
                "从 U01、B08 到 B02，再经内外科街和医技街到 K02。返回医护入口时经过污物段。",
            ),
            (
                "large",
                "T12",
                "污物   /   综合门诊采血与治疗",
                "从污物段到 K02 和 H02，再到 W05 暂存。与左图共用通道，指定行程未覆盖 W06 和 Z07。",
            ),
        ]
        for j, (label, trip, title, desc) in enumerate(rows):
            x = 56 + 810 * (j % 2)
            y = 166 + (j // 2) * 478
            role = self.pairs[label]["after"]["trips"][trip]["role"]
            self.text(x, y, trip + "    " + title, 18, ROUTES[role], "bd")
            self.zone(label, 1, x + 75, y + 16, 10 if label == "small" else 4.6, trip)
            self.paragraph(x, y + 399, 737, desc, 15, 23)
        self.footer("只画指定行程。门位与通行权限通过检查，不能替代设备净空、洁污隔离、视线和现场运营验证。")

    def evidence(self):
        self.header("从真实图纸读取组团和边界", "110 份标注     /     四例对读     ·     标注坐标，非同比例")
        self.paragraph(
            48,
            168,
            1555,
            "以第三章的厅式、街巷式、医院街式、庭廊式、板块式与组团式为阅读线索。下图仅提取标注空间最大连片的外边线。入口、庭院和交通核的判断另对照原图，不把外线以内都当作建筑面积。",
            18,
            30,
        )
        samples = {s["id"]: s for s in load(ROOT07 / "sources.json")["samples"]}
        captions = [
            (
                "大厅与医疗街",
                "门厅接多段医疗街。放射与急诊分别面向公共通路，庭院随街道展开。不能因长街而否定组织。",
            ),
            ("候诊与小院", "多个庭院分隔诊疗和检查，边缘对应候诊和分配节点。入口退口与院落承担不同作用。"),
            ("分翼与转角", "公共核心联系不同朝向的翼部。各翼内部可以共享墙线，全楼难以归纳为单一正交轴系。"),
            ("连续轴带", "长向交通与一组重复开间并行，入口局部退让。主立面连续并不要求场地退线内全部建满。"),
        ]
        for j, (key, (title, caption)) in enumerate(zip(OBSERVED, captions)):
            x = 48 + 398 * j
            q = samples[key]
            self.text(x, 268, key + "    " + title, 20, TEAL, "bd")
            pts = q["major_shell_px"]
            u, v = map(min, zip(*pts))
            w, h = map(max, zip(*pts))
            sc = min(346 / (w - u), 265 / (h - v))
            self.trace(
                [(x + 178 + (a - (u + w) / 2) * sc, 447 + (b - (v + h) / 2) * sc) for a, b in pts], NAVY, 1.6
            )
            self.paragraph(x, 639, 347, caption, 16, 27)
            a, b = map(len, q["aligned_walls_px"])
            self.text(x, 765, f"重复墙线   横纵合计 {a+b} 条     ·     研究单元 {len(q['groups'])} 组", 14, GREY)
        self.line(48, 806, 1638, 806)
        for j, (title, desc) in enumerate(
            [
                (
                    "诊室比例",
                    "87 例含诊室。按每例诊室长短边比中位数统计，中间一半在 1.19 至 1.51 之间。复算将其作为比例偏好，不据此裁定房间可用。",
                ),
                (
                    "组团进深",
                    "107 例可辨识连接至少三间房的厅廊及邻室。以本图房间典型短边归一，整体短边的样本四分位区间为 3.62 至 5.25。该单元不等同于科室。",
                ),
                (
                    "墙线与柱网",
                    "相近坐标上反复出现的水平或垂直边仅提示可能的共线关系。斜向翼部会漏计。未从像素反推出实测柱距，三题均用各自的参考柱跨重新落柱。",
                ),
            ]
        ):
            x = 48 + j * 534
            self.text(x, 865, title, 20, TEAL, "bd")
            self.paragraph(x, 912, 472, desc, 17, 29)
        self.footer(
            "形态数据源为本地门诊标注试样。06 原建筑意图保持不变，07 的样本统计进入离线求解，未进行新一轮模型选案。"
        )


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    batch, filename = sys.argv[1:]
    if not batch.isalnum() or not filename.isalnum():
        raise ValueError("use batch identifiers")
    folder = ROOT07 / batch
    book = Book(folder / (filename + ".pdf"), folder)
    for label in TEXT:
        book.compare(label)
        book.plan07(label)
    book.flows()
    book.evidence()
    book.close()
