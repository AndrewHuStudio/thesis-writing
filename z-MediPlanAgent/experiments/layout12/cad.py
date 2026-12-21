"""Editable DXF using Layout10's measured wall, leaf and door exporter plus explicit access labels."""

import json
from hashlib import sha256
from math import dist
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from shapely import get_parts
from shapely.geometry import shape

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout10.cad import library, write_dxf

from .draw_symbols import portals

OUT = ACCEPTANCE / "layout12/plates/cad"
DOC = ROOT / "../docs/layout/layout12"


def text(ez, model, label, point, height, layer, color=None):
    opts = {"layer": layer, "style": "CN"}
    entity = model.add_text(label, height=height, dxfattribs=opts)
    entity.set_placement(point, align=ez.enums.TextEntityAlignment.MIDDLE_CENTER)
    if color:
        entity.rgb = tuple(bytes.fromhex(color))


def verify(plan, path, entrances):
    ez = library()
    doc = ez.readfile(str(path))
    audit = doc.audit()
    if audit.has_errors or audit.has_fixes or doc.units != ez.units.M:
        raise ValueError(("DXF audit", len(audit.errors), len(audit.fixes), doc.units))
    model = doc.modelspace()

    def matches(layer, coords, closed):
        lines = model.query(f'LWPolyLine[layer=="{layer}"]')
        if len(lines) != len(coords):
            raise ValueError(f"{layer} entity count changed")
        for curve, expected in zip(lines, coords, strict=True):
            pts = curve.get_points("xy")
            if curve.closed != closed or len(pts) != len(expected):
                raise ValueError(f"{layer} truncated curve")
            if any(dist(p, q) > 1e-6 for p, q in zip(pts, expected, strict=True)):
                raise ValueError(f"{layer} coordinates changed")
        return len(lines)

    rings = [list(r.coords)[:-1] for part in get_parts(shape(plan["solid"]))
             for r in (part.exterior, *part.interiors)]
    walls = matches("A-WALL", rings, True)
    windows = matches("A-COUNTER", [d["segment"] for d in plan["doors"] if d["kind"] == "window"], False)
    arcs = list(model.query("ARC"))
    leaves = [leaf for d in plan["doors"] for leaf in d["leaves"]]
    for arc, leaf in zip(arcs, leaves, strict=True):
        if dist(tuple(arc.dxf.center)[:2], leaf["hinge"]) > 1e-6 or abs(arc.dxf.radius - leaf["radius"]) > 1e-6:
            raise ValueError("DXF hinge or radius changed")
        if abs((arc.dxf.end_angle - arc.dxf.start_angle) % 360 - abs(leaf["angle"])) > 1e-6:
            raise ValueError("DXF swing angle changed")
    tags = model.query('TEXT[layer=="A-ACCESS"]')
    if [e.dxf.text for e in tags] != [e.code + " " + e.label for e in entrances]:
        raise ValueError("Entrance role label mismatch")
    furniture = len(model.query('LWPolyLine[layer=="A-SEAT" | layer=="A-EQPM"]'))
    if furniture != len(plan["furniture"]):
        raise ValueError("Missing equipment outline")
    return {"metres": True, "wall_rings": walls, "windows": windows, "arcs": len(arcs), "furniture": furniture,
                "entities": len(model), "anchors": [e.key for e in entrances], "audit_fixes": 0, "audit_errors": 0}


def export(plan, path, *, project=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    project = project or plan["project"]
    entrances = portals(plan, project)
    write_dxf(plan, path, project)
    ez = library()
    doc = ez.readfile(str(path))
    for key, color in [("A-ACCESS", 1), ("A-KEY", 8), ("A-FIXTURE-ID", 9)]:
        layer = doc.layers.add(key, color=color)
        if key == "A-FIXTURE-ID":
            layer.off()
    model = doc.modelspace()
    at = {e["id"]: e["point"] for e in project["layout_site"]["entrance_anchors"]}
    for item in entrances:
        x, y = item.pos
        dx, dy = item.normal
        a, b = (.24, .93) if item.role != "waste" else (.93, .24)
        triangle = [(x - a * dx, y - a * dy), (x - b * dx + .24 * dy, y - b * dy - .24 * dx),
                    (x - b * dx - .24 * dy, y - b * dy + .24 * dx)]
        arrow = model.add_lwpolyline(triangle, close=True, dxfattribs={"layer": "A-ACCESS"})
        arrow.rgb = tuple(bytes.fromhex(item.color))
        label = item.code + " " + item.label
        point = (x - dx * (1.5 + len(label) * .12), y - dy * 1.45)
        text(ez, model, label, point, .29, "A-ACCESS", item.color)
        if item.key in at:
            text(ez, model, item.code, at[item.key], .32, "A-SITE", item.color)
    for item in plan["furniture"]:
        x, y, u, v = item["box"]
        text(ez, model, item["kind"], ((x + u) / 2, (y + v) / 2), .08, "A-FIXTURE-ID")
    pts = project["layout_site"]["boundary"]["polygon"]["exterior"]
    lo, hi = zip(*pts)
    left, top = min(lo), max(hi) + 3
    text(ez, model, "N", (left + 1, top + 3.8), .42, "A-KEY")
    model.add_lwpolyline([(left + .52, top), (left + 1, top + 3.2), (left + 1.48, top),
                          (left + 1, top + .62)], close=True, dxfattribs={"layer": "A-KEY"})
    for i in range(6):
        x = left + 4 + 2 * i
        model.add_line((x, top), (x, top + .36), dxfattribs={"layer": "A-KEY"})
        if i in (0, 5):
            text(ez, model, "10 m" if i else "0", (x, top + .8), .32, "A-KEY")
    model.add_line((left + 4, top), (left + 14, top), dxfattribs={"layer": "A-KEY"})
    text(ez, model, "MEDIPLAN 12  /  概念研究图", (left + 9, top + 2.2), .43, "A-KEY")
    from ezdxf import zoom

    zoom.extents(model)
    doc.saveas(path)
    return verify(plan, path, entrances)


def item(job):
    code, planfile = job
    planfile = Path(planfile)
    plan = json.loads(planfile.read_bytes())
    path = OUT / (code + ".dxf")
    report = export(plan, path)
    return dict(file=path.name, source=planfile.relative_to(ACCEPTANCE).as_posix(),
                source_sha256=sha256(planfile.read_bytes()).hexdigest(),
                sha256=sha256(path.read_bytes()).hexdigest(), **report)


def package(jobs, *, workers=3):
    from concurrent.futures import ProcessPoolExecutor

    if not jobs or len({code for code, _ in jobs}) != len(jobs):
        raise ValueError("No CAD sheets or duplicate CAD code")
    with ProcessPoolExecutor(workers) as pool:
        reports = list(pool.map(item, jobs))
    DOC.mkdir(parents=True, exist_ok=True)
    audit = OUT / "audit.json"
    audit.write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
    target = DOC / "CAD.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as z:
        for row in reports:
            z.write(OUT / row["file"], row["file"])
        z.write(audit, "audit.json")
    with ZipFile(target) as z:
        if z.testzip() or len(z.namelist()) != len(jobs) + 1:
            raise ValueError("Corrupt CAD archive")
        for row in reports:
            if sha256(z.read(row["file"])).hexdigest() != row["sha256"]:
                raise ValueError("Drawing fingerprint mismatch")
    return reports
