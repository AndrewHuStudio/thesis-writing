"""Plan comparisons, true-scale extracts, outpatient routes and window evidence."""

import pymupdf as pdf

from experiments.layout10.draw import BASE, GREY, INK, SEA, Canvas, View
from experiments.layout12.draw import _site_shape
from experiments.layout14.draw_dims import measurements
from experiments.layout15.draw import fit_labels
from experiments.layout16.draw import base
from experiments.layout17.draw import arrow
from tools.layout15.measure import extents
from tools.layout18.geometry import exposure

from .drawing import (
    BLUE,
    CORAL,
    LINE,
    MOSS,
    WINE,
    Board,
    approach,
    bound,
    issued,
    legend,
    reframe,
    run_length,
    scalebar,
    site_plan,
)


def comparison(doc, items, title, section, note, *, cols=2, site=False, shared=True):
    count = (len(items) + cols - 1) // cols
    w = 2240 / cols
    h = {1: 1020, 2: 806, 3: 710}[count]
    g = Board(doc, section, title, note, "同一比例" if shared else "各图按比例尺读取", 330 + h * count)
    frames = []
    for i, (ref, label) in enumerate(items):
        x = 54 + (i % cols) * w
        y = 162 + i // cols * h
        rect = (x, y + 50, x + w - 44, y + h - 129)
        r = issued(ref)
        frames.append((x, y, r, bound(r, site), rect, label))
    scale = min(View(b, rect, 22).s for _, _, _, b, rect, _ in frames) if shared else None
    for idx, (x, y, r, b, rect, label) in enumerate(frames):
        f = reframe(b, rect, scale, 22)
        g.text(x, y + 31, f"{idx + 1:02}", 26, SEA, True)
        g.text(x + 55, y + 31, label, 28, INK, True, limit=w - 178)
        arrow(g, r, x + w - 78, y + 42)
        if site:
            site_plan(g, r, f)
        else:
            base(g, r["plan"], f, marks=False)
            pos = f(approach(r)[-1])
            g.dot(pos, 8.6, CORAL, BASE)
        q = r["facts"]
        dist = run_length(approach(r))
        captions = (
            f'室内往返   {q["walks_m"]:.1f} m       主入口接近   {dist:.1f} m',
            f'最长直通   {q["straight_m"]:.1f} m       交通占比   {q["circulation"]:.1%}',
        )
        for i, text in enumerate(captions):
            g.text(x, y + h - 81 + 34 * i, text, 21, SEA if i == 0 else GREY, i == 0, limit=w - 268)
        scalebar(g, f, x + w - 228, y + h - 56)
        g.line((x, y + h - 19), (x + w - 44, y + h - 19), LINE, 1.35)
    if site:
        keys = [(CORAL, "红线与门诊接近"), ("729A81", "可建区边界")]
        if any(
            entry["role"] == "emergency" and key not in r["organization"]["proposed"]
            for _, _, r, *_ in frames
            for key, entry in r["clearance"]["entries"].items()
        ):
            keys.append((BLUE, "给定急诊接近"))
        legend(g, g.height - 106, keys)
        g.dot((981, g.height - 114), 8, BASE, CORAL)
        g.text(1003, g.height - 106, "场地入口", 20, GREY)
        g.dot((1159, g.height - 114), 5, CORAL)
        g.text(1181, g.height - 106, "建筑外门", 20, GREY)
    else:
        g.dot((63, g.height - 114), 8.6, CORAL, BASE)
        g.text(89, g.height - 106, "门诊主外门", 20, GREY)
    g.text(2249, g.height - 106, "接近距离按主入口单程计，室内往返按首层诊室平均。", 19, GREY, anchor=1)
    g.finish()


