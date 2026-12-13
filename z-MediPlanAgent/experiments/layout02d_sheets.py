"""Render measured geometries at a common scale. No schematic substitution of opening locations."""
from collections import Counter
from html import escape
from pathlib import Path
import sys

from shapely import Polygon, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.layout_evidence import read, shape

INK, BLUE, SUB = "#172f39", "#00685f", "#45616a"
PALETTE = {"入口": "#f8d594", "公共服务": "#f7eed8", "诊疗": "#dce9f8", "检查取药": "#d5ebe6",
           "医护后勤": "#e7e2f0", "公共交通": "#dcefeb", "受控交通": "#c5d5e6",
           "污物转运": "#ead6d1", "未定内孔": "#f69b86"}
FACTOR = 100/3
TITLES = {"A": "自由嵌入", "B": "固定分区后切分", "C": "区域与房间协同分割"}


def category(s):
    if s["type"] == "entrance":
        return "入口"
    if s["type"] == "corridor":
        if "污物" in s["name"]:
            return "污物转运"
        return "受控交通" if any(k in s["name"] for k in ("受控", "医护")) else "公共交通"
    return {"public": "公共服务", "care": "诊疗", "therapy": "诊疗", "clinical": "诊疗",
            "diagnostic": "检查取药", "support": "医护后勤"}[s["group_id"]]


def text(x, y, label, size=18, color=INK, weight=400, anchor="start", turn=0):
    return (f'<text x="{x:g}" y="{y:g}" transform="rotate({turn} {x:g} {y:g})" '
            f'font-size="{size:g}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">'
            f'{escape(str(label))}</text>')


def line(x, y, u, v, width=1, color=INK, dash="none"):
    return (f'<path d="M{x:.2f},{y:.2f}L{u:.2f},{v:.2f}" stroke="{color}" '
            f'stroke-width="{width}" stroke-dasharray="{dash}"/>')


def rect(x, y, width, height, color, edge="none", stroke=1):
    return (f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}" '
            f'fill="{color}" stroke="{edge}" stroke-width="{stroke}"/>')


def scale(x, y):
    parts = []
    for i in range(5):
        parts.append(rect(x+i*FACTOR, y, FACTOR, 8, INK if i%2==0 else "white", INK))
    return "".join(parts) + text(x, y-9, "0", 15) + text(x+5*FACTOR, y-9, "5 m", 15, anchor="end")


def svg(width, height, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" font-family="Arial, Microsoft YaHei, sans-serif">'
            f'<rect width="100%" height="100%" fill="white"/>{body}</svg>')


def outline(ring, project, fill, edge, pen):
    d = " L".join("%.2f,%.2f" % project(x, y) for x, y in ring.coords)
    return f'<path d="M{d}Z" fill="{fill}" stroke="{edge}" stroke-width="{pen}"/>'


