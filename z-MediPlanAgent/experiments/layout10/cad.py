"""Editable metric CAD exchange. The DXF and the vector drawings read the same issued snapshot."""

import sys
from math import atan2, degrees
from pathlib import Path

from shapely import get_parts
from shapely.geometry import shape

from . import TMP


def library():
    try:
        import ezdxf
    except ImportError:
        sys.path.append(str(TMP / "exportlib"))
        import ezdxf
    return ezdxf


def bearings(leaf):
    x, y = leaf["hinge"]
    values = [degrees(atan2(b - y, a - x)) % 360 for a, b in [leaf["arc"][0], leaf["arc"][-1]]]
    return values if leaf["angle"] > 0 else values[::-1]


def write_dxf(plan, path, project):
    ez = library()
    doc = ez.new("R2010")
    doc.units = ez.units.M
    doc.header["$MEASUREMENT"] = 1
    doc.styles.add("CN", font="simhei.ttf")
    layers = {
        "A-WALL": 7,
        "A-DOOR": 3,
        "A-SWING": 4,
        "A-FRAME": 7,
        "A-ANNO": 7,
        "A-EQPM": 8,
        "A-SEAT": 8,
        "A-TRACK": 3,
        "A-COUNTER": 6,
        "A-AXIS": 9,
        "A-SITE": 1,
        "A-SETBACK": 5,
        "A-RETENTION": 30,
        "A-NET": 9,
        "A-MOVE": 9,
        "A-ID": 9,
    }
    for name, color in layers.items():
        layer = doc.layers.add(name, color=color, lineweight=40 if name == "A-WALL" else 13)
        if name in ("A-AXIS", "A-NET", "A-MOVE", "A-ID"):
            layer.off()
    space = doc.modelspace()

    def draw(points, layer, closed=False):
        return space.add_lwpolyline(points, close=closed, dxfattribs={"layer": layer})

    def caption(text, x, y, h, layer="A-ANNO"):
        space.add_text(text, height=h, dxfattribs={"layer": layer, "style": "CN"}).set_placement(
            (x, y), align=ez.enums.TextEntityAlignment.MIDDLE_CENTER
        )

    for poly in get_parts(shape(plan["solid"])):
        for ring in [poly.exterior, *poly.interiors]:
            draw(list(ring.coords)[:-1], "A-WALL", True)
    for wall in plan["walls"]:
        draw(wall["axis"], "A-AXIS")
    for door in plan["doors"]:
        mid = [sum(q) / 2 for q in zip(*door["segment"])]
        caption(door["id"], *mid, 0.13, "A-ID")
        for frame in door["frame"]:
            draw(frame, "A-FRAME", True)
        if door["kind"] == "window":
            draw(door["segment"], "A-COUNTER")
        for leaf in door["leaves"]:
            draw([leaf["hinge"], leaf["tip"]], "A-DOOR")
            space.add_circle(leaf["hinge"], 0.032, dxfattribs={"layer": "A-FRAME"})
            space.add_arc(leaf["hinge"], leaf["radius"], *bearings(leaf), dxfattribs={"layer": "A-SWING"})
            draw(leaf["sweep"], "A-MOVE", True)
        for panel in door["sliders"]:
            draw(panel["travel"], "A-TRACK")
            draw(panel["panel"], "A-DOOR")
            (a, b), (x, y) = panel["panel"]
            dx, dy = (x - a) * 0.17, (y - b) * 0.17
            draw(
                [(x - dx + dy * 0.6, y - dy - dx * 0.6), (x, y), (x - dx - dy * 0.6, y - dy + dx * 0.6)],
                "A-TRACK",
            )
        if door["kind"] == "automatic":
            caption("AUTO", mid[0], mid[1], 0.16)
    for r in plan["rooms"]:
        x, y, u, v = r["clear"]
        draw([(x, y), (u, y), (u, v), (x, v)], "A-NET", True)
        label = r["name"]
        height = min(0.28, (u - x) * 0.76 / max(len(label), 1))
        caption(label, (x + u) / 2, (y + v) / 2 + 0.15, height)
        caption(r["id"], (x + u) / 2, (y + v) / 2 - 0.45, 0.13, "A-ID")
        if r["target"]:
            caption(f"{r['net']:.1f} m²", (x + u) / 2, (y + v) / 2 - 0.2, 0.18)
    for item in plan["furniture"]:
        a, b, c, d = item["box"]
        draw([(a, b), (c, b), (c, d), (a, d)], "A-SEAT" if item["kind"] == "seat" else "A-EQPM", True)
    site = project["layout_site"]
    for layer, items in (
        ("A-SITE", [site["boundary"]]),
        ("A-SETBACK", site["buildable_areas"]),
        ("A-RETENTION", project.get("fixed_objects", [])),
    ):
        for item in items:
            poly = item["polygon"]
            for ring in [poly["exterior"], *poly["holes"]]:
                draw(ring, layer, True)
    for entry in site["entrance_anchors"]:
        space.add_circle(entry["point"], 0.45, dxfattribs={"layer": "A-SITE"})
    doc.saveas(Path(path))
    imported = ez.readfile(str(path))
    report = imported.audit()
    if report.has_errors or report.has_fixes:
        raise ValueError(("DXF audit", len(report.errors), len(report.fixes)))
    arcs = imported.modelspace().query("ARC")
    witnesses = [leaf for d in plan["doors"] for leaf in d["leaves"]]
    assert len(arcs) == len(witnesses)
    for arc, leaf in zip(arcs, witnesses):
        assert abs(arc.dxf.radius - leaf["radius"]) < 1e-6
        assert abs((arc.dxf.end_angle - arc.dxf.start_angle) % 360 - 90) < 1e-6
    return {"arcs": len(arcs), "entities": len(imported.modelspace()), "metres": imported.units == ez.units.M}
