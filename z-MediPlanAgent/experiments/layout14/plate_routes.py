"""Trace recorded paths through real doors, retaining repeated segments in distance totals."""

from hashlib import sha256
from math import dist

import pymupdf as pdf
from shapely.geometry import LineString, box

from experiments.layout10.draw import BASE, GREY, INK, PALE, SEA, View
from experiments.layout12.draw import bar, legend, north
from experiments.layout12.plate_flow import JOURNEYS, checked_path, overlay, route_names

from .draw import Board, interior, start
from .draw_dims import PIER, measurements, view_bounds
from .plate_views import paired_views


def find_route(p, review, role, target=None):
    rows = review["routes"][role]
    candidates = [row for row in rows if not target or row["target"] == target]
    if not candidates:
        raise ValueError(f"No {role} itinerary to {target}")
    row = max(candidates, key=lambda item: item["length_m"])
    path = checked_path(row)
    line = LineString(path)
    names = route_names(p)
    clearance = {c["id"]: line.distance(box(*c["box"])) for c in p.get("grid", {}).get("columns", [])}
    return {
        "role": role,
        "checked_records": len(rows),
        "target": row["target"],
        "length_m": row["length_m"],
        "stops": row["stops"],
        "points": path,
        "stop_names": [names[k] for k in row["stops"]],
        "longest": not target,
        "column_distance_m": min(clearance.values(), default=None),
    }


def trace(g, p, f, route, numbered, *, clip=None, accent=None):
    role = route["role"]
    color = accent or JOURNEYS[role][1]
    points = route["points"]
    interior(
        g,
        p,
        f,
        measurements(p),
        numbered=numbered,
        simple=True,
        route=points,
        clip=clip,
    )
    overlay(g, f, points, color, size=3.8)
    if dist(points[0], points[-1]) > 0.001:
        x, y = f(points[0])
        g.dot((x, y), 6.1, BASE, color)
        g.dot((x, y), 2.8, color)
        tip = f(points[-1])
        origin = next((f(q) for q in reversed(points[:-1]) if dist(f(q), tip) > 0.1), None)
        if origin:
            x, y = tip
            scale = 13.5 / dist(origin, tip)
            a, b = (origin[0] - x) * scale, (origin[1] - y) * scale
            g.path(
                [tip, (x + a - b / 2, y + b + a / 2), (x + a + b / 2, y + b - a / 2)],
                BASE,
                0.8,
                color,
                True,
            )


def single(g, p, route):
    f = View(view_bounds(p, False), (50, 158, 1839, 1325), 45)
    trace(g, p, f, route, True)
    caption, col = JOURNEYS[route["role"]]
    g.line((1872, 151), (1872, 1395), PALE, 1.4)
    x = 1918
    g.text(x, 199, caption, 25, col, True)
    g.text(x, 260, f"{route['length_m']:.1f} m", 39, INK, True)
    count = route["checked_records"]
    g.text(
        x,
        307,
        f"取 {count} 条记录中最长的一条。" if route["longest"] else "按指定目标提取行程。",
        17,
        GREY,
    )
    names = route["stop_names"]
    spacing = min(59, 531 / len(names))
    for i, name in enumerate(names, 1):
        y = 334 + spacing * i
        if i < len(names):
            g.line((x + 14, y), (x + 14, y + spacing), "9EAFB1")
        g.dot((x + 14, y), 14, col, BASE)
        g.text(x + 14, y + 5, i, 15, BASE, True, 0.5)
        g.text(x + 43, y + 6, name, 19, INK, True, 0, 276)
    g.line((x, 925), (2251, 925), PALE)
    g.text(x, 976, "室内路径的量测范围", 20, SEA, True)
    g.text(x, 1020, "重合段按通过次数累计里程。", 17, GREY)
    g.text(x, 1057, "外门至用地接近点的路程另计。", 17, GREY)
    d = route["column_distance_m"]
    if d is not None:
        g.text(x, 1095, f"路线中心线至柱边最近 {d:.2f} m。", 17, GREY)
        g.rect(x, 1124, x + 16, 1140, PIER)
        g.text(x + 26, 1139, "柱截面", 16, GREY)
    legend(g, p, x, 1204, 1390)
    bar(g, f, 53, 1406, 206)
    north(g, f, 1795, 1391)


