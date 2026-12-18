"""Plot annotated polygons and abstract public access graphs as separate panels."""

import json
from itertools import pairwise
from pathlib import Path

import networkx as nx
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core.workspace import ROOT

from .survey import OUT, inputs
from .survey_access import AUX, PUBLIC, WORK

INK = "#172d41"
SLATE = "#475f74"
LIGHT = "#d9e3e6"
WAIT = "#f3b459"
TRAVEL = "#afcddd"
CLINIC = "#318e87"
PLANT = "#aed587"
SUPPORT = "#b1a1c6"
EDGE = "#ae501a"
FONTS = Path("C:/Windows/Fonts")
EXAMPLES = {
    "75": "纳瓦尔克莱斯基层医疗中心",
    "73": "哈灵顿医院门诊医疗楼",
    "91": "普罗诺瓦牙科诊所",
    "95": "衢州中心医院门诊部",
    "15": "盐城市妇幼保健院",
}


def scale(points, area):
    x, y, u, v = area
    points = np.array(points, dtype=float)
    extent = np.ptp(points, axis=0)
    factor = min((u - x) / max(extent[0], 1), (v - y) / max(extent[1], 1))
    origin = np.min(points, axis=0) + extent * 0.5
    center = np.array([(x + u) / 2, (y + v) / 2])
    return lambda p: tuple(np.rint((np.array(p) - origin) * factor + center).astype(int))


def label(draw, point, word, size, bold=False, color=INK, anchor="lm", halo=0):
    face = FONTS / ("msyhbd.ttc" if bold else "msyh.ttc")
    draw.text(
        point,
        word,
        font=ImageFont.truetype(str(face), size),
        fill=color,
        anchor=anchor,
        stroke_width=halo,
        stroke_fill="#ffffff",
    )


def layout(graph):
    """Keep disconnected pieces visible without collapsing the main network."""
    groups = sorted(nx.connected_components(graph), key=lambda s: (-len(s), min(s)))
    bottom = 1010 if len(groups) == 1 else 875
    coords = nx.spring_layout(graph.subgraph(groups[0]), seed=11, iterations=400)
    points = np.stack(list(coords.values()))
    unit = (points - points.min(axis=0)) / np.maximum(np.ptp(points, axis=0), 1e-9)
    if len(points) > 20:
        # Spread dense junctions while preserving order along each axis.
        rank = points.argsort(axis=0).argsort(axis=0) / (len(points) - 1)
        unit = 0.45 * unit + 0.55 * rank
    xy = [1390, 305] + unit * [780, bottom - 305]
    positions = dict(zip(coords, map(tuple, np.rint(xy).astype(int)), strict=True))
    if len(groups) > 1:
        # The selected plates have only individual isolates and a separate pair.
        outside = [k for group in groups[1:] for k in sorted(group)]
        for i, k in enumerate(outside, 1):
            positions[k] = (int(1380 + i * 790 / (len(outside) + 1)), 1035)
    return positions


def figure(row, sample):
    index = row["stats"]["id"]
    spaces = json.loads((ROOT.parent / sample["files"]["annotation"]["path"]).read_bytes())["spaces"]
    chart = Image.new("RGB", (2300, 1370), "#ffffff")
    draw = ImageDraw.Draw(chart)
    stats = row["stats"]
    label(draw, (80, 82), f"{index}    {EXAMPLES[index]}", 48, True)
    label(draw, (2220, 82), "LAYOUT 11     /     原始标注与复核通行图", 28, True, SLATE, "rm")
    draw.line([(80, 144), (2220, 144)], INK, 3)
    label(draw, (80, 201), f"标注范围    {stats['rooms']} 间房   ·   {stats['halls']} 个厅", 31, True)
    label(draw, (1360, 201), "厅廊直连关系", 31, True)
    bounds = [pt for s in spaces for pt in s["polygon_px"]]
    point = scale(bounds, (86, 275, 1255, 1060))
    for s in spaces:
        kind = s["type"]
        color = LIGHT
        if s["id"] in row["waiting_labels"]:
            color = WAIT
        elif kind in PUBLIC:
            color = TRAVEL
        elif kind == "consultation" and s["level"] == "room":
            color = CLINIC
        elif kind in WORK | AUX:
            color = SUPPORT
        elif kind in ("courtyard", "landscape"):
            color = PLANT
        draw.polygon([point(p) for p in s["polygon_px"]], fill=color, outline=SLATE, width=2)
    draw.line([(1305, 185), (1305, 1146)], LIGHT, 2)
    labels = [
        (CLINIC, "诊室"),
        (WAIT, "明示等候"),
        (TRAVEL, "其余厅廊"),
        (SUPPORT, "工作与辅助"),
        (PLANT, "庭院或景观"),
        (LIGHT, "其余标注"),
    ]
    left = 80
    for color, text in labels:
        draw.rectangle((left, 1113, left + 30, 1143), fill=color)
        label(draw, (left + 44, 1128), text, 24)
        left += 99 + 24 * len(text)

    flow = row["flow"]
    nodes = flow["public_nodes"]
    axis = flow["axis"]["path"]
    trunk = {frozenset(p) for p in pairwise(axis)}
    graph = nx.Graph()
    graph.add_nodes_from(n["id"] for n in nodes)
    graph.add_edges_from((n["id"], k) for n in nodes for k in n["public_links"])
    positions = layout(graph)
    for a, b in graph.edges():
        primary = frozenset([a, b]) in trunk
        draw.line([positions[a], positions[b]], EDGE if primary else "#8ca3b1", 8 if primary else 4)
    for k, (x, y) in positions.items():
        radius = 17 if len(nodes) <= 20 else 8
        color = WAIT if k in row["waiting_labels"] else TRAVEL
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), color, INK, 3)
        if len(nodes) <= 20:
            label(draw, (x, y - 37), k, 20, True, INK, "mm", 2)
    label(draw, (1360, 1128), "褐线为最大连通部分的一条图直径路径", 25, False, EDGE)
    draw.line([(80, 1190), (2220, 1190)], INK, 2)
    info = f"{stats['branches']} 个分支节点    ·    {stats['independent_cycles']} 个独立环    ·    "
    if stats["clinics"]:
        info += f"{stats['direct_wait']} 间诊室直连等候    ·    {stats['via_public']} 间经其他厅廊到达"
        info += f"    ·    {stats['undetermined']} 间关系未定"
    else:
        info += "无明确诊室类型标注，候诊联系未计"
    label(draw, (80, 1250), info, 30, True)
    label(
        draw,
        (80, 1312),
        "图形依据标注多边形绘制，空白处可能缺少标注。右图按连接关系排布，不能测量步行距离。",
        24,
        False,
        SLATE,
    )
    chart.save(OUT / f"sample-{index}.png", dpi=(200, 200))


def main():
    samples, _, _, _, _ = inputs()
    records = json.loads((OUT / "evidence.json").read_bytes())
    for sample, row in zip(samples, records["rows"], strict=True):
        if sample["sample_id"] != row["stats"]["id"]:
            raise ValueError("Mismatched sample")
        if sample["sample_id"] in EXAMPLES:
            figure(row, sample)


if __name__ == "__main__":
    main()
