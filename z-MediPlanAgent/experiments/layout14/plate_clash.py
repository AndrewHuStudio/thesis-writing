"""Magnify an actual failed intersection and compare against its revised geometry."""

import pymupdf as pdf
from shapely.geometry import LineString, box

from experiments.layout10.draw import BASE, GREY, INK, PALE, SEA, View
from experiments.layout12.draw import bar, north, paint

from .draw import Board, start
from .draw_dims import PIER, column_boxes, measurements, mm, view_bounds


def witness(p, focus, item):
    room = next(q for q in p["rooms"] if q["id"] == focus)
    if item == "door":
        targets = [d for d in p["doors"] if focus in d["spaces"]]
        (door,) = targets
        target = LineString(door["segment"])
        label = "门洞轴线"
    else:
        (furniture,) = [f for f in p["furniture"] if f["room_id"] == focus and f["kind"] == item]
        target = box(*furniture["box"])
        label = "柜体外缘"
    columns = p["grid"]["columns"]
    col = min(columns, key=lambda c: box(*c["box"]).distance(target))
    rect = box(*col["box"])
    hit = rect.intersection(target)
    issue = "column_clearance:" if item == "door" else "column_furniture:"
    found = [q for q in p["issues"] if q.startswith(issue) and focus in q]
    if hit.is_empty:
        message = f"{label}至最近柱边净距为 {mm(rect.distance(target))} mm。"
    elif item == "door":
        message = f"柱截面占用 {mm(hit.length)} mm 门洞轴线。"
    else:
        x, y, u, v = hit.bounds
        message = f"柜角与柱截面的重叠范围为 {mm(u - x)} × {mm(v - y)} mm。"
    return {
        "room": focus,
        "label": room["name"],
        "item": item,
        "column": col["id"],
        "column_box": col["box"],
        "item_bounds": target.bounds,
        "issues": found,
        "intersection": None if hit.is_empty else hit.bounds,
        "gap_m": rect.distance(target),
        "caption": message,
    }


def clash(doc, plans, *, code, title, focus, item, width, center, note, captions):
    """Both sides preserve a common world-coordinate crop; no invented wall or opening."""
    samples = [witness(p, focus, item) for p in plans]
    if len(samples) != 2 or not samples[0]["issues"] or not samples[0]["intersection"]:
        raise ValueError("The indicated failed intersection is absent")
    if samples[1]["intersection"] or plans[1]["issues"]:
        raise ValueError("The proposed correction is not clear")
    g = start(doc, title, "失败局部    /    同一位置、同比例、上北", code, note)
    h = width * 744 / 1056
    x, y = center
    bounds = (x - width / 2, y - h / 2, x + width / 2, y + h / 2)
    for left, sample, p, subtitle in zip((49, 1197), samples, plans, captions, strict=True):
        g.text(left, 194, subtitle, 27, SEA, True, limit=766)
        g.text(left + 1056, 194, sample["label"], 20, INK, True, 1)
        frame = pdf.Rect(left, 232, left + 1056, 976)
        f = View(bounds, tuple(frame))
        with pdf.open() as src:
            source = Board(src)
            paint(source, p, f, names=False, marks=False, clip=frame)
            column_boxes(source, f, measurements(p))
            source.finish()
            g.page.show_pdf_page(frame, src, 0, clip=frame)
        g.rect(*frame, None, "879EA5", 0.85)
        target = sample["intersection"]
        if target:
            if not box(*bounds).covers(box(*target)):
                raise ValueError("The failed junction is outside its crop")
            a, b, c, d = target
            if a == c or b == d:
                g.line(f((a, b)), f((c, d)), "FFD663", 6)
            else:
                f.rect(g, (a, b, c, d), "FFD663", "844E00", 1.9)
        x0, _y0, x1, y1 = sample["column_box"]
        a, b, c, d = sample["item_bounds"]
        if item == "door":
            label = "门洞轴线与柱重合" if target else "门洞西缘与柱分离"
            tx, ty = f(((x0 + x1) / 2 if target else (x1 + a) / 2, b))
        else:
            label = "柜角与柱重叠" if target else "柜角与柱分离"
            tx, ty = f(((x1 + a) / 2, (y1 + b) / 2 if target else y1))
        a, b = tx + 135, ty - 123
        g.path([(tx, ty), (a - 24, b), (a + 185, b)], BASE, 4.8)
        g.path([(tx, ty), (a - 24, b), (a + 185, b)], INK, 1.5)
        g.text(a - 11, b - 12, label, 21, INK, True)
        g.text(left, 1047, sample["caption"], 25, INK, True, limit=1028)
        g.rect(left, 1097, left + 17, 1114, PIER)
        g.text(left + 31, 1112, "柱截面    " + sample["column"], 18, GREY)
        if target:
            g.rect(left + 231, 1097, left + 248, 1114, "FFD663", "844E00", 1)
            g.text(left + 262, 1112, "实际重合处", 18, GREY)
        mini = View(view_bounds(p, False), (left + 610, 1100, left + 1056, 1380), 12)
        for r in p["rooms"]:
            mini.rect(g, r["box"], "B9C8CD", "B9C8CD", 0.35)
        mini.rect(g, bounds, None, PIER, 1.7)
        g.dot(mini(center), 3.5, PIER)
        g.text(left, 1230, "右侧小图标明放大位置。", 18, GREY)
        g.text(left, 1271, "柱号取自各自方案的柱表。", 18, GREY)
        bar(g, f, left, 1384, 235)
        north(g, f, left + 534, 1366)
    g.line((1152, 154), (1152, 1403), PALE)
    g.finish()
    return {"samples": samples, "bounds_m": bounds, "points_per_m": f.s}
