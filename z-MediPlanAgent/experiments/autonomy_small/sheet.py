"""Render the current verified campus geometry without changing coordinates or doors."""
import io
import re

import pymupdf
from reportlab.pdfgen.canvas import Canvas

from experiments.campus.atlas import bar, north
from experiments.campus.draw import W, H, Map, Pen, DIM, TEAL, INK
from layout_engine.site import redline


def render(out, project, plan, check):
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(W, H))
    canvas.setTitle(project["commission"] + "首层研究平面")
    pen = Pen(canvas)
    site = project["layout_site"]
    rooms = project["rooms"]
    x, y, u, v = redline(project).bounds
    margin = max(r["width"] for r in site["roads"]) * 0.8
    data = dict(project=project, plan=plan, clear=check["clear"])
    drawing = Map(canvas, data, (x-margin, y-margin, u+margin, v+margin), (55, 145, 1770, 1390))
    drawing.site()
    drawing.floor()
    drawing.arrivals(links=False)
    bar(pen, drawing.scale, 95, 86)
    north(pen, 1730, 1460)
    pen.text(95, H-78, project["commission"] + "   /   首层研究平面", 36, INK, True)
    pen.text(390, 90, "入口编号按任务书排列    ·    红色为入口开口    ·    面积单位为平方米", 19, DIM)
    pen.text(1850, H-80, f"{len(rooms)} 间房    /    外墙占地 {check['footprint']:.1f} ㎡", 24, TEAL, True)
    for i, gate in enumerate(site["entrance_anchors"], 1):
        pen.text(1850, H-110-i*32, f"{i}    {gate['label']}", 19)
    pen.text(1850, H-305, "编号        房间名称", 18, DIM)
    pen.text(W-85, H-305, "净面积", 18, DIM, align="right")
    step = min(39, (H-460)/len(rooms))
    for i, (key, room) in enumerate(rooms.items()):
        row = H-345-i*step
        pen.text(1850, row, key, 18, TEAL, True)
        pen.text(1940, row, room["name"], 18, limit=250)
        pen.text(W-85, row, f"{check['clear'][key]:.1f}", 18, align="right")
    pen.text(1850, 90, "研究输出，结构及法规尚待专业复核", 18, DIM)
    canvas.showPage()
    canvas.save()
    payload = stream.getvalue()
    with pymupdf.open(stream=payload, filetype="pdf") as pdf:
        if len(pdf) != 1 or not pdf[0].get_drawings():
            raise ValueError("Missing vector floor drawing")
        labels = pdf[0].get_text(clip=pymupdf.Rect(0, 0, 1825, H))
        ids = set(re.findall(r"[A-Z]+[0-9]+", labels))
        if not rooms.keys() <= ids:
            raise ValueError(f"Missing room labels in plan: {sorted(rooms.keys() - ids)}")
    (out / "floor.pdf").write_bytes(payload)
