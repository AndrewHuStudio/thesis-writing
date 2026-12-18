"""Measured itineraries and site approaches, kept distinct from hypothetical network edges."""

from collections import Counter
from itertools import pairwise
from math import dist

from experiments.layout10.draw import BASE, GREY, INK, PALE, SEA

from .draw import FRAME, bar, heading, keyplan, north, paint, scale_for
from .draw_symbols import portals
from .plate_views import aligned_views, color_key

JOURNEYS = {
    "patient": ("普通就诊往返", "BD422D"),
    "extended": ("含挂号与取药的往返", "BD422D"),
    "exam": ("含检查的就诊往返", "BD422D"),
    "full": ("综合就诊往返", "BD422D"),
    "staff": ("医护到岗", "22589C"),
    "station": ("分诊工作点至诊室", "22589C"),
    "clean": ("洁物供应", "007961"),
    "waste": ("污物外运", "86397E"),
}


def checked_path(record, key="points", length="length_m"):
    points = record[key]
    if len(points) < 2:
        raise ValueError("Incomplete itinerary")
    total = sum(dist(a, b) for a, b in pairwise(points))
    if abs(total - record[length]) > .001:
        raise ValueError(f"Polyline / measurement mismatch {total} vs {record[length]}")
    return points


def overlay(g, f, points, color, *, size=3):
    coords = list(map(f, points))
    g.path(coords, BASE, size + 2.4)
    g.path(coords, color, size)
    for i in [0, -1]:
        g.dot(coords[i], size + 2, color, BASE)


def annotate(g, x, y, num, label, color):
    g.dot((x, y), 11.5, color, BASE)
    g.text(x, y + 4, num, 12, BASE, True, .5)
    g.text(x + 24, y + 5, label, 16, INK, limit=230)


def route_names(p):
    names = {r["id"]: r["name"] for r in p["rooms"]}
    names.update({a.key: a.code + "  " + a.label for a in portals(p)})
    return names


def flow(doc, p, review, code, *, key="full", note=""):
    label, color = JOURNEYS[key]
    trips = review["routes"][key]
    longest = max(trips, key=lambda t: t["length_m"])
    names = route_names(p)
    seq = longest["stops"]
    path = checked_path(longest)
    default = "沿实门段与室内可达折线绘制。重走同一段只显示一条线，里程按实际经过次数累加。"
    g = heading(doc, "医疗流线    /    室内", label + "    " + f"{longest['length_m']:.1f} m", code, note or default)
    f = scale_for(p, FRAME)
    paint(g, p, f, numbered=True, route=path)
    overlay(g, f, path, color)
    g.line((1378, 120), (1378, 1032), PALE)
    g.text(1400, 155, f"{len(trips)} 条记录中的最长行程", 18, SEA, True)
    gap = min(56, 555 / len(seq))
    for i, key_id in enumerate(seq):
        y = 215 + gap * i
        if i < len(seq) - 1:
            g.line((1413, y), (1413, y + gap), "AABCB9")
        annotate(g, 1413, y, str(i + 1), names[key_id], color)
    g.line((1400, 782), (1678, 782), PALE)
    g.text(1400, 820, "本图的量测范围", 18, SEA, True)
    g.text(1400, 861, "起终点按右列顺序计。", 15, GREY)
    g.text(1400, 892, "窗口取服务面，房间取到达点。", 15, GREY)
    g.text(1400, 923, "场外接近距离另计。", 15, GREY)
    g.text(1400, 978, "外门旁的编号与总图一致。", 14, GREY)
    bar(g, f, 44, 1030)
    north(g, f, 1309, 1020)
    color_key(g, 408, 1020)
    g.finish()
    return longest["target"]