def extract(g, r, rect, rows, scale=None):
    """Vector clipping keeps adjoining walls intact. Suppress captions cut by the viewport."""
    p = r["plan"]
    x, y, u, v = extents(rows)
    box = (x - 0.52, y - 0.52, u + 0.52, v + 0.52)
    f = reframe(box, rect, scale)
    clip = pdf.Rect(*f((box[0], box[3])), *f((box[2], box[1])))
    visible = {t["id"] for t in rows}
    fixtures = [t for t in p["furniture"] if t["room_id"] in visible or t["kind"] != "information"]
    # One isolated graphics state with a PDF clip path. No bitmap subimages.
    inner = Canvas.__new__(Canvas)
    inner.page = g.page
    inner.shape = inner.page.new_shape()
    base(inner, p | {"furniture": fixtures}, f, marks=False)
    labels = fit_labels(inner, f, p | {"rooms": rows}, measurements(p), detail=True)
    inner.finish()
    stream = g.page.get_contents()[-1]
    doc = g.page.parent
    start = f"q {clip.x0:.4f} {g.height - clip.y1:.4f} {clip.width:.4f} {clip.height:.4f} re W n\n"
    doc.update_stream(stream, start.encode() + doc.xref_stream(stream) + b"\nQ\n")
    g.rect(*clip, None, "C0CFCE", 1.1)
    return f, labels


def pair(doc, items, title, section, note, height=None):
    data = []
    for ref, predicate, label, line in items:
        r = issued(ref)
        rows = [t for t in r["plan"]["rooms"] if predicate(t)]
        x, y, u, v = extents(rows)
        data.append((r, rows, label, line, (x - 0.52, y - 0.52, u + 0.52, v + 0.52)))
    ratio = max(b[3] - b[1] for *_, b in data) / max(b[2] - b[0] for *_, b in data)
    height = height or max(1050, min(2290, 495 + round(1030 * ratio)))
    g = Board(doc, section, title, note, "局部放大    /    同一比例", height)
    scale = min(View(b, (0, 0, 1042, height - 470)).s for *_, b in data)
    result = []
    for i, (r, rows, label, line, _) in enumerate(data):
        x = 54 + i * 1120
        g.text(x, 210, "AB"[i], 32, SEA, True)
        g.text(x + 53, 210, label, 32, INK, True, limit=874)
        arrow(g, r, x + 1036, 215)
        f, labels = extract(g, r, (x + 17, 264, x + 1059, height - 206), rows, scale)
        g.text(x, height - 133, line, 23, SEA, True, limit=837)
        scalebar(g, f, x + 874, height - 131)
        result.append({"scale": f.s, "labels": labels})
    g.line((1152, 171), (1152, height - 112), LINE, 1.3)
    g.finish()
    return result


PATHS = {
    "patient": (CORAL, "患者", 3.1),
    "staff": (BLUE, "医护", 2.0),
    "logistics": (MOSS, "净物流", 3.4),
    "waste": (WINE, "污物", 4.4),
    "emergency": ("783B96", "急诊", 3.9),
    "inpatient": ("A47727", "住院联系", 3.1),
}


def routes(g, r, f, roles, *, outside=False):
    if outside:
        site = r["plan"]["project"]["layout_site"]
        _site_shape(g, f, site["boundary"]["polygon"], "BA765F", "FAF7F5", 1.4)
        for item in site["buildable_areas"]:
            _site_shape(g, f, item["polygon"], "85A491", "ECF2EA", 1.2)
    base(g, r["plan"], f, quiet=True, marks=False)
    for role in roles:
        color, _, w = PATHS[role]
        for route in r["review"]["journeys"]["routes"].get(role, []):
            if len(route["points"]) <= 1:
                continue
            g.path([f(t) for t in route["points"]], color, w)
        if outside:
            for entry in r["clearance"]["entries"].values():
                if entry["role"] != role:
                    continue
                path = [f(t) for t in entry["approach"]]
                g.path(path, color, w)
                g.dot(path[0], 7.4, BASE, color)
                g.dot(path[-1], 5.5, color)


