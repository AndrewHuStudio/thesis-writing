"""Render measured local coordinates only. All plotted route points are metres."""
from functools import lru_cache
from itertools import pairwise
import json
import math
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont
from shapely import LineString, box, union_all

HERE = Path(__file__).resolve().parent
INK = "#213644"
WALL = "#526778"
TEAL = "#007979"
WORK = "#BF5016"
GROUND = "#F3F5F6"
PAPER = "#FFFFFF"
RED = "#AB3B29"
SIZE = 2
WIDTH = 1216
HEIGHT = 1200


@lru_cache(maxsize=None)
def font(px, strong):
    family = "msyhbd.ttc" if strong else "msyh.ttc"
    return ImageFont.truetype("C:/Windows/Fonts/" + family, px * SIZE)


def scale(pt):
    return tuple(round(v * SIZE) for v in pt)


def label(draw, x, y, txt, px=23, color=INK, strong=False, anchor="lm"):
    draw.text(scale((x, y)), txt, fill=color, font=font(px, strong), anchor=anchor)


def line(draw, pts, color, width):
    draw.line([scale(p) for p in pts], fill=color, width=round(width * SIZE), joint="curve")


def dot(draw, pt, r, fill, outline=None, width=1):
    x, y = pt
    draw.ellipse(scale((x-r, y-r, x+r, y+r)), fill, outline, width=round(width*SIZE))


def path(draw, pts, who):
    curve = LineString(pts)
    if who == "patient":
        line(draw, pts, PAPER, 11)
        line(draw, pts, TEAL, 7)
    else:
        # Dashes reveal coincident routes. Both lines use the exact same transform.
        from shapely.ops import substring

        for i in range(0, math.ceil(curve.length), 20):
            piece = substring(curve, i, i + 12)
            line(draw, list(piece.coords), PAPER, 7)
            line(draw, list(piece.coords), WORK, 4.5)
    return curve


def annotate(draw, bounds, labels, blockers):
    left, top, right, bottom = bounds
    placed = []
    for pt, name, color in labels:
        width = draw.textlength(name, font=font(21, True)) / SIZE + 20
        options = []
        for radius in range(56, 241, 20):
            for i in range(16):
                angle = i * math.pi / 8
                x = pt[0] + (radius+width/3) * math.cos(angle)
                y = pt[1] + radius * math.sin(angle)
                tag = box(x - width/2, y - 19, x + width/2, y + 19)
                edge = LineString([pt, (x, y)])
                if not box(left, top, right, bottom).covers(tag):
                    continue
                if any(tag.intersects(prev) for prev in placed):
                    continue
                penalty = sum(180 for prev in placed if edge.intersects(prev))
                overlap = sum(240 if tag.intersects(region) else 0 for region in blockers)
                cost = penalty + overlap + radius + abs(math.cos(angle) * math.sin(angle)) * 12
                options.append((cost, tag, edge, x, y))
        if not options:
            raise ValueError("no callout space", name)
        _, tag, edge, x, y = min(options, key=lambda t: t[0])
        placed.append(tag.buffer(6))
        line(draw, list(edge.coords), color, 1.5)
        draw.rounded_rectangle(scale(tag.bounds), radius=5*SIZE, fill=PAPER, outline=color, width=SIZE)
        label(draw, x, y, name, 21, color, True, "mm")
        dot(draw, pt, 4, color, PAPER, 1)


def extent(plan):
    return union_all([box(*v) for v in plan["boxes"].values()]).bounds


