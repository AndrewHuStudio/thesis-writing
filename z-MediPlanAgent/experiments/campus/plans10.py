"""Factual plans and public networks from the Layout-only ledger."""

from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from io import BytesIO
import pymupdf, json, sys, math
from shapely.geometry import box, Polygon
from shapely import union_all

W = Path(__file__).resolve().parents[2] / "workspace/acceptance/10-1224"


def load(f):
    return json.loads((W / f).read_bytes())


frozen = load("frozen.json")
p = frozen["problem"]
for name, file in [("b", "msyhbd"), ("t", "msyh")]:
    pdfmetrics.registerFont(TTFont(name, "C:/Windows/Fonts/" + file + ".ttc", subfontIndex=0))
ink = "#17354A"
grey = "#506673"
teal = "#007368"
brown = "#A13F28"
purple = "#684E82"
pale = "#EBF3F1"
names = {
    "LINK": "联廊",
    "WALK": "院廊",
    "MAIN": "到达厅",
    "TRIAGE": "分诊",
    "CLIN": "医技",
    "PHARM": "药事",
    "B_STAFF": "医护",
    "B_LOG": "补给",
    "B_WASTE": "收运",
}
services = dict(
    TEAM="员工",
    IM="内科",
    SU="外科",
    ENT="耳鼻喉",
    DX="检查",
    LAB="采血检验",
    PUB="公共服务",
    CORE="交通核",
    MEP="设备",
    RX="药事",
    OPS="保障",
    CARE="治疗护理",
)
colors = dict(
    TEAM="#E4E0F1",
    PUB="#F3DFAE",
    CORE="#D1DFE5",
    CARE="#F2D1CA",
    DX="#A9D4DD",
    LAB="#BDD9E1",
    RX="#E4CADD",
    OPS="#D7DCDF",
    MEP="#D1D7DD",
)


def source(x):
    return frozen["options"][x["variant"]]


def places(t, detail=True):
    r = t.get("result", {})
    if detail and not t["errors"] and r.get("plan"):
        return r["plan"]
    return t["coarse"]


def fmt(t, k):
    g = source(t)["graph"]["nodes"]
    if k in names:
        return names[k], ("#BADFD5" if k in t["concept"]["hierarchy"] else "#D5C9EC")
    if k in p["rooms"]:
        r = p["rooms"][k]
        return r["name"], "#F5D184" if r["kind"] == "hall" else colors.get(r["service"], "#D5E8F7")
    if k in g:
        return g[k]["name"][:7], "#ECE8D9"
    if k in t["concept"]["hierarchy"]:
        return k[:6], "#BADFD5"
    a = [v["service"] for z, v in p["rooms"].items() if g[z]["group"] == k]
    if not a:
        return k, "#E4EBEC"
    u = max(dict.fromkeys(a), key=a.count)
    return services[u], colors.get(u, "#D5E8F7")


def court(t, b):
    if not t["concept"].get("court") or not b:
        return None
    shape = union_all([box(*b[k]) for k in t["concept"]["court"]["fronts"]])
    if shape.geom_type == "Polygon" and len(shape.interiors) == 1:
        return Polygon(shape.interiors[0])