def double(g, p, routes):
    views = paired_views([p, p], [(50, 233, 1116, 1162), (1188, 233, 2254, 1162)])
    for x, f, route in zip((50, 1188), views, routes, strict=True):
        trace(g, p, f, route, False)
        caption, color = JOURNEYS[route["role"]]
        g.text(x, 196, caption + f"     /     {route['length_m']:.1f} m", 28, color, True)
        g.line((x, 1198), (x + 1062, 1198), PALE)
        g.text(x, 1250, "   →   ".join(route["stop_names"]), 24, INK, True, 0, 1052)
        g.text(
            x,
            1303,
            f"取 {route['checked_records']} 条记录中的最长行程。室外接近距离另计。",
            19,
            GREY,
        )
        bar(g, f, x, 1392, 194)
        north(g, f, x + 1014, 1380)
    g.line((1152, 158), (1152, 1401), PALE, 1.2)


def flow(doc, p, report, report_path, *, roles, code, title, note, target=None):
    if len(roles) not in (1, 2) or (target and len(roles) != 1):
        raise ValueError("One specified itinerary or up to two longest paths per sheet")
    routes = [find_route(p, report, role, target) for role in roles]
    g = start(doc, title, "实际流线    /    上北", code, note)
    if len(roles) == 1:
        single(g, p, routes[0])
    else:
        double(g, p, routes)
    g.finish()
    return {
        "routes": routes,
        "report_sha256": sha256(report_path.read_bytes()).hexdigest(),
    }


def detour(doc, p, report, extra, *, code, title, note, focus):
    """Compare a post-review reroute with the original, using a common detail scale."""
    trials = extra["staff"]
    base = {r["target"]: r for r in report["routes"]["staff"]}
    halls = {r["id"] for r in p["rooms"] if r["kind"] == "hall"}
    original = {k for k, r in base.items() if halls.intersection(r["rooms"])}
    alternatives = trials["routes"]
    if original != {r["target"] for r in alternatives} or len(alternatives) != len(original):
        raise ValueError("Not all affected routes were replaced")
    for alt in alternatives:
        prev = base[alt["target"]]
        checked_path(prev)
        checked_path(alt)
        if halls.intersection(alt["rooms"]) or alt["stops"] != prev["stops"]:
            raise ValueError("Detour changes stops or still passes through a hall")
        if any(dist(alt["points"][i], prev["points"][i]) > 0.0001 for i in (0, -1)):
            raise ValueError("Detour endpoints differ")
        if alt["length_m"] - prev["length_m"] > trials["limit_m"] + 0.0001:
            raise ValueError("Detour beyond distance limit")
    trial = max(alternatives, key=lambda r: r["length_m"] - base[r["target"]]["length_m"])
    if trial["target"] != focus:
        raise ValueError("The specified detail is no longer the largest detour")
    original_route = find_route(p, report, "staff", focus)
    alternate = find_route(p, {"routes": {"staff": alternatives}}, "staff", focus)
    routes = [original_route, alternate]
    increase = alternate["length_m"] - original_route["length_m"]
    room_keys = [base[focus]["rooms"], trial["rooms"]]
    shared = 0
    for a, b in zip(*room_keys):
        if a != b:
            break
        shared += 1
    branch = {k for chain in room_keys for k in chain[shared:]}
    boxes = [r["box"] for r in p["rooms"] if r["id"] in branch]
    x, y, u, v = zip(*boxes)
    edge = min(view_bounds(p, False)[2] + 1, max(u) + 3)
    width = max(edge - min(x) + 3, (max(v) - min(y) + 4) * 1058 / 874)
    bounds = (edge - width, min(y) - 2, edge, max(v) + 2)
    names = route_names(p)
    g = start(doc, title, "医护到岗    /    同比例局部、上北", code, note)
    for i, (route, left, color, label) in enumerate(
        zip(
            routes,
            (54, 1190),
            ("AB4C2A", "22589C"),
            ("原审查路径", "禁穿候诊的替代路径"),
            strict=True,
        )
    ):
        g.text(left, 193, f"{label}     /     {route['length_m']:.1f} m", 27, color, True)
        frame = pdf.Rect(left, 222, left + 1058, 1096)
        f = View(bounds, tuple(frame))
        with pdf.open() as cropped:
            source = Board(cropped)
            trace(source, p, f, route, False, clip=frame, accent=color)
            source.finish()
            g.page.show_pdf_page(frame, cropped, 0, clip=frame)
        g.rect(*frame, None, "ADBDBF", 0.8)
        overview = View(view_bounds(p, False), (left, 1132, left + 324, 1392), 4)
        for r in p["rooms"]:
            overview.rect(g, r["box"], "CBD7D8")
        overview.rect(g, bounds, None, color, 1.2)
        overlay(g, overview, route["points"], color, size=2)
        a = left + 347
        tail = "  →  ".join(names[k] for k in room_keys[i][shared:])
        g.text(a, 1185, tail, 21, INK, True, limit=698)
        msg = (
            f"原有 {len(base)} 条医护行程，其中 {len(original)} 条经过候诊区。"
            if i == 0
            else f"同起终点、同权限，允许增加 {trials['limit_m']:g} m。本条增加 {increase:.2f} m。"
        )
        g.text(a, 1237, msg, 19, GREY, limit=697)
        path = LineString(route["points"])
        distance = min(path.distance(box(*t["box"])) for t in p["furniture"])
        route["furniture_distance_m"] = distance
        g.text(a, 1284, f"全程中心线至最近家具 {distance * 1000:.1f} mm。", 18, GREY)
        g.text(a, 1324, "左下图示完整路径，里程按室内全程计。", 17, GREY)
        bar(g, f, a, 1378, 220)
        north(g, f, left + 997, 1365)
    g.line((1152, 154), (1152, 1398), PALE)
    g.finish()
    return {
        "routes": routes,
        "bounds_m": bounds,
        "extra_m": increase,
        "affected": len(original),
    }