def journeys(doc, items, title, section, note, outside=False):
    g = Board(doc, section, title, note, "室内与室外" if outside else "室内行程", 1988)
    groups = [("patient", "emergency", "inpatient"), ("staff", "logistics", "waste")]
    for i, (ref, label) in enumerate(items):
        r = issued(ref)
        x = 54 + i * 1120
        q = r["facts"]
        g.text(x, 207, label, 31, INK, True, limit=490)
        g.text(x + 1076, 206, f'患者室内往返   {q["walks_m"]:.1f} m', 23, SEA, True, 1)
        for j, roles in enumerate(groups):
            y = 244 + j * 797
            rect = (x + 6, y, x + 1070, y + 711)
            f = View(bound(r, outside), rect, 20)
            routes(g, r, f, roles, outside=outside)
            if j == 0:
                g.line((x, y + 751), (x + 1076, y + 751), LINE, 1.5)
                scalebar(g, f, x, y + 735)
                arrow(g, r, x + 1046, y + 714)
        contacts = q["clean_dirty"]
        desc = f'医护穿候诊   {q["staff_wait"]} 条     /     室内洁污接触   {contacts.get("pairs",0)} 对     /     共段   {contacts.get("shared_m",0):.1f} m'
        g.text(x, 1802, desc, 23, INK, True)
    active = {k for ref, _ in items for k, v in issued(ref)["review"]["journeys"]["routes"].items() if v}
    legend(g, 1866, [PATHS[k][:2] for group in groups for k in group if k in active], gap=350)
    g.finish()


def glazing(doc, items, title, section, note):
    g = Board(doc, section, title, note, "几何代理    /    未作光环境模拟", 1440)
    glazed, unglazed, glass = "6FC6AC", "F3C0A9", "106859"
    observations = []
    for i, (ref, label) in enumerate(items):
        r = issued(ref)
        p = r["plan"]
        x = 54 + i * 1120
        g.text(x, 209, label, 32, INK, True, limit=789)
        window_rooms = {w["room"] for w in p["windows"]}
        clinical = [t for t in p["rooms"] if t["kind"] == "consultation"]
        direct = [t["id"] for t in clinical if t["id"] in window_rooms]
        rays = exposure(p)
        x0, y0, x1, y1 = bound(r)
        f = View((x0 - 6, y0 - 6, x1 + 6, y1 + 6), (x, 232, x + 1076, 1056), 9)
        base(g, p, f, quiet=True, marks=False)
        for t in clinical:
            f.rect(g, t["clear"], glazed if t["id"] in window_rooms else unglazed)
        for col in p["grid"]["columns"]:
            f.rect(g, col["box"], "546A70")
        for w in p["windows"]:
            g.line(*[f(a) for a in w["segment"]], glass, 4.7)
        for ray in rays["rays"]:
            if ray["room"] in direct:
                a, b = [f(t) for t in ray["axis"]]
                color = glass if ray["clear"] else CORAL
                g.line(a, b, color, 2)
                g.dot(b, 4.6, color)
        straight = r["review"]["metrics"]["straight"]
        line = [f(pt) for pt in straight["line"]]
        g.path(line, WINE, 3.5)
        for a in line[0], line[-1]:
            g.dot(a, 5.5, WINE)
        free = rays["by_use"]["consultation"]["open"]
        line = f'诊室直接开窗   {len(direct)} / {len(clinical)}      窗外 6 m 无遮挡   {free} 间      最长直通段   {straight["m"]:.1f} m'
        g.text(x, 1128, line, 23, SEA, True, limit=823)
        scalebar(g, f, x + 867, 1129)
        arrow(g, r, x + 1041, 218)
        observations.append(
            {
                "direct": direct,
                "consultations": len(clinical),
                "exterior_windows": len(p["windows"]),
                "open": free,
            }
        )
    rows = [(glazed, "诊室有外窗"), (unglazed, "诊室无外窗"), (glass, "外墙开窗段"), (WINE, "最长直通段")]
    legend(g, 1231, rows, gap=413)
    g.text(
        54,
        1316,
        "垂直窗面的短线表示从窗中点向外试探 6 m，红色表示受本层体量遮挡。未计相邻建筑、朝向、玻璃与遮阳构件。",
        21,
        GREY,
    )
    g.finish()
    return observations
