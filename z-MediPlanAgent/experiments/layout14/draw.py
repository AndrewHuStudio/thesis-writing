"""Vector building and grid sheets. Both views read the same issued world geometry."""

from collections import Counter
from pathlib import Path

import pymupdf as pdf

from experiments.layout10.draw import (
    FONT,
    GREY,
    INK,
    PALE,
    SEA,
    VIOLET,
    Canvas,
    View,
)
from experiments.layout12.draw import bar, keyplan, legend, north, paint
from experiments.layout12.draw_symbols import obstacle_boxes, portals

from .draw_dims import (
    GRID,
    GRID_MODES,
    PIER,
    axes,
    column_boxes,
    measurements,
    mm,
    outside,
    symbol_key,
    view_bounds,
)

WIDTH, HEIGHT = 2304, 1520
FRAME = (151, 223, 1793, 1282)


class Board(Canvas):
    def __init__(self, doc):
        self.page = doc.new_page(width=WIDTH, height=HEIGHT)
        self.shape = self.page.new_shape()
        for key, font in FONT.items():
            self.page.insert_font(fontname=key, fontbuffer=font.buffer)


def start(doc, title, kind, code, note):
    g = Board(doc)
    g.text(49, 43, "MEDIPLAN   /   LAYOUT  14           " + kind, 18, SEA, True)
    g.text(47, 101, title, 43, INK, True, limit=1580)
    g.text(2255, 43, f"医院首层平面研究     /     {len(doc):02}", 18, GREY, True, 1)
    g.text(2255, 99, code, 35, SEA, True, 1, 560)
    g.line((49, 127), (2255, 127), SEA, 1.65)
    g.line((49, 1434), (2255, 1434), PALE, 1.6)
    g.text(49, 1481, note, 21, INK, True, limit=1580)
    g.text(2255, 1481, "概念研究    /    未验证承载、施工及规范合规性", 17, GREY, False, 1)
    return g


def placement(a, b, w, h, rw, rh, avoid):
    """Prefer unoccupied central space, including room faces next to openings."""
    if not avoid:
        return a, b

    def cost(point):
        i, j = point
        score = 0
        for x, y, u, v in avoid:
            dx = min(i + rw / 2, u) - max(i - rw / 2, x)
            dy = min(j + rh / 2, v) - max(j - rh / 2, y)
            score += max(0, dx) * max(0, dy)
        return score + 0.001 * ((a - i) ** 2 + (b - j) ** 2)

    steps = (0, -0.22, 0.22, -0.43, 0.43)
    return min(((a + i * (w - rw), b + j * (h - rh)) for i in steps for j in steps), key=cost)


def room_text(g, f, r, record, avoid, *, grid=False, clip=None, simple=False):
    x, y, u, v = r["clear"]
    a, b = f(((x + u) / 2, (y + v) / 2))
    w, h = (u - x) * f.s, (v - y) * f.s
    if clip and not clip.contains((a, b)):
        return
    corridor = r["kind"] == "corridor"
    if corridor and max(w, h) < 73:
        return
    name = r["name"]
    if name in {"候诊厅", "诊室", "分诊台", "检查室"} and len(r["group"]) <= 4:
        name = r["group"] + name
    size = min(16 if corridor else 24, f.s * (0.64 if r["kind"] in ("hall", "lobby") else 0.54))
    labels = [name]
    if corridor and w < 0.5 * h and len(name) * size * 1.4 < h:
        labels = list(name)
    elif w < len(name) * size * 1.05 and len(name) > 4 and h > 4 * size:
        k = (len(name) + 1) // 2
        labels = [name[:k], name[k:]]
    rows = [(label, 1.0, not corridor, GREY if corridor or grid else INK) for label in labels]
    if not simple and not grid and not corridor:
        rows.append((" × ".join(record["room_mm"][r["id"]]), 0.79, True, SEA))
        if h > size * (len(rows) + 1) * 1.42 and w > 4 * size:
            rows.append((f"{record['room_usable_m2'][r['id']]:.1f} m²", 0.75, False, GREY))
    glyphs = max(FONT["CB" if bold else "CN"].text_length(s, fontsize=k) for s, k, bold, _ in rows)
    units = [1.17 * k for _, k, _, _ in rows]
    size = min(size, 0.91 * w / glyphs, 0.83 * h / sum(units))
    rw, rh = glyphs * size, sum(units) * size
    a, b = placement(a, b, w, h, rw, rh, avoid)
    if clip and not clip.contains(pdf.Rect(a - rw / 2 - 1, b - rh / 2 - 2, a + rw / 2 + 1, b + rh / 2 + 2)):
        return
    yy = b - rh / 2
    for (s, k, bold, col), height in zip(rows, units, strict=True):
        g.text(a, yy + height * size * 0.79, s, k * size, col, bold, 0.5)
        yy += height * size


def room_names(g, f, p, data, route=None, **kwargs):
    avoid = obstacle_boxes(p, f, route)
    boxes = list(data["columns_m"].values())
    for r in p["rooms"]:
        obstacles = avoid[r["id"]]
        x, y, u, v = r["clear"]
        for a, b, c, d in boxes:
            if c > x and a < u and b < v and d > y:
                obstacles.append((*f((a, d)), *f((c, b))))
        room_text(g, f, r, data, obstacles, **kwargs)