def pillar(doc, p, report, extra, *, code, title, note, focus, column):
    """Hold all clinical stops fixed and show the extra setback at the same physical post."""
    from shapely.ops import nearest_points

    if extra["digest"] != p["digest"] or not extra["ok"]:
        raise ValueError("Unverified setback result")
    choices = [find_route(p, result, "full", focus) for result in [report, extra]]
    column_box = next(q["box"] for q in p["grid"]["columns"] if q["id"] == column)
    post = box(*column_box)
    x, y = post.centroid.coords[0]
    bounds = (x - 3.6, y - 2.96, x + 3.6, y + 2.96)
    g = start(doc, title, "柱边净距    /    同比例局部、上北", code, note)
    if choices[0]["stops"] != choices[1]["stops"]:
        raise ValueError("Stops changed")
    for index, (route, left, color, label) in enumerate(
        zip(choices, [54, 1190], ["AB4C2A", "22589C"], ["原审查路径", "预留柱边净距后"], strict=True)
    ):
        frame = pdf.Rect(left, 222, left + 1058, 1096)
        f = View(bounds, tuple(frame))
        line = LineString(route["points"])
        near, edge = nearest_points(line, post)
        gap = line.distance(post)
        route["local_post_distance_m"] = gap
        if (gap < 0.45) != (index == 0):
            raise ValueError("Wrong clearance witness")
        g.text(left, 193, f"{label}     /     全程 {route['length_m']:.1f} m", 27, color, True)
        with pdf.open() as cropped:
            source = Board(cropped)
            trace(source, p, f, route, False, clip=frame, accent=color)
            source.finish()
            g.page.show_pdf_page(frame, cropped, 0, clip=frame)
        g.rect(*frame, None, "ADBDBF", 0.8)
        f.rect(g, post.buffer(0.45, join_style="mitre").bounds, None, "CE8716", 2.5)
        f.rect(g, column_box, PIER)
        a, b = f(near.coords[0]), f(edge.coords[0])
        g.line(a, b, INK, 3.5)
        for pt in (a, b):
            g.dot(pt, 4, INK)
        overview = View(view_bounds(p, False), (left, 1132, left + 324, 1392), 4)
        for r in p["rooms"]:
            overview.rect(g, r["box"], "CBD7D8")
        overview.rect(g, bounds, None, color, 1.2)
        overlay(g, overview, route["points"], color, size=2)
        x0 = left + 348
        g.text(x0, 1188, f"中心线距柱 {column} 边缘 {gap * 1000:.0f} mm", 24, INK, True)
        g.text(x0, 1237, "橙框为柱面向四侧各留出 450 mm 的范围。", 19, GREY)
        g.text(x0, 1285, "原线经过橙框内部。" if not index else "保留全部停靠点，重算室内路径。", 19, GREY)
        bar(g, f, x0, 1378, 220)
        north(g, f, left + 997, 1365)
    g.line((1152, 154), (1152, 1398), PALE)
    g.finish()
    return {"routes": choices, "column": column, "bounds_m": bounds}
