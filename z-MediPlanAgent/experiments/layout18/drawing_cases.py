"""Vector rereading of annotated hospitals. Coordinates preserve image orientation."""

from functools import lru_cache
from hashlib import sha256

import shapely as sh

from experiments.layout10.draw import BASE, FONT, GREY, INK, SEA, View
from core.workspace import ROOT
from experiments.layout14.batch import read, write
from experiments.layout16.draw import PALETTE
from experiments.layout17.draw import arrow

from .drawing import ART, CORAL, FOLDER, LINE, Board, issued, scalebar
from .plates import extract


@lru_cache(maxsize=1)
def examples():
    return read(FOLDER / "research/examples.json")


def tint(row):
    mapping = {
        "consultation": PALETTE["门诊诊疗"],
        "treatment": PALETTE["门诊诊疗"],
        "nurse_station": PALETTE["候诊与分诊"],
        "triage": PALETTE["候诊与分诊"],
        "hall": PALETTE["候诊与分诊"],
        "courtyard": "F6F9F3",
        "isolation": "EDB5B0",
        "corridor": PALETTE["公共交通"],
        "vertical_core": PALETTE["垂直交通"],
        "imaging": PALETTE["医学影像"],
        "pharmacy": PALETTE["药房"],
        "service": PALETTE["便民服务"],
        "office": PALETTE["医护工作"],
        "staff_support": PALETTE["医护工作"],
    }
    return mapping.get(row["kind"], "EAE7DF")


def annotation(g, case, frame, inset=False):
    spaces = [(r, sh.Polygon(r["polygon"])) for r in case["spaces"]]
    crop = sh.box(*case["crop"])
    bounds = crop if inset else sh.union_all([p.envelope for _, p in spaces]).envelope
    a, b, c, d = bounds.bounds
    view = View((a, -d, c, -b), frame, pad=12)

    def f(pt):
        return view((pt[0], -pt[1]))

    def pixel_point(pt):
        return (pt[0] - view.x) / view.s, (pt[1] - view.y) / view.s

    shapes = []
    for r, poly in sorted(spaces, key=lambda entry: -entry[1].area):
        for part in sh.get_parts(poly.intersection(bounds)):
            if part.geom_type != "Polygon" or part.area * view.s**2 < 4:
                continue
            g.path([f(p) for p in part.exterior.coords], "42575D", 1.65 if inset else 0.57, tint(r), True)
            shapes.append((r, part))
    if not inset:
        g.path([f(p) for p in crop.exterior.coords], CORAL, 4, closed=True)
        return [], {}
    obstacles = []
    openings = []
    for row in case["openings"]:
        if not bounds.covers(sh.Point(row["point"])):
            continue
        pt = f(row["point"])
        if row["kind"] == "door":
            g.dot(pt, 4.4, SEA, BASE)
        elif row["kind"] == "open_passage":
            g.dot(pt, 4.4, BASE, SEA)
        openings.append(row["id"])
        obstacles.append(sh.Point(*pt).buffer(5))
    names = {}
    for row, poly in sorted(shapes, key=lambda entry: entry[1].area):
        if poly.area * view.s**2 < 360:
            continue
        title = row["name"]
        x, y, u, v = poly.bounds
        max_w = (u - x) * view.s
        lines = [title]
        if len(title) >= 4 and max_w < len(title) * 17.2:
            idx = (len(title) + 1) // 2
            lines = [title[:idx], title[idx:]]
        wide = max(FONT["CB"].text_length(text, fontsize=1) for text in lines)
        anchors = [poly.centroid.coords[0], poly.representative_point().coords[0]]
        for size in (19.5, 17, 15, 13, 11.5, 10):
            placed = False
            for anchor in anchors:
                cx, cy = f(anchor)
                w, h = size * wide / 2 + 1, size * 0.59 * len(lines) + 1
                box = sh.box(cx - w, cy - h, cx + w, cy + h)
                if any(box.intersects(o) for o in obstacles):
                    continue
                if not poly.covers(sh.Polygon([pixel_point(q) for q in box.exterior.coords])):
                    continue
                for j, text in enumerate(lines):
                    g.text(cx, cy - h + (j * 1.16 + 0.95) * size, text, size, INK, True, 0.5)
                obstacles.append(box)
                names[row["id"]] = title
                placed = True
                break
            if placed:
                break
    return openings, names


