"""Export and reopen native dimension entities, column axes and glazing segments."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from math import dist

from experiments.layout14.batch import write
from experiments.layout14.cad import (
    audit,
    dimension_specs,
    export,
    library,
    measurements,
    mm,
)

from .analysis import issued
from .analysis import names as catalogue
from .survey import BASE


def save(name):
    p = issued(name)["plan"]
    path = BASE / "cad" / (name + ".dxf")
    try:
        export(p, path)
    except ValueError as exc:
        # ezdxf renders exact half millimetres with a different tie rule. Handle only
        # those MTEXTs, then rerun the complete native geometry and annotation audit.
        if not str(exc).startswith("DXF dimension labels disagree"):
            raise
    ez = library()
    doc = ez.readfile(str(path))
    m = doc.modelspace()
    corrected = []
    for dim, (a, b, _, _, _) in zip(m.query("DIMENSION"), dimension_specs(p, measurements(p)), strict=True):
        raw = dist(a, b) * 1000
        if abs(raw % 1 - 0.5) > 1e-6:
            continue
        for item in doc.blocks.get(dim.dxf.geometry).query("MTEXT"):
            value = mm(dist(a, b))
            if item.text != value:
                corrected.append([dim.dxf.handle, raw, item.text, value])
                item.text = value
    for obj in m.query('TEXT[layer=="A-KEY"]'):
        obj.dxf.text = obj.dxf.text.replace("MEDIPLAN 14", "MEDIPLAN 17")
    doc.layers.add("A-GLAZING", color=4, lineweight=18)
    for w in p["windows"]:
        m.add_line(*w["segment"], dxfattribs={"layer": "A-GLAZING"})
    deg = issued(name)["case"].get("basis", {}).get("ccw_deg", 0)
    site = p["project"]["layout_site"]["boundary"]["polygon"]["exterior"]
    from math import cos, radians, sin

    dx, dy = sin(radians(deg)), cos(radians(deg))
    x, y = max(a for a, b in site) + 5, max(b for a, b in site) - 7
    d = {"layer": "A-SITE"}
    m.add_line((x, y), (x + 5 * dx, y + 5 * dy), dxfattribs=d)
    m.add_text("N", height=0.7, dxfattribs=d).set_placement((x + 6 * dx, y + 6 * dy))
    m.add_solid(
        [
            (x + 5 * dx, y + 5 * dy),
            (x + 3 * dx - 0.4 * dy, y + 3 * dy + 0.4 * dx),
            (x + 3 * dx + 0.4 * dy, y + 3 * dy - 0.4 * dx),
        ],
        dxfattribs=d,
    )
    for key in ("A-DIM-ROOM", "S-GRID"):
        doc.layers.get(key).off()
    doc.saveas(path)
    receipt = audit(p, path, measurements(p))
    windows = ez.readfile(str(path)).modelspace().query('LINE[layer=="A-GLAZING"]')
    for item, expected in zip(windows, p["windows"], strict=True):
        for q, t in zip((item.dxf.start, item.dxf.end), expected["segment"], strict=True):
            if dist(tuple(q)[:2], t) > 1e-6:
                raise ValueError("changed glazing")
    receipt.update(half_mm=corrected, windows=len(windows), sha256=sha256(path.read_bytes()).hexdigest())
    print(name, receipt["dimension_entities"], len(windows), flush=True)
    return receipt


def main():
    (BASE / "cad").mkdir(exist_ok=True)
    names = catalogue()
    with ProcessPoolExecutor(max_workers=3) as pool:
        write(BASE / "cad/verified.json", dict(zip(names, pool.map(save, names), strict=True)))


if __name__ == "__main__":
    main()