def plan(folder, cx, cy):
    data, audit = read(folder/"floor_layout.json"), read(folder/"audit.json")
    rooms = {s["id"]: shape(s) for s in data["spaces"]}
    footprint = union_all(list(rooms.values()))
    assert audit["status"] == "passed" and isinstance(footprint, Polygon)
    xmin, ymin, xmax, ymax = footprint.bounds
    out = []
    put = out.append

    def project(x, y):
        return cx+(x-(xmin+xmax)/2)*FACTOR, cy-(y-(ymin+ymax)/2)*FACTOR

    x, y = project(xmin, ymax)
    u, v = project(xmax, ymin)
    put(line(x, y-36, u, y-36, 1, SUB))
    put(line(x-36, y, x-36, v, 1, SUB))
    for a in [x, u]:
        put(line(a, y-46, a, y-11, 1, SUB))
        put(line(a-5, y-31, a+5, y-41, 2))
    for b in [y, v]:
        put(line(x-46, b, x-11, b, 1, SUB))
        put(line(x-41, b+5, x-31, b-5, 2))
    put(text(cx, y-44, f"{(xmax-xmin)*1000:.0f}", 17, SUB, 500, "middle"))
    put(text(x-44, cy, f"{(ymax-ymin)*1000:.0f}", 17, SUB, 500, "middle", -90))
    total = Counter(s["name"] for s in audit["spaces"])
    for hole in footprint.interiors:
        put(outline(hole, project, PALETTE["未定内孔"], "none", 0))
    overlay = folder.name == "offset"
    use = read(folder/"use.json")
    for s in audit["spaces"]:
        k = s["id"]
        poly = rooms[k]
        put(outline(poly.exterior, project, PALETTE[category(s)], INK, 3.3))
        a, b, d, e = poly.bounds
        w, h = FACTOR*(d-a), FACTOR*(e-b)
        tx, ty = project(*poly.centroid.coords[0])
        name = s["name"]
        if total[name] > 1:
            name += " " + k.split(":")[-1]
        if overlay and k in use["waiting"]:
            for l, bot, right, top in use["waiting"][k]["seats"]:
                put(rect(*project(l, top), (right-l)*FACTOR, (top-bot)*FACTOR, "#b7d5c9", BLUE, .9))
        if overlay and use["as_drawn"].get(k):
            for code, fill, word in [("bed", "#ace0d8", "查体"), ("desk", "#fbd798", "问诊"),
                                     ("lane", "#ffffff", "留空")]:
                l, bot, right, top = use["as_drawn"][k][code]
                put(rect(*project(l, top), (right-l)*FACTOR, (top-bot)*FACTOR, fill, SUB))
                ax, ay = project((l+right)/2, (bot+top)/2)
                put(text(ax, ay+4, word, 13, INK, 600, "middle"))
            continue
        breaks = {"普通诊室": 2, "患者卫生间": 2, "入口服务交通区": 4, "患者分流通道": 2,
                  "受控工作通道": 2, "挂号咨询台": 2, "普通门诊候诊": 2, "患者主入口": 2,
                  "门诊取药窗口": 2, "医护兼洁供入口": 3, "门诊处置室": 2, "洁物存储间": 2,
                  "污物转运出口": 2, "污物转运走廊": 2, "影像检查室": 2, "护士工作站": 2,
                  "污物暂存间": 2}
        split = breaks.get(s["name"], 3)
        if w < 106 and len(name) >= 5 and h >= 86:
            lines = [name[:split], name[split:]]
        else:
            lines = [name]
        size = min(18, (w-10)/max(map(len, lines)), (h-15)/(len(lines)+1))
        if size < 12.3:
            lines = [name[:split], name[split:]]
            size = min(16, (w-8)/max(map(len, lines)), (h-10)/3)
        for idx, part in enumerate(lines):
            put(text(tx, ty+(idx-len(lines)/2)*size*1.16+size*.35, part, size, INK, 600, "middle"))
        put(text(tx, ty+len(lines)*size*.58+size*.35, f'{s["area_m2"]:.2f}',
                 min(15, size), SUB, 500, "middle"))
    put(outline(footprint.exterior, project, "none", INK, 5.8))
    for d in audit["openings"]:
        assert d["status"] == "valid"
        (a, b), (p, q) = [project(*point) for point in d["segment_m"]]
        put(line(a, b, p, q, 7, "#ffffff"))
        external = d["to_id"] is None
        put(line(a, b, p, q, 1.6, BLUE, "4 3"))
        for i, j in [(a,b), (p,q)]:
            dx, dy = (4, 0) if a == p else (0, 4)
            put(line(i-dx, j-dy, i+dx, j+dy, 2.2))
        if external:
            i, j = (a+p)/2, (b+q)/2
            sign = 1 if abs(i-project(rooms[d["from_id"]].bounds[0], 0)[0])<1 else -1
            put(f'<path d="M{i-sign*5},{j} l{-sign*19},-9 v18Z" fill="{BLUE}"/>')
    return "".join(out)