class Pen:
    def __init__(self, path, width=800, height=1030):
        self.w = width
        self.h = height
        self.c = Canvas(path, pagesize=(width, height), invariant=True)
        self.c.setAuthor("MediPlan")
        self.c.setTitle("10   Layout 建筑形制与整层生成机制")

    def text(self, x, y, v, n=16, col=ink, b=False, limit=800, align=0):
        v = str(v)
        f = "b" if b else "t"
        self.c.setFont(f, min(n, limit * n / max(0.01, pdfmetrics.stringWidth(v, f, n))))
        self.c.setFillColor(HexColor(col))
        [self.c.drawString, self.c.drawCentredString, self.c.drawRightString][align](x, self.h - y, v)

    def line(self, x, y, u, v, col=ink, size=0.7):
        self.c.setStrokeColor(HexColor(col))
        self.c.setLineWidth(size)
        self.c.line(x, self.h - y, u, self.h - v)

    def rect(self, x, y, a, b, col, edge=None, size=0.7):
        self.c.setFillColor(HexColor(col))
        self.c.setLineWidth(size)
        if edge:
            self.c.setStrokeColor(HexColor(edge))
        self.c.rect(x, self.h - y - b, a, b, fill=1, stroke=int(bool(edge)))

    def graph(self, t, x, y, w, h):
        net = t["links"]
        keys = list(dict.fromkeys([k for e in net for k in e]))
        ring = t["concept"].get("court", {}).get("fronts", [])
        import networkx as nx

        graph = nx.Graph(net)
        cycles = nx.cycle_basis(graph)
        if cycles:
            loop = cycles[0]
            branches = graph.copy()
            branches.remove_edges_from(zip(loop, loop[1:] + loop[:1]))
            keys = [z for a in loop for z in nx.dfs_preorder_nodes(branches, a)]
        else:
            keys = list(nx.dfs_preorder_nodes(graph, next(k for k in graph if graph.degree(k) == 1)))
        keys = list(dict.fromkeys(keys))
        pts = {
            k: (
                x + w * (0.5 + 0.365 * math.cos(2 * math.pi * j / len(keys) + math.pi)),
                y + h * (0.5 + 0.358 * math.sin(2 * math.pi * j / len(keys) + math.pi)),
            )
            for j, k in enumerate(keys)
        }
        for a, z in net:
            self.line(*pts[a], *pts[z], teal, 2.4)
        for k, (u, v) in pts.items():
            self.rect(u - 24, v - 11, 48, 22, pale, teal)
            self.text(u, v + 5, names.get(k, k), 13, teal, True, 45, 1)

    def plan(self, t, x, y, w, h, detail=True, large=False):
        d = places(t, detail)
        boxes = d.get("boxes")
        if not boxes:
            self.rect(x, y, w, h, "#FAF4F0")
            self.text(x + w / 2, y + h * 0.45, t["coarse"]["status"], 21, brown, True, w * 0.88, 1)
            self.text(x + w / 2, y + h * 0.65, "无可用几何", 16, brown, False, w * 0.87, 1)
            return
        actual = "doors" in d
        l, b, u, v = union_all([box(*r) for r in boxes.values()]).bounds
        s = min((w - 47) / (u - l), (h - 42) / (v - b))

        def xy(a, z):
            return x + w / 2 + s * (a - (u + l) / 2), y + h / 2 - s * (z - (v + b) / 2)

        yard = court(t, boxes)
        if yard:
            a, z, c, e = yard.bounds
            X, Y = xy(a, e)
            self.rect(X, Y, s * (c - a), s * (e - z), "#E4F2CA")
            self.text(*xy((a + c) / 2, (z + e) / 2), "庭院", 15, teal, True, s * (c - a) - 2, 1)
        for k, (a, z, c, e) in boxes.items():
            X, Y = xy(a, e)
            ww, hh = s * (c - a), s * (e - z)
            name, color = fmt(t, k)
            self.rect(X, Y, ww, hh, color, ink, min(2, 0.115 * s))
            if large and actual:
                area = t["result"]["check"]["areas"][k]
                self.text(X + ww / 2, Y + hh / 2 - 1, name, min(14, hh * 0.36), ink, True, max(1, ww - 3), 1)
                self.text(
                    X + ww / 2,
                    Y + hh / 2 + min(13, 0.35 * hh),
                    f"{k if k in p['rooms'] else ''} {area:.1f}㎡",
                    11,
                    grey,
                    False,
                    max(1, ww - 4),
                    1,
                )
            elif min(ww, hh) > 5:
                self.text(
                    X + ww / 2,
                    Y + hh / 2 + min(5, hh * 0.2),
                    name,
                    min(17, hh * 0.62),
                    ink,
                    k in names,
                    max(1, ww - 2),
                    1,
                )
        for a, z in d.get("columns", []):
            X, Y = xy(a, z)
            self.rect(X - 0.18 * s, Y - 0.18 * s, 0.36 * s, 0.36 * s, ink)
        for door in d.get("doors", []):
            j = door["axis"]
            X, Y = xy(*door["point"])
            dx, dy = j * s * door["width"] / 2, (1 - j) * s * door["width"] / 2
            outer = door["kind"] == "interface"
            color = (
                brown
                if outer
                else (
                    "#BC7026"
                    if door["kind"] == "window"
                    else "#106DA7" if "patient" in door["roles"] else purple
                )
            )
            for co, width in [("#FFFFFF", 0.33), (color, 0.18)]:
                self.line(X - dx, Y - dy, X + dx, Y + dy, co, max(1, s * width))
            if outer:
                f = -1 if abs(boxes[door["a"]][j] - door["point"][j]) < 0.01 else 1
                self.text(
                    X + (1 - j) * f * 15,
                    Y + 4 - j * f * 10,
                    dict(main="公众", staff="医护", waste="污物", logistics="补给")[door["b"][1:]],
                    11,
                    brown,
                    True,
                    26,
                    1,
                )
        self.text(x + w - 2, y + 12, "北 ↑", 11, grey, True, 34, 2)


def mobile(n, items, title, notes):
    assert 1 <= len(items) <= 4
    buf = BytesIO()
    q = Pen(buf, 800, 1030)
    q.text(32, 45, f"MEDIPLAN     /     10      +      {n:02}    离线实验    ·    86 间", 20, teal, True)
    q.text(32, 99, title, 32, ink, True, 734)
    q.line(32, 128, 768, 128, teal, 2)
    H = 668 / len(items)
    for j, (k, label) in enumerate(items):
        t = load(k + ".json")
        y = 151 + j * H
        success = not t["errors"]
        full = t["mode"] == "detail" and success
        q.text(32, y + 12, k + "    " + label, 21, ink, True, 340)
        q.text(
            32,
            y + 45,
            (
                "完整几何"
                if full
                else (
                    "粗排通过"
                    if success
                    else "粗排失败" if not t["coarse"].get("boxes") else "粗排可用，精排失败"
                )
            ),
            17,
            teal if success else brown,
            True,
            309,
        )
        q.graph(t, 27, y + 51, 249, min(H - 66, 202))
        if len(items) == 1:
            q.plan(t, 24, y + 231, 752, 403)
            q.text(335, y + 76, "到达厅至医技", 18, grey)
            q.text(335, y + 113, "公共图有 " + str(len(t["paths"])) + " 条简单路径", 21, teal, True)
            q.text(335, y + 155, "下图为" + ("复核通过的离线平面" if full else "未完成的组团粗排"), 18, ink)
        else:
            q.plan(t, 318, y - 9, 442, H - 22)
        q.line(32, y + H - 16, 768, y + H - 16, "#CCD8D9")
    for j, t in enumerate(notes):
        q.text(32, 849 + j * 36, t, 19, ink, False, 738)
    q.text(32, 999, "同一中型任务    /    研究者提供结构意图    /    未正式选案", 16, grey)
    q.c.showPage()
    q.c.save()
    path = W / f"previews/round{n:02}.png"
    assert not path.exists()
    f = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    f[0].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(str(path))