def interior(g, p, f, data, *, grid=False, simple=False, clip=None, numbered=True, route=None):
    paint(g, p, f, names=False, numbered=numbered, clip=clip)
    if grid and not clip:
        x, y, u, v = view_bounds(p, True)
        axes(g, f, data, (*f((x, v)), *f((u, y))))
    column_boxes(g, f, data)
    room_names(g, f, p, data, grid=grid, simple=simple, clip=clip, route=route)


def panel(g, p, data, grid):
    left, right = 1948, 2256
    g.line((1916, 148), (1916, 1402), PALE, 1.3)
    g.text(left, 180, GRID_MODES[data["mode"]], 24, SEA, True)
    entries = portals(p)
    if p.get("project", {}).get("layout_site"):
        keyplan(g, p, p["project"], (left, 207, right, 434), entries)
        g.text(left, 459, "用地红线、可建区与建筑轮廓", 16, GREY)
        g.text(left, 490, "空心点为接近点，实心点为外门。", 16, GREY)
    else:
        g.text(left, 268, "未提供场地总图。", 17, GREY)
    g.line((left, 521), (right, 521), PALE)
    g.text(left, 559, "外门与首接空间", 21, SEA, True)
    step = min(36, 258 / max(len(entries), 1))
    for i, entry in enumerate(entries):
        y = 602 + step * i
        g.text(left, y, entry.code + "   " + entry.label, min(17, step * 0.65), entry.color, True, 0, 153)
        g.text(right, y, entry.target, min(17, step * 0.65), INK, False, 1, 139)
    g.line((left, 873), (right, 873), PALE)
    if grid:
        g.text(left, 912, "柱网与轴距", 21, SEA, True)
        nx, ny = map(len, data["axes_m"].values())
        g.text(left, 955, f"数字轴 {nx} 条   /   字母轴 {ny} 条", 17, INK)
        g.text(left, 988, f"平面柱位共 {len(data['columns_m'])} 处", 17, INK)
        sizes = Counter((mm(u - x), mm(v - y)) for x, y, u, v in data["columns_m"].values())
        for i, ((w, h), n) in enumerate(sizes.most_common(2)):
            g.text(left, 1025 + 30 * i, f"{w} × {h} mm     /     {n} 处", 16, PIER, True)
        loss = sum((u - x) * (v - y) for x, y, u, v in (r["clear"] for r in p["rooms"]))
        loss = max(0, loss - sum(data["room_usable_m2"].values()))
        g.text(left, 1092, f"柱占室内净地面    {loss:.2f} m²", 17, INK)
        g.text(left, 1129, "轴线交点不一定有柱。", 16, GREY)
        g.text(left, 1164, "轴号自西向东、自南向北递增。", 16, GRID)
        g.text(left, 1194, "虚线表示定位轴，间距以毫米计。", 16, GRID)
    else:
        g.text(left, 912, "功能分区", 21, SEA, True)
        legend(g, p, left, 952, 1152)
        g.text(left, 1158, "房间净尺寸    /    东西 × 南北", 17, SEA, True)
        g.text(left, 1192, "净距按墙内面量取，面积扣除柱脚。", 16, GREY)
    g.line((left, 1224), (right, 1224), PALE)
    if data["columns_m"]:
        if grid:
            symbol_key(g, left, 1263, "柱截面")
        else:
            g.rect(left, 1250, left + 14, 1264, PIER)
            g.text(left + 26, 1263, "柱截面", 16)
    g.line((left, 1295), (left + 22, 1295), VIOLET, 2.4)
    g.text(left + 31, 1301, "服务窗", 16)
    g.line((left + 175, 1295), (left + 196, 1295), SEA, 2)
    g.text(left + 205, 1301, "门扇与弧", 16)
    g.text(left, 1354, "尺寸用毫米，面积用平方米。", 16, GREY)
    g.text(left, 1386, "设备符号表示平面占位。", 16, GREY)


def sheet(doc, plan, *, grid=False, title="", code="", note="", tag=""):
    data = measurements(plan)
    kind = "柱网协调平面" if grid else "建筑功能平面"
    g = start(
        doc,
        title or kind,
        tag or kind + "    /    上北",
        code,
        note or "总尺寸取外墙外缘最大跨度。标注四舍五入至毫米，实际面积与轴距按原始几何计算。",
    )
    f = View(view_bounds(plan, grid), FRAME)
    interior(g, plan, f, data, grid=grid)
    outside(g, f, data)
    panel(g, plan, data, grid)
    if grid:
        bar(g, f, 1948, 1419, 225)
    else:
        bar(g, f, 53, 1407, 240)
    north(g, f, 1851, 1396)
    g.finish()
    return g.page


def render(plan, output_png, *, width=1300, **kwargs):
    path = Path(output_png)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pdf.open() as doc:
        page = sheet(doc, plan, **kwargs)
        s = width / WIDTH
        page.get_pixmap(matrix=pdf.Matrix(s, s)).save(path)
    return path


def render_pdf(plan, output_pdf, **kwargs):
    path = Path(output_pdf)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pdf.open() as doc:
        sheet(doc, plan, **kwargs)
        doc.subset_fonts()
        doc.save(path, garbage=4, deflate=True)
    return path