def panel(draw, rec, i, ratio):
    plan = rec["assembled"]["plan"]
    x0 = WIDTH * i
    report = rec["summary"]
    assert plan["columns"] and report["openings"] == report["verified"]
    counts = report["post_routes"]
    verdict = "通过" if report["clinical_walk_pass"] else "未通过"
    color = TEAL if report["clinical_walk_pass"] else RED
    style = "独立工作门" if rec["label"] == "80-ent" else "受控接入"
    title = "新图谱  /  " + style if rec["revised"] else "旧图谱  /  经候诊"
    label(draw, x0 + 50, 150, title, 32, INK, True)
    label(draw, x0+WIDTH-50, 150,
          f'实际通行{verdict}   {counts["no_wait_post"]} / {report["clinics"]}',
          29, color, True, "rm")
    x, y, u, v = extent(plan)

    def xy(pt):
        return (x0 + WIDTH/2 + ratio*(pt[0] - (x+u)/2), 585 - ratio*(pt[1] - (y+v)/2))

    wait, office, target, *other = rec["rooms"]
    boxes = []
    for name, rect in plan["boxes"].items():
        fill = "#E9EEF1"
        if name in [target, *other]:
            fill = "#CDE3E0"
        if name == wait:
            fill = "#9FD2CA"
        if name == office or name in ("local1_staff", "staffN", "staff_node", "BK_STAFF"):
            fill = "#F5D5BC"
        if name in ("supply_node", "logS", "BK_LOG", "dirty_node", "wasteS", "BK_WASTE"):
            fill = "#E4E1EB"
        l, b = xy(rect[:2])
        r, t = xy(rect[2:])
        boxes.append(box(l, t, r, b))
        draw.rectangle(scale((l, t, r, b)), fill=fill, outline=WALL, width=round(1.7*SIZE))
    for gap in rec["assembled"]["gaps"]:
        draw.polygon([scale(xy(p)) for p in gap["outline"]], fill="#F6DDDB", outline="#D39A92")
    for door in plan["doors"]:
        ends = []
        for factor in (-.5, .5):
            pt = list(door["point"])
            pt[1-door["axis"]] += door["width"] * factor
            ends.append(xy(pt))
        line(draw, ends, PAPER, 5.7)
        if door["roles"] == ["staff"]:
            line(draw, ends, WORK, 1.7)
    for p in plan["columns"]:
        a, b = xy(p)
        s = max(2.4, .18 * ratio)
        draw.rectangle(scale((a-s, b-s, a+s, b+s)), fill=INK)
    legs = rec["walks"]["clinics"][target]
    arrivals = rec["walks"]["arrivals"]
    obstacles = [union_all(boxes)]
    for role, leg in (("patient", legs["patient"]), ("staff", legs["no_wait"] or legs["staff"])):
        points = arrivals[role]["polyline"][:-1] + leg["polyline"]
        obstacles.append(path(draw, [xy(p) for p in points], role))
        for pt in arrivals[role]["centres"] + leg["centres"]:
            dot(draw, xy(pt), 3, TEAL if role == "patient" else WORK, PAPER, .8)
    notes = [
        (xy(arrivals["patient"]["polyline"][-1]), "候诊", TEAL),
        (xy(arrivals["staff"]["polyline"][-1]), "工作", WORK),
        (xy(legs["patient"]["polyline"][-1]), "诊室 " + target, INK),
        (xy(arrivals["patient"]["polyline"][0]), "主入口", TEAL),
        (xy(arrivals["staff"]["polyline"][0]), "医护入口", WORK),
    ]
    annotate(draw, (x0+40, 205, x0+WIDTH-40, 975), notes, obstacles)
    line(draw, [(x0+52, 1028), (x0+52+ratio*10, 1028)], INK, 2)
    for j in (0, 5, 10):
        z = x0+52+ratio*j
        line(draw, [(z, 1021), (z, 1034)], INK, 2)
    label(draw, x0+66+ratio*10, 1028, "10 m", 20)
    label(draw, x0 + WIDTH - 50, 1027, f'开口 {report["verified"]}   ·   柱 {report["columns"]}'
          f'   ·   未分配 {report["unassigned_m2"]:.2f} ㎡', 24, WALL, False, "rm")


def render(rows, output):
    width = WIDTH * len(rows)
    image = Image.new("RGB", (width * SIZE, HEIGHT * SIZE), PAPER)
    draw = ImageDraw.Draw(image)
    draw.rectangle(scale((0, 0, width, 94)), fill=INK)
    service = "耳鼻喉科" if rows[0]["label"] == "80-ent" else "内科"
    label(draw, 50, 44, f'{rows[0]["task"]} 房任务   ·   {service}局部', 37, PAPER, True)
    label(draw, width - 50, 45, "实门复核   /   医护经工作房避开候诊", 26, PAPER, False, "rm")
    limits = [extent(row["assembled"]["plan"]) for row in rows]
    ratio = min(min((WIDTH-200)/(u-x), 660/(v-y)) for x,y,u,v in limits)
    for i,row in enumerate(rows):
        if i:
            line(draw, [(WIDTH*i, 125), (WIDTH*i, 1050)], "#D6DEE2", 2)
        panel(draw, row, i, ratio)
    draw.rectangle(scale((0, 1080, width, HEIGHT)), fill=GROUND)
    line(draw, [(50, 1136), (101, 1136)], TEAL, 7)
    label(draw, 116, 1135, "患者", 25)
    line(draw, [(235, 1136), (254, 1136)], WORK, 5)
    line(draw, [(263, 1136), (282, 1136)], WORK, 5)
    label(draw, 300, 1135, "医护", 25)
    draw.rectangle(scale((419, 1128, 434, 1143)), fill=INK)
    label(draw, 454, 1135, "柱", 25)
    draw.rectangle(scale((542, 1124, 567, 1149)), fill="#F6DDDB", outline="#D39A92")
    label(draw, 581, 1135, "未分配", 25)
    label(draw, width-50, 1135, "局部路径示例   ·   整层未通过", 25, RED, True, "rm")
    image.resize((width, HEIGHT), Image.Resampling.LANCZOS).save(output)


if __name__ == "__main__":
    data = json.loads((HERE / sys.argv[1]).read_bytes())
    pair = [data["old"], data["new"]] if "old" in data else [data]
    render(pair, HERE / sys.argv[2])