def comparison(doc, key, ref, predicate, title, label, note):
    case = examples()[key]
    r = issued(ref)
    g = Board(doc, f"案例对读    /    {key}", title, note, "原图标注与生成局部    /    比例分别读取", 1510)
    g.text(54, 220, "01    " + case["title"], 30, INK, True, limit=457)
    g.text(567, 220, "02    放大标注", 30, INK, True)
    g.text(1444, 220, "03    " + label, 30, INK, True, limit=671)
    g.line((528, 175), (528, 1280), LINE, 1.3)
    g.line((1416, 175), (1416, 1280), LINE, 1.3)
    annotation(g, case, (50, 254, 495, 986))
    openings, names = annotation(g, case, (552, 254, 1394, 1258), inset=True)
    g.rect(60, 1034, 83, 1052, None, CORAL, 2)
    g.text(103, 1052, "原图局部位置", 20, INK, True)
    for i, (color, stroke, text) in enumerate([(SEA, BASE, "门中心"), (BASE, SEA, "开敞通口")]):
        g.dot((71, 1090 + i * 43), 6.4, color, stroke)
        g.text(103, 1097 + i * 43, text, 20, GREY)
    g.text(58, 1204, "原图方向，按标注像素坐标绘制。", 19, GREY)
    g.text(58, 1240, "仅表达空间边界与部分开口。", 19, GREY)
    rows = [room for room in r["plan"]["rooms"] if predicate(room)]
    f, labels = extract(g, r, (1444, 273, 2245, 1198), rows)
    scalebar(g, f, 1444, 1266)
    arrow(g, r, 2221, 1247)
    g.line((54, 1312), (2250, 1312), LINE, 1.4)
    g.text(55, 1374, case["note"], 24, SEA, True, limit=2090)
    g.finish()
    return dict(example=key, openings=openings, names=names, labels=labels, scale=f.s)


def held_source():
    meta = read(FOLDER / "holdout-sources.json")["plans"]["94"]
    source = meta["files"]["annotation"]
    path = ROOT.parent / source["path"]
    saved = ART / "holdout94.json"
    if not path.exists():
        snap = read(saved)
        if snap["annotation_sha256"] != source["sha256"]:
            raise ValueError("Invalid held-out illustration")
        return snap
    if sha256(path.read_bytes()).hexdigest() != source["sha256"] or meta["floor"] != "四层":
        raise ValueError("Holdout source changed after freezing")
    data = read(path)
    snap = dict(
        annotation_sha256=source["sha256"],
        counts=meta["counts"],
        spaces=[
            dict(id=s["id"], kind=s["type"], name=s["name"], polygon=s["polygon_px"])
            for s in data["spaces"]
        ],
        openings=[
            dict(id=p["id"], kind=p["kind"], point=p["position_px"])
            for rel in data["relations"]
            for p in rel.get("openings", [])
        ],
        crop=[877, 403, 1126, 656],
    )
    if saved.is_file() and read(saved) != snap:
        raise ValueError("Frozen holdout snapshot changed")
    if not saved.is_file():
        write(saved, snap)
    return snap


def holdout(doc, ref, title):
    r, snapshot = issued(ref), held_source()
    if snapshot["counts"] != r["case"]["vertical"]["1"]:
        raise ValueError("Mismatched holdout programme")
    g = Board(
        doc,
        "独立验证    /    94",
        title,
        "只迁移厅廊直接服务的诊室数量。生成条件采用统一假设场地，未使用原楼层轮廓、柱网或房间位置。",
        "四层标注    /    假设首层",
        1700,
    )
    g.text(54, 220, "01    南京尤家凹社区中心    医疗养老服务中心四层", 29, INK, True)
    annotation(g, snapshot, (52, 258, 1226, 623))
    g.text(54, 694, "02    六间诊室与走道的直接联系", 29, INK, True)
    openings, names = annotation(g, snapshot, (65, 729, 1220, 1491), inset=True)
    g.dot((64, 1548), 6.5, SEA)
    g.text(84, 1554, "原图标注的门中心。左图按像素重绘，保留原图方向。", 20, GREY)
    g.line((1258, 175), (1258, 1583), LINE, 1.4)
    g.text(1302, 220, "03    生成的第二诊组", 29, INK, True)
    rows = [u for u in r["plan"]["rooms"] if u.get("part") == "诊组2"]
    f, labels = extract(g, r, (1300, 254, 2250, 1424), rows)
    scalebar(g, f, 1305, 1491)
    arrow(g, r, 2220, 1464)
    g.text(
        1302, 1554, "三个诊组各有 3、6、2 间诊室。图中一间直面候诊，其余五间分接前后诊廊。", 20, SEA, True
    )
    g.finish()
    return dict(example="94", openings=openings, names=names, labels=labels, scale=f.s)
