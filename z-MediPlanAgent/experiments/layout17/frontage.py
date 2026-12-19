"""Same-scale pharmacy elevation check using generated plan geometry only."""

import pymupdf as pdf

from experiments.layout14.batch import read
from experiments.layout17.draw import (
    GREY,
    INK,
    SEA,
    Board,
    View,
    base,
    fit_labels,
    measurements,
    plan_sheet,
)

from .alignment import profile
from .analysis import issued
from .survey import BASE


def crop(doc, p):
    band = [r for r in p["rooms"] if r.get("sector") == "store"]
    x = min(r["box"][0] for r in band)
    u = max(r["box"][2] for r in band)
    y = max(r["box"][3] for r in band)
    bounds = (x - 0.7, y - 6.2, u + 0.7, y + 7.5)
    g = Board(doc, "", "", "", 2000)
    f = View(bounds, (80, 200, 2224, 1810))
    base(g, p, f, marks=False)
    fit_labels(g, f, p, measurements(p), detail=True)
    g.finish()
    return pdf.Rect(80, 200, 2224, 1810)


def compare(doc, old, new):
    g = Board(
        doc,
        "药房后场外墙对齐",
        "狭长地块    /    入口复选方案",
        "两图同尺度。收发通道位置与总开间保持不变，按任务书重新分配外侧开间和柱位。房间面积为扣柱后的净面积。",
        1350,
    )
    for j, r in enumerate((old, new)):
        p = r["plan"]
        result = profile(p)
        x = 54 + j * 1116
        g.text(x, 201, ("原方案", "对齐后")[j], 32, INK, True)
        g.text(x + 1076, 201, f"外墙进退差  {result['offset']:.2f} m", 24, SEA, True, 1)
        rooms = sorted((t for t in p["rooms"] if t.get("sector") == "store"), key=lambda t: t["box"][0])
        dims = measurements(p)["room_mm"]
        for i, t in enumerate(rooms):
            v = x + i * 270
            g.text(v, 1100, t["name"], 24, GREY)
            g.text(v, 1145, f"{result['rooms'][t['name']]:.2f} m²", 29, INK, True)
            g.text(v, 1190, " × ".join(dims[t["id"]]) + " mm", 20, SEA)
    g.finish()
    for j, r in enumerate((old, new)):
        x = 54 + j * 1116
        with pdf.open() as source:
            clip = crop(source, r["plan"])
            g.page.show_pdf_page(pdf.Rect(x, 230, x + 1076, 1038), source, 0, clip=clip)


def main():
    folder = max((BASE / "alignment").glob("*/summary.json")).parent
    old = issued("Alt-Slender")
    new = read(folder / "Alt-Slender.json")
    assert new["ok"] and old["request"] == new["request"]
    with pdf.open() as doc:
        compare(doc, old, new)
        plan_sheet(
            doc, new, "狭长地块　药房后场对齐后", "原图册第 36 页方案复排。门诊入口、科室分配与交通骨架不变。"
        )
        doc.subset_fonts()
        doc.save(folder / "Alignment.pdf", garbage=4, deflate=True)
    with pdf.open(folder / "Alignment.pdf") as doc:
        for i, page in enumerate(doc):
            assert not page.get_images()
            page.get_pixmap(matrix=pdf.Matrix(0.58, 0.58)).save(folder / f"view{i}.png")
    print(folder.name)


if __name__ == "__main__":
    main()