def locator(folder, x, y):
    data = read(folder/"floor_layout.json")
    site = data["site"]
    land, build = shape(site["boundary"]), shape(site["buildable_areas"][0])
    geom = union_all([shape(s) for s in data["spaces"]])
    a, b, u, v = land.bounds
    k = 297/(u-a)

    def tr(i, j):
        return x+k*(i-a), y+k*(v-j)

    out = [outline(land.exterior, tr, "#fbfcfc", SUB, 1.2),
           outline(build.exterior, tr, "#edf1ef", "#729288", 1.1),
           outline(geom.exterior, tr, "#506c79", INK, 1)]
    for d in read(folder/"audit.json")["openings"]:
        if d["to_id"] is None:
            pts = [tr(*p) for p in d["approach"]["points_m"]]
            for start, end in zip(pts, pts[1:]):
                out.append(line(*start, *end, 2, "#be4b2f"))
    return "".join(out)


def legend(y):
    parts = []
    for i, (word, color) in enumerate(PALETTE.items()):
        x = 70+173*i
        parts.extend([rect(x, y-16, 28, 18, color, SUB, .5), text(x+40, y, word, 17)])
    return "".join(parts)


def sheet(folder, num, n, method, title, subtitle):
    res, use = read(folder/"result.json"), read(folder/"use.json")
    m = res["metrics"]
    p = m["flows"]["patient"]
    e = m["mean_absolute_area_deviation_m2"]*m["room_area_targets"]
    overlay = folder.name == "offset"
    values = [("空间占用并集", f'{m["occupied_m2"]:.2f} m²'), ("已定净面积绝对偏差和", f"{e:.2f} m²"),
              ("围合内孔", f'{m["courtyard_holes_m2"]:.2f} m²'), ("走廊面积", f'{m["corridor_m2"]:.2f} m²'),
              ("患者路径均值", f'{p["mean_m"]:.2f} m'), ("患者路径 P90", f'{p["p90_m"]:.2f} m'),
              ("已落实直通", f'{m["approved_access_realized"]} / {m["approved_access_total"]}'),
              ("活动区试排", f'{sum(map(bool, use["as_drawn"].values()))} / 3')]
    parts = [rect(66, 56, 10, 103, BLUE), text(98, 81, f"MEDIPLAN    /    LAYOUT  02D      +      {n} 个空间实例", 21, BLUE, 600),
             text(96, 145, title, 42, INK, 700), text(2030, 90, f"02D  —  {num:02d}", 30, INK, 600, "end"),
             text(2030, 142, "单层门诊   /   建筑空间组织实验", 20, SUB, 400, "end"),
             line(65, 189, 2035, 189, 2), text(68, 241, subtitle, 22, SUB),
             plan(folder, 880, 737), line(1680, 222, 1680, 1300, 1.2, "#aabbbb"),
             text(1720, 247, "场地与入口接驳", 22, INK, 600), locator(folder, 1720, 272),
             text(1720, 552, "示意缩图   /   浅色为可建范围", 17, SUB)]
    for i, (name, value) in enumerate(values):
        y = 610 + i*83
        parts.extend([line(1720, y-19, 2020, y-19, 1, "#bbc8c8"), text(1720, y+5, name, 16, SUB),
                      text(1720, y+39, value, 26, INK, 600)])
    parts.extend([legend(1240), scale(1450, 1163),
                  text(70, 1290, "墙线中断及虚线为实算开口，三角指示出入口。挂号与取药公共侧为服务到达界面，柜台与门禁待定。" if not overlay
                       else "诊室中绿色为单侧查体区，黄色为问诊区，白色为室内留空带。候诊区格线表示一排试摆位置，不代表核定席位。", 18, SUB),
                  line(65, 1330, 2035, 1330, 2), text(68, 1384, f"{method}    /    八线程    ·    种子 2029    ·    {res['geometry_sha256'][:12]}", 19, BLUE, 600),
                  text(68, 1420, "净空间示意，未计墙厚。未核门扇、构造、真实采光、消防或感染控制。", 17, SUB),
                  text(2030, 1393, "A3    /    1∶150     ·     尺寸 mm     ·     面积 m²", 22, INK, 600, "end")])
    return svg(2100, 1485, "".join(parts))


