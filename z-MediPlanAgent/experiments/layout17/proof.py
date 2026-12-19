"""Temporary contact sheets of the issued rooms for visual checks."""

import pymupdf as fitz
from PIL import Image, ImageDraw

from core.workspace import ACCEPTANCE
from experiments.layout10.draw import View
from experiments.layout14.batch import read
from experiments.layout14.draw_dims import measurements
from experiments.layout16.draw import Board, base

ROOT = ACCEPTANCE / "layout17"


def render(files, name, width=450, cols=3):
    tile = Image.new("RGB", (width * cols, (width + 30) * ((len(files) + cols - 1) // cols)), "white")
    text = ImageDraw.Draw(tile)
    for i, path in enumerate(files):
        p = read(path)["plan"]
        x, y = i % cols * width, i // cols * (width + 30)
        text.text((x + 10, y + 4), path.stem, fill="#245451")
        if not p:
            continue
        with fitz.open() as doc:
            g = Board(doc, "", "", "", 2500)
            f = View(measurements(p)["bounds_m"], (90, 225, 2200, 2315))
            base(g, p, f)
            g.finish()
            a = width / 2304
            px = g.page.get_pixmap(matrix=fitz.Matrix(a, a), clip=fitz.Rect(0, 150, 2304, 2400))
            tile.paste(Image.frombytes("RGB", (px.width, px.height), px.samples), (x, y + 20))
    tile.save(ROOT / (name + ".png"))
