"""Draw where the three predictor arms actually obtained doors, never invented travel paths."""

import shapely as sh

from experiments.layout10.draw import BASE, GREY, INK, SEA, View
from experiments.layout17.draw import arrow
from tools.layout15.measure import extents

from .drawing import CORAL, LINE, Board, issued, scalebar
from .plates import extract


def open_doors(p, assessment):
    doors = {d["id"]: d for d in p["doors"]}
    boxes = {r["id"]: sh.box(*r["box"]) for r in p["rooms"]}
    actual = []
    touched = []
    for q in assessment["outcomes"]:
        if q["status"] == "adjacent_only":
            a, b = boxes[q["a"]], boxes[q["b"]]
            edge = a.boundary.intersection(b.boundary)
            if edge.length < 0.00001:
                raise ValueError(("No shared wall", q))
            touched.append(list(edge.coords))
        if q["status"] != "direct":
            continue
        for key in q["door_ids"]:
            d = doors[key]
            if set(d["spaces"]) != {q["a"], q["b"]} or d["kind"] == "window" or d["clear_width"] <= 0:
                raise ValueError(("No clear passage", q, d))
            actual.append(d["segment"])
    return actual, touched


def prediction(doc, refs, dept, title, note):
    rows = []
    for ref in refs:
        r = issued(ref)
        check = r["model_check"]
        rooms = [t for t in r["plan"]["rooms"] if t["part"] == dept]
        x, y, u, v = extents(rooms)
        rows.append((r, check, rooms, (x - 0.52, y - 0.52, u + 0.52, v + 0.52)))
    if any(r["request"] != rows[0][0]["request"] for r, *_ in rows):
        raise ValueError("Model comparison requires the same site and programme")
    ratio = max((v - y) / (u - x) for _, _, _, (x, y, u, v) in rows)
    height = max(1080, min(1990, 615 + round(674 * ratio)))
    g = Board(doc, "关系预测    /    局部实门核对", title, note, dept + "    /    同一比例", height)
    scale = min(View(b, (0, 0, 674, height - 615)).s for *_, b in rows)
    labels = []
    for j, (r, check, rooms, _) in enumerate(rows):
        x = 54 + 747 * j
        model = check["version"].split("@")[0]
        g.text(x, 215, model, 34, INK, True)
        arrow(g, r, x + 678, 204)
        q = check["local"][dept]
        f, captions = extract(g, r, (x + 11, 275, x + 685, height - 340), rooms, scale=scale)
        actual, touched = open_doors(r["plan"], q)
        for edge in touched:
            g.path([f(t) for t in edge], CORAL, 4)
        for edge in actual:
            a, b = [f(t) for t in edge]
            g.line(a, b, "007367", 6.2)
            g.dot(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), 6.5, BASE, "007367")
        result = f'筛后候选   {q["total"]} 对       直接开口   {q["direct"]} 对'
        g.text(x, height - 265, result, 24, SEA, True)
        g.text(
            x, height - 218, f'仅相邻   {q["adjacent_only"]} 对       未相邻   {q["remote"]} 对', 21, GREY
        )
        if j < 2:
            g.line((x + 724, 179), (x + 724, height - 190), LINE, 1.5)
        labels.append(dict(scale=f.s, labels=captions, direct=q["direct"], doors=actual, adjacent=touched))
    g.line((54, height - 169), (2250, height - 169), LINE, 1.2)
    g.line((55, height - 132), (104, height - 132), "007367", 6.2)
    g.dot((80, height - 132), 6.5, BASE, "007367")
    g.text(125, height - 124, "候选对应的实际通行开口", 21, INK, True)
    g.line((505, height - 132), (557, height - 132), CORAL, 4)
    g.text(581, height - 124, "共墙但无直接开口", 21, INK, True)
    g.text(1000, height - 124, "按空间对计数，不按并列分值加权。开口可能限医护使用。", 20, GREY)
    scalebar(g, f, 2054, height - 116)
    g.finish()
    return labels
