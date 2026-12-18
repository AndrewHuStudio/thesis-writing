"""Render working plates directly from trial geometry, without publishing them."""

from pathlib import Path
import json
import sys

import pymupdf as pdf
from shapely import box, union_all, Polygon

from experiments.layout07_atlas import Sheet, transform, TEAL, INK, WHITE, RED
from tools.layout07.proposal import generate, revise
from tools.layout_design import polygon
from . import ROOT

PALETTE = [
    "B4E2D3",
    "BBD6F4",
    "F3CEB6",
    "F1DB9C",
    "DAD2EE",
    "B3DDDF",
    "E6C4D2",
    "D1E7B7",
    "C0CADD",
    "D9BCA8",
    "CBD9B9",
    "E0D7C7",
]


def read(path):
    return json.loads(path.read_text("utf8"))


def shade(row):
    t = row["semantics"]["type"]
    group = row["group_id"]
    if t in ("corridor", "entrance", "hall"):
        return {
            "entrance": "90C8C1",
            "hall": "FFC363",
            "corridor": "E2E7EF" if group == "support" else "FAF7EF",
        }[t]
    if group.startswith("zone"):
        return PALETTE[int(group[4:]) % len(PALETTE)]
    return "CCD4DF" if group == "support" else "E9DAEB"


def preview(folder, options, case):
    pdfdoc = pdf.open()
    for item in options["alternatives"]:
        state = {
            "project": (1, case["project"]),
            "design_brief": (1, case["brief"]),
            "spatial_topology": (0, None),
        }

        def snap(keys):
            return {k: state[k] for k in keys}

        top = revise(item["patch"], {}, "试排", 1, snap)
        state["spatial_topology"] = (1, top)
        _, _, _, floor, _ = generate(
            snap, dict(project_revision=1, brief_revision=1, topology_revision=1), item
        )
        sh = Sheet(pdfdoc)
        shapes = {r["id"]: polygon(r) for r in floor["spaces"]}
        mass = union_all(list(shapes.values()))
        sc, pt = transform(mass, 25, 75, 1450, 880)
        m = item["metrics"]
        sh.text(
            34,
            44,
            f'{folder.name}   /   {m["candidate"]:02}     试排     {m["policy"]}     {m["instances"]} 个空间     {m["median_m"]:.1f} – {m["longest_m"]:.1f} m     交通 {m["traffic_share"]:.1%}',
            26,
            INK,
            True,
        )
        for hole in mass.interiors:
            sh.poly(Polygon(hole), pt, "DCEBCF")
        for row in top["instances"]:
            g = shapes[row["id"]]
            sh.poly(g, pt, shade(row), INK, 1.25)
            x, y = pt(*g.centroid.coords[0])
            a, b, c, d = g.bounds
            sh.text(x, y + 4, row["name"], min(16, sc * 0.95), INK, True, 0.5, (c - a) * sc * 0.94)
        for r in floor["openings"]:
            pts = [pt(*xy) for xy in r["segment"]]
            sh.line(pts, WHITE, 4)
            sh.line(pts, TEAL if r["to_id"] else RED, 2.5 if r["to_id"] else 7)
        sh.p.get_pixmap(matrix=pdf.Matrix(0.78, 0.78)).save(folder / f'proof{m["candidate"]}.png')
    if len(pdfdoc):
        pdfdoc.save(folder / "proof.pdf", deflate=True, garbage=4)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        path = ROOT / name
        preview(path, read(path / "options.json"), read(path / "input.json"))