def transfer_detail(root, index):
    """Enlarge the three service endpoints equally and plot their audited line inside the corridor."""
    chunks = [rect(66, 56, 10, 103, BLUE), text(98, 81, "MEDIPLAN    /    LAYOUT  02D      +      21 个空间实例", 21, BLUE, 600),
              text(96, 145, "同样的转运面积，门位改变了什么", 42, INK, 700),
              text(2030, 90, f"02D  —  {index:02d}", 30, INK, 600, "end"),
              text(2030, 142, "局部放大   /   仅显示污物转运走廊", 20, SUB, 400, "end"),
              line(65, 189, 2035, 189, 2)]
    code = "brief:service_hall:1"
    for i, (path, name) in enumerate([("return/straight8", "直排"), ("return/fold8", "折回"),
                                      ("guard/fold8", "折回并调整接入端")]):
        folder = root/path
        audit = read(folder/"audit.json")
        room = next(v for v in audit["spaces"] if v["id"] == code)
        x, y, u, v = room["bounds_m"]
        route = next(v for v in audit["circulation"] if v["flow_id"] == "W_exit")
        segment = next(v for v in route["parts"] if v["space_id"] == code)
        base = 395+350*i

        def tr(a, b):
            return 735+(a-x)*65, base+((v+y)/2-b)*65

        chunks.extend([text(76, base-45, name, 29, BLUE, 700),
                       text(76, base+11, f"{u-x:g} × {v-y:g} m     /     {room['area_m2']:.2f} m²", 24),
                       text(76, base+62, f"廊内路径    {segment['length_m']:.2f} m", 24),
                       rect(*tr(x, v), (u-x)*65, (v-y)*65, PALETTE["污物转运"], INK, 4)])
        for door in audit["openings"]:
            if code not in (door["from_id"], door["to_id"]):
                continue
            a, b = (tr(*p) for p in door["segment_m"])
            chunks.extend([line(*a, *b, 8, "white"), line(*a, *b, 2, BLUE, "5 4")])
        points = [tr(*p) for p in segment["points_m"]]
        for a, b in zip(points, points[1:]):
            chunks.append(line(*a, *b, 5, "#a33822"))
        for (a, b), label in zip([points[0], points[-1]], ["暂存间", "出口"]):
            dx = -80 if label == "暂存间" and i == 0 else 62 if label == "出口" else 0
            chunks.append(text(a+dx, b+(38 if dx==0 else 7), label, 21, INK, 600, "middle"))
        chunks.extend([text(1730, base-16, "方案指纹", 18, SUB),
                       text(1730, base+20, read(folder/"result.json")["geometry_sha256"][:12], 23, INK, 600),
                       line(65, base+174, 2035, base+174, 1, "#bbc8c8")])
    chunks.extend([text(75, 1330, "红线连接暂存间与转运出口两道门的中心。三案统一放大，未旋转。线外部分仍须核对转运车回转、停靠及清洁需求。", 22, SUB),
                   text(75, 1404, "出入口可内退 8 m    /    八线程    ·    种子 2029", 20, BLUE, 600),
                   text(2030, 1404, "A3   /   1 m 对应纸面 13 mm", 20, INK, 600, "end")])
    return svg(2100, 1485, "".join(chunks))


