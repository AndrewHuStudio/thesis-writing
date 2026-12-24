"""Vector A2 study sheets. Only verified geometry is drawn as a finished plan."""

from pathlib import Path
import json
from math import ceil
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A2, landscape
from reportlab.lib.units import mm
from core.workspace import ACCEPTANCE
from .run import frozen

NAVY, INK, GREY = "#173448", "#29495A", "#526B78"
TEAL, RED, GOLD = "#006B68", "#B03F2E", "#AE6216"
MINT, YELLOW, ICE = "#BBE2D7", "#FFE1A7", "#DAE9F5"
PURPLE, LILAC = "#705092", "#E8E1F2"
ROUTES = dict(patient="#106CB1", staff="#8D4197", logistics="#15855E", waste="#BC472D")
GATES = {"@main": "公众", "@staff": "医护", "@logistics": "补给", "@waste": "污物"}
WIDTH, HEIGHT = landscape(A2)
PROGRAM = frozen("M")
NAMES = {"compact": "集中大厅", "axial": "医院街", "perimeter": "庭院组团"}


class Atlas:
    def __init__(self, path):
        if path.exists():
            raise FileExistsError(path)
        for name, stem in (("cn", "msyh"), ("bd", "msyhbd")):
            pdfmetrics.registerFont(TTFont(name, f"C:/Windows/Fonts/{stem}.ttc", subfontIndex=0))
        self.pdf = Canvas(str(path), pagesize=(WIDTH, HEIGHT), invariant=True)
        self.pdf.setTitle("MediPlan 04  /  建筑整体构思与分层协同生成")
        self.pdf.setAuthor("MediPlan · 离线试排")
        self.page = 0

    def text(self, x, y, s, size=14, colour=INK, font="cn", align="left", limit=None):
        c = self.pdf
        if limit:
            size = min(size, size * limit / max(1, pdfmetrics.stringWidth(s, font, size)))
        c.setFont(font, size)
        c.setFillColor(HexColor(colour))
        {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align](x, HEIGHT - y, s)

    def line(self, x, y, u, v, colour="#CEDBDC", weight=1):
        c = self.pdf
        c.setStrokeColor(HexColor(colour))
        c.setLineWidth(weight)
        c.line(x, HEIGHT - y, u, HEIGHT - v)

    def rect(self, x, y, w, h, colour, stroke=None, weight=0.8):
        c = self.pdf
        c.setFillColor(HexColor(colour))
        if stroke:
            c.setStrokeColor(HexColor(stroke))
            c.setLineWidth(weight)
        c.rect(x, HEIGHT - y - h, w, h, stroke=int(bool(stroke)), fill=1)

    def header(self, title, scope):
        self.page += 1
        self.text(44, 41, "MEDIPLAN    /    04        +        整楼空间组织与分层协同生成", 15, TEAL, "bd")
        self.text(
            1638, 41, f"冻结 M   ·   研究者意图   /   离线求解       {self.page:02}", 15, GREY, "bd", "right"
        )
        self.text(44, 96, title, 32, NAVY, "bd")
        self.text(1638, 94, scope, 16, GREY, "cn", "right")
        self.line(44, 119, 1638, 119, TEAL, 1.6)

    def footer(self, note):
        self.line(44, 1121, 1638, 1121)
        self.text(44, 1155, note, 14, GREY, limit=1200)
        self.text(1638, 1155, "研究用概念平面   /   未核设施工、消防及结构安全", 14, GREY, "cn", "right")
        self.pdf.showPage()

    def plan(self, row, left, top, scale, *, detail=False, trips=(), services=False):
        c = self.pdf
        plan, g = row["plan"], row["intent"]["graph"]

        def point(r):
            return left + r[0] * scale, top + (85 - r[1]) * scale

        def poly(points, colour, weight, fill=None):
            path = c.beginPath()
            for i, r in enumerate(points):
                x, y = point(r)
                (path.moveTo if not i else path.lineTo)(x, HEIGHT - y)
            c.setLineWidth(weight)
            c.setStrokeColor(HexColor(colour))
            if fill:
                path.close()
                c.setFillColor(HexColor(fill))
            c.drawPath(path, stroke=1, fill=int(bool(fill)))

        site = PROGRAM["layout_site"]
        poly(site["boundary"]["polygon"]["exterior"], "#D48968", 0.9)
        c.setDash(5, 4)
        poly(site["buildable_areas"][0]["polygon"]["exterior"], "#92AFAD", 1, "#F4F7F6")
        c.setDash()
        for yard in plan["courts"]:
            poly(yard["outline"], TEAL, 1, "#D7E7B5")
            u, v = zip(*yard["outline"])
            x, y = point(((min(u) + max(u)) / 2, (min(v) + max(v)) / 2))
            self.text(x, y + 4, "采光庭院", 12, TEAL, "bd", "center", min(70, (max(u) - min(u)) * scale * 0.9))
        for k, r in plan["boxes"].items():
            n = g["nodes"][k]
            x, y = point((r[0], r[3]))
            w, h = (r[2] - r[0]) * scale, (r[3] - r[1]) * scale
            colour = (
                MINT
                if n["group"] == "public"
                else (
                    LILAC
                    if n["group"] == "back"
                    else (
                        YELLOW
                        if n["kind"] == "waiting"
                        else (
                            "#E9EAF0"
                            if n["kind"] == "traffic"
                            else "#E6E7E6" if k in row["intent"]["internal"] else ICE
                        )
                    )
                )
            )
            self.rect(x, y, w, h, colour, INK, scale * 0.15)
        for d in plan["doors"]:
            x, y = point(d["point"])
            i = d["axis"]
            a, b = i * d["width"] * scale / 2, (1 - i) * d["width"] * scale / 2
            colour = (
                RED
                if d["kind"] == "interface"
                else GOLD if d["kind"] == "window" else "#176EA9" if "patient" in d["roles"] else PURPLE
            )
            self.line(x - a, y - b, x + a, y + b, "#FFFFFF", max(2.2, 0.34 * scale))
            self.line(x - a, y - b, x + a, y + b, colour, max(1.3, 0.16 * scale))
            if d["kind"] == "interface":
                side = 1 if plan["boxes"][d["a"]][i] == d["point"][i] else -1
                dx, dy = (-1 + i) * side * (24 if detail else 13), i * side * (14 if detail else 8)
                if detail:
                    self.rect(x + dx - 13, y + dy - 7, 26, 15, "#FFFFFF")
                self.text(x + dx, y + dy + 4, GATES[d["b"]], 12 if detail else 9, RED, "bd", "center")
        for x, y in map(point, plan["columns"]):
            r = 0.18 * scale
            self.rect(x - r, y - r, 2 * r, 2 * r, NAVY)
        for trip in trips:
            info = row["summary"]["itineraries"][trip]
            poly(info["points"], "#FFFFFF", 5)
            poly(info["points"], ROUTES[info["role"]], 2.5)
        for k, r in plan["boxes"].items():
            n = g["nodes"][k]
            x, y = point(((r[0] + r[2]) / 2, (r[1] + r[3]) / 2))
            w, h = (r[2] - r[0]) * scale, (r[3] - r[1]) * scale
            primary = n["group"] in ("public", "back")
            if not detail and not primary:
                if services:
                    label = {
                        "B01": "内科",
                        "C01": "外科",
                        "D01": "儿科",
                        "E01": "妇科",
                        "G01": "影像",
                        "H01": "采血",
                        "J01": "取药",
                        "K01": "输液",
                        "Z06": "候梯",
                        "A01": "分诊",
                    }.get(k)
                    if label:
                        self.text(x, y + 3, label, 10, INK, "bd", "center", w - 2)
                continue
            label = n["name"]
            if primary or k not in PROGRAM["rooms"]:
                vertical = w < h and len(label) * 11 > w - 6
                length = h if vertical else w
                if vertical:
                    c.saveState()
                    c.translate(x, HEIGHT - y)
                    c.rotate(90)
                    self.text(0, HEIGHT + 4, label, 13 if primary else 10, NAVY, "bd", "center", length - 6)
                    c.restoreState()
                else:
                    self.text(x, y + 4, label, 13 if primary else 10, NAVY, "bd", "center", length - 6)
            elif detail:
                self.text(x, y - 2, k, 10.5, NAVY, "bd", "center", w - 3)
                if len(label) * 7 > w - 4 and h >= 44:
                    cut = ceil(len(label) / 2)
                    self.text(x, y + 9, label[:cut], 9, INK, "cn", "center", w - 3)
                    self.text(x, y + 19, label[cut:], 9, INK, "cn", "center", w - 3)
                else:
                    self.text(x, y + 10, label, 10, INK, "cn", "center", w - 3)

    def sheet(self, row, title, source, notes):
        m = row["summary"]
        self.header(title, "首层   /   88 间功能房   ·   15 条行程   ·   A2 原幅 1∶275")
        scale = 1000 * mm / 275
        self.plan(row, 50, 175, scale, detail=True)
        self.text(50, 157, "北  ↑     公交接驳路", 13, GREY, "bd")
        self.text(800, 1072, "后勤支路", 13, GREY, "cn", "center")
        self.text(52, 1072, "西侧城市次干道", 13, GREY)
        for j in range(2):
            self.rect(1030 + j * 5 * scale, 1061, 5 * scale, 6, NAVY if not j else "#FFFFFF", NAVY)
        self.text(1144, 1070, "10 m", 12, GREY)
        x = 1226
        self.line(x - 22, 157, x - 22, 1090)
        self.text(x, 172, "空间组织", 19, TEAL, "bd")
        for i, note in enumerate(notes):
            self.text(x, 209 + 27 * i, note, 14, INK, limit=408)
        y = 344
        self.text(x, y, "实测空间", 18, TEAL, "bd")
        self.text(1508, y, "净尺寸 / m", 13, GREY, "cn", "right")
        self.text(1634, y, "净面积 / ㎡", 13, GREY, "cn", "right")
        for k, v in m["public"].items():
            y += 37
            self.line(x, y - 24, 1634, y - 24)
            self.text(x, y, row["intent"]["graph"]["nodes"][k]["name"], 14, INK, "bd", limit=125)
            self.text(1508, y, f'{v["short"]:.1f} × {v["long"]:.1f}', 14, INK, "cn", "right")
            self.text(1634, y, f'{v["area"]:.1f}', 14, INK, "cn", "right")
        self.text(x, 594, "全楼复核", 18, TEAL, "bd")
        yard = "无"
        if m["courts"]:
            xs, ys = zip(*m["courts"][0]["outline"])
            yard = f"{max(xs)-min(xs):.1f} × {max(ys)-min(ys):.1f} m"

        def room_size(key):
            room = m["rooms"][key]
            return f'{room["short"]:.1f} × {room["long"]:.1f} m'

        vals = [
            ("建筑占地", f'{m["footprint"]:.1f} ㎡'),
            ("净面积合计", f'{m["net"]:.1f} ㎡'),
            ("预留庭院（轴线）", yard),
            ("CT 机房 G02 净尺寸", room_size("G02")),
            ("柱数 / 最大柱跨", f'{m["posts"]["count"]} / {m["posts"]["max_bay"]:.2f} m'),
            ("最小房间面积余量", f'{m["min_excess"]:.2f} ㎡'),
            ("儿科诊室 D02 净尺寸", room_size("D02")),
        ]
        for i, (key, value) in enumerate(vals):
            y = 634 + 34 * i
            self.line(x, y - 22, 1634, y - 22)
            self.text(x, y, key, 14)
            self.text(1634, y, value, 14, NAVY, "bd", "right")
        self.text(x, 907, "仍需处理", 17, RED, "bd")
        self.text(x, 940, f'医护绕开本科候诊可达 {len(m["bypass"]["staff"])}/16 间诊室。', 14)
        self.text(
            x,
            969,
            "洁物与污物仍经过同一后勤联系空间。" if m["shared"] else "指定两条洁污行程未共用室内节点。",
            14,
        )
        self.text(x, 1030, source, 13, GREY, limit=408)
        self.text(x, 1057, "平面编号  " + m["plan_id"][:20], 13, GREY)
        for i, (lab, col) in enumerate(
            [
                ("功能房", ICE),
                ("内部用房", "#E6E7E6"),
                ("候诊", YELLOW),
                ("公共厅廊", MINT),
                ("后勤", LILAC),
                ("公众门", "#176EA9"),
                ("工作门", PURPLE),
                ("窗口", GOLD),
                ("入口", RED),
            ]
        ):
            self.rect(52 + 124 * i, 1091, 17, 11 if i < 5 else 4, col)
            self.text(75 + 124 * i, 1101, lab, 13)
        self.footer("红实线为用地边界，灰虚线为退线。深色方点为柱。行程从实际建筑入口起算，室外接驳段不绘制。")

    def close(self):
        self.pdf.save()


def first_sheet(book, root):
    row = json.loads((root / "first.json").read_bytes())
    book.sheet(
        row,
        "集中大厅  /  入口厅直接分向专科、检查与治疗",
        "开发原型 · 局部种子 23 / 全局种子 26 / 厅墙控制网格 01",
        [
            "从西侧入厅，初诊由门诊服务区分配。",
            "专科与影像分用两条公共廊，治疗和取药共厅。",
            "专科与检查之间需再次经过入口厅。",
            "原型用于验证分层求解，未纳入冷启动矩阵。",
        ],
    )


if __name__ == "__main__":
    import sys

    root = ACCEPTANCE / sys.argv[1]
    book = Atlas(root / "preview.pdf")
    first_sheet(book, root)
    book.close()