def split(doc, p, review, code, *, keys=("clean", "waste"), title="洁物供应与污物外运", note=""):
    note = note or "两图采用相同方向与尺度，分别取该类最长室内行程。共用空间不代表同一时间发生交叉。"
    g = heading(doc, "医疗流线    /    单程", title, code, note)
    frames = [(40, 155, 821, 864), (896, 155, 1677, 864)]
    names = route_names(p)
    views = aligned_views([p, p], frames)
    for key, i, f in zip(keys, (40, 896), views, strict=True):
        label, color = JOURNEYS[key]
        rows = review["routes"][key]
        trip = max(rows, key=lambda t: t["length_m"])
        path = checked_path(trip)
        paint(g, p, f, numbered=False, route=path)
        overlay(g, f, path, color, size=2.6)
        g.text(i, 141, label + "    /    " + f"{trip['length_m']:.1f} m", 22, color, True)
        g.line((i, 880), (i + 776, 880), PALE)
        g.text(i, 923, "   →   ".join(names[q] for q in trip["stops"]), 20, INK, True, limit=771)
        g.text(i, 962, f"取 {len(rows)} 条记录中最长的一条，场外接近距离另计。", 15, GREY)
        north(g, f, i + 743, 1016)
        bar(g, f, i, 1026, 143)
        color_key(g, i + 160, 1026)
    g.line((860, 121), (860, 1030), PALE)
    g.finish()


def site(doc, p, review, code, *, note=""):
    g = heading(doc, "多入口分析    /    建筑与用地", "接近点、建筑外门与首接空间", code,
                note or "沿场外可用区域绘制折线。未计算交通组织、车辆转弯或道路安全。")
    entries = portals(p)
    f = keyplan(g, p, p["project"], (72, 149, 945, 941), entries)
    x = 1005
    for anchor in entries:
        path = checked_path(review["entries"][anchor.key], "approach", "approach_m")
        if dist(path[-1], anchor.pos) > .001:
            raise ValueError("Exterior path does not meet issued door")
        overlay(g, f, path, anchor.color)
        at = f(path[0])
        x0, y0, x1, y1 = 72, 149, 945, 941
        steps = [(x0 - 14, at[1]), (x1 + 14, at[1]), (at[0], y0 - 14), (at[0], y1 + 14)]
        mark = min(steps, key=lambda pt: dist(at, pt))
        g.line(at, mark, anchor.color, .7)
        g.dot(at, 4, BASE, anchor.color)
        g.dot(mark, 11, anchor.color, BASE)
        g.text(mark[0], mark[1] + 4, anchor.code, 11, BASE, True, .5)
    g.text(x, 155, "用地接近点", 18, SEA, True)
    g.text(x + 215, 155, "进入建筑后的首个空间", 18, SEA, True)
    g.text(1678, 155, "场外路程", 18, SEA, True, 1)
    clinics = {r["id"]: r["group"] for r in p["rooms"] if r["kind"] == "consultation"}
    step = min(112, 780 / len(entries))
    for i, a in enumerate(entries):
        record = review["entries"][a.key]
        y = 211 + i * step
        g.line((x, y - 30), (1678, y - 30), PALE)
        g.text(x, y, a.code + "    " + a.label, 18, a.color, True, limit=196)
        g.text(x + 215, y, a.target, 18, INK, True, limit=274)
        g.text(1678, y, f"{record['approach_m']:.1f} m", 18, INK, True, 1)
        served = Counter(clinics[t] for t in record.get("served", []))
        if served:
            text = "实际分配的诊室    " + "    ".join(f"{k} {v} 间" for k, v in served.items())
        elif "served" in record:
            text = "未分配普通诊室行程"
        else:
            text = "单独标记建筑外门。室内行程见分项图。"
        g.text(x, y + 29, text, 15, GREY, limit=662)
    g.line((x, 970), (1678, 970), PALE)
    g.text(x, 1017, "空心圆为用地接近点，实心圆为外门。深色为建筑，浅绿为可建区。", 16, GREY)
    bar(g, f, 43, 1027)
    north(g, f, 905, 1017)
    g.finish()