def main(root):
    folder = root/"sheets"
    folder.mkdir(exist_ok=True)
    sheets = []
    for n in (17, 21):
        base = root/"eight"/f"formal{n}"
        page = [text(70, 74, f"单层门诊  /  {n} 实例", 36, INK, 700),
                text(1740, 72, "02D     •     同尺度比较     /     2029", 22, BLUE, 600, "end")]
        for pos, method in enumerate("ABC"):
            path = base/method/"2029"
            m = read(path/"result.json")["metrics"]
            st = f'占用 {m["occupied_m2"]:.2f} m²     /     内孔 {m["courtyard_holes_m2"]:.2f} m²     /     患者均程 {m["flows"]["patient"]["mean_m"]:.2f} m'
            title = method + "    " + TITLES[method]
            top = 120+pos*920
            page.extend([line(68, top, 1742, top, 2), text(70, top+48, title, 27, BLUE, 600),
                         text(1740, top+48, st, 21, SUB, 400, "end"), plan(path, 920, top+505)])
            sheets.append((path, n, method, title, "原始生成方案。房间下方为实测净面积，图中保留全部实际开口。"))
        page.extend([legend(2922), scale(1550, 2916),
                     text(70, 2970, "白色断线为开口，三角为外部出入口。外包尺寸 mm，面积 m²。三案均按空间并集居中，未旋转。", 18, SUB)])
        (folder/f"compare{n}.svg").write_text(svg(1810, 3010, "".join(page)), encoding="utf-8")
        more = [(0, "诊疗与护士站同排", "诊疗组连成一片，检查候诊沿侧边接入两间采样室。"),
                (5, "端厅与双侧通道", "患者入口靠近端厅，诊室转为纵向排列。检查候诊沿侧边分配门位。")] if n==17 else [
                (2, "沿街入口与集中后台", "患者从公共走廊下侧进入，检查候诊被压缩。比较长路径与后台工作距离。")]
        for variant, title, sub in more:
            sheets.append((base/"C"/"2029"/f"v{variant}", n, f"C{variant}", title, sub))
        sheets.append((base/"C"/"2029"/"offset", n, "C+", "诊室门位与使用区试排",
                       "只在原有共墙上调整诊室门位。两处开口间的留空带用于检验布置余量，不允许借诊室穿行。"))
    for code, label, note in [
        ("straight8", "直排转运与室外接驳", "东侧转运走廊沿医护通道延伸。入口可从可建网格边线向内退让最多 8 m。"),
        ("fold8", "转运折回与室外接驳", "保留原三处场地锚点，污物转运段折回医护侧。室外接驳代价见右上角缩图及报告。"),
    ]:
        path = root/"return"/code
        if (path/"audit.json").is_file():
            sheets.append((path, 21, "C  场地敏感性", label, note))
    guarded = root/"guard/fold8"
    if (guarded/"audit.json").is_file():
        sheets.append((guarded, 21, "C  门位敏感性", "折回转运与两端接入",
                       "暂存间门心位于转运廊西端四分之一区间。对照前页，廊内两道门拉开，东侧出口随之东移。"))
        sheets.append((guarded/"offset", 21, "C  门位敏感性", "折回方案的诊室试排",
                       "转运段维持上页位置，只沿共墙移动普通诊室两侧开口。试排未计洗手盆、隔帘及门扇。"))
    body = []
    for index, (path, n, method, title, sub) in enumerate(sheets, 1):
        drawing = sheet(path, index, n, method, title, sub)
        (folder/f"{index:02d}.svg").write_text(drawing, encoding="utf-8")
        body.append(f'<section>{drawing}</section>')
    if all((root/p/"audit.json").is_file() for p in ["guard/fold8", "return/fold8", "return/straight8"]):
        index = len(body)+1
        drawing = transfer_detail(root, index)
        (folder/f"{index:02d}.svg").write_text(drawing, encoding="utf-8")
        body.append(f'<section>{drawing}</section>')
    style = """@page { size:420mm 297mm; margin:0 } body {margin:0;background:#ccc}
    section{break-after:page;width:420mm;height:297mm} section:last-child{break-after:auto}
    svg{width:100%;height:100%;display:block} @media screen{section{margin:20px auto;max-width:100%;height:auto}}"""
    (folder/"atlas.html").write_text('<!doctype html><meta charset="utf-8"><title>Layout 02D</title>'
                                     + f'<style>{style}</style>' + "".join(body), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
