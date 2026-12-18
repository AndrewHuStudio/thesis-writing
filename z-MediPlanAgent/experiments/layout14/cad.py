"""Write and read back metric study DXFs with independent dimension and structural layers."""

import json
from hashlib import sha256
from itertools import pairwise
from math import dist
from pathlib import Path

from core.workspace import ACCEPTANCE
from experiments.layout10.cad import library
from experiments.layout12.cad import export as architecture
from experiments.layout12.cad import text, verify
from experiments.layout12.draw_symbols import portals

from .draw_dims import PIER, measurements, mm, view_bounds

OUT = ACCEPTANCE / "layout14/plates/cad"


def dimension_specs(plan, data):
    """Yield extension points, baseline, rotation and layer in model coordinates."""
    x, y, u, v = data["bounds_m"]
    yield (x, v), (u, v), (x, v + 2.7), 0, "A-DIM-EXT"
    yield (u, y), (u, v), (u + 2.7, y), 90, "A-DIM-EXT"
    x, y, _, _ = view_bounds(plan, True)
    for a, b in pairwise(data["axes_m"]["x"].values()):
        yield (a, y - 1.2), (b, y - 1.2), (a, y - 2.6), 0, "A-DIM-BAY"
    for a, b in pairwise(data["axes_m"]["y"].values()):
        yield (x - 1.2, a), (x - 1.2, b), (x - 2.6, a), 90, "A-DIM-BAY"
    for r in plan["rooms"]:
        x, y, u, v = r["clear"]
        yield (x, y), (u, y), (x, y + 0.42), 0, "A-DIM-ROOM"
        yield (x, y), (x, v), (x + 0.42, y), 90, "A-DIM-ROOM"


def add_layers(doc):
    doc.linetypes.add(
        "GRID14", pattern=[2.2, 1.6, -0.22, 0.16, -0.22], description="Grid centrelines"
    )
    doc.layers.add("S-GRID", color=5, linetype="GRID14", lineweight=9)
    doc.layers.add("S-AXIS-ID", color=5)
    doc.layers.add("S-COLUMN", color=1, lineweight=50)
    doc.layers.add("S-COLUMN-ID", color=1).off()
    doc.layers.add("A-DIM-EXT", color=7)
    doc.layers.add("A-DIM-BAY", color=5)
    doc.layers.add("A-DIM-ROOM", color=3).off()
    for style, size in (("MP14", 0.32), ("MP14-CLEAR", 0.16)):
        doc.dimstyles.add(
            style,
            dxfattribs={
                "dimtxt": size,
                "dimlfac": 1000,
                "dimdec": 0,
                "dimlunit": 2,
                "dimtad": 1,
                "dimgap": 0.07,
                "dimexo": 0.1,
                "dimexe": 0.12,
                "dimtsz": size * 0.44,
                "dimasz": size * 0.44,
                "dimtxsty": "CN",
            },
        )


def add_grid(ez, model, plan, data):
    x, y, u, v = view_bounds(plan, True)
    # The transverse projections of the two wings can be closer than a standard bubble.
    pitch = min(
        (b - a for row in data["axes_m"].values() for a, b in pairwise(row.values())),
        default=2,
    )
    radius = min(0.45, pitch * 0.43)
    letter = min(0.31, radius * 0.69)
    for name, coord in data["axes_m"]["x"].items():
        origin = (coord, y - 4.0)
        model.add_line(
            (coord, y - 4.0 + radius), (coord, v + 0.78), dxfattribs={"layer": "S-GRID"}
        )
        model.add_circle(origin, radius, dxfattribs={"layer": "S-AXIS-ID"})
        text(ez, model, name, origin, letter, "S-AXIS-ID")
    for name, coord in data["axes_m"]["y"].items():
        origin = (x - 4.0, coord)
        model.add_line(
            (x - 4.0 + radius, coord), (u + 0.78, coord), dxfattribs={"layer": "S-GRID"}
        )
        model.add_circle(origin, radius, dxfattribs={"layer": "S-AXIS-ID"})
        text(ez, model, name, origin, letter, "S-AXIS-ID")
    for key, (x, y, u, v) in data["columns_m"].items():
        vertices = [(x, y), (u, y), (u, v), (x, v)]
        col = model.add_lwpolyline(
            vertices, close=True, dxfattribs={"layer": "S-COLUMN"}
        )
        col.rgb = tuple(bytes.fromhex(PIER))
        text(ez, model, key, ((x + u) / 2, (y + v) / 2), 0.1, "S-COLUMN-ID")


def audit(plan, path, data):
    ez = library()
    base = verify(plan, path, portals(plan))
    doc = ez.readfile(str(path))
    model = doc.modelspace()
    if doc.units != ez.units.M:
        raise ValueError("Drawing unit changed")
    ids = [a.dxf.text for a in model.query('TEXT[layer=="S-AXIS-ID"]')]
    if ids != [*data["axes_m"]["x"], *data["axes_m"]["y"]]:
        raise ValueError("Missing or changed axis labels")
    markers = model.query('CIRCLE[layer=="S-AXIS-ID"]')
    if len(markers) != len(ids) or any(
        dist(a.dxf.center, b.dxf.center) < a.dxf.radius + b.dxf.radius
        for a, b in pairwise(markers)
    ):
        raise ValueError("Missing or overlapping axis bubbles")
    axes = model.query('LINE[layer=="S-GRID"]')
    for line, (k, value) in zip(
        axes,
        ((i, t) for i, a in enumerate(data["axes_m"].values()) for t in a.values()),
        strict=True,
    ):
        if max(abs(line.dxf.start[k] - value), abs(line.dxf.end[k] - value)) > 1e-6:
            raise ValueError("Axis coordinate changed")
    cols = model.query('LWPOLYLINE[layer=="S-COLUMN"]')
    for obj, (x, y, u, v) in zip(cols, data["columns_m"].values(), strict=True):
        pts = [(x, y), (u, y), (u, v), (x, v)]
        if not obj.closed or any(
            dist(p, q) > 1e-6 for p, q in zip(pts, obj.get_points("xy"), strict=True)
        ):
            raise ValueError("Corrupt column outline")
    dims = model.query("DIMENSION")
    for obj, (p, q, _, _, layer) in zip(dims, dimension_specs(plan, data), strict=True):
        factor = doc.dimstyles.get(obj.dxf.dimstyle).dxf.dimlfac
        if (
            obj.dxf.layer != layer
            or abs(obj.get_measurement() - dist(p, q)) > 1e-6
            or factor != 1000
        ):
            raise ValueError("Native dimension changed")
        labels = [
            span.text for span in obj.virtual_entities() if span.dxftype() == "MTEXT"
        ]
        if labels != [mm(dist(p, q))]:
            raise ValueError(
                f"DXF dimension labels disagree: {labels} vs {mm(dist(p, q))}"
            )
    return dict(
        base,
        axes=len(axes),
        columns=len(cols),
        dimension_entities=len(dims),
        room_dimensions=2 * len(plan["rooms"]),
        display_unit="mm",
    )


def export(plan, path):
    path = Path(path)
    data = measurements(plan)
    architecture(plan, path)
    ez = library()
    doc = ez.readfile(str(path))
    model = doc.modelspace()
    add_layers(doc)
    for item in model.query('TEXT[layer=="A-KEY"]'):
        if "MEDIPLAN 12" in item.dxf.text:
            item.dxf.text = "MEDIPLAN 14  /  概念研究图"
    labels = [
        obj
        for obj in model.query('TEXT[layer=="A-ANNO"]')
        if obj.dxf.text.endswith(" m²")
    ]
    for obj, room in zip(
        labels, (r for r in plan["rooms"] if r["target"]), strict=True
    ):
        obj.dxf.text = f"{data['room_usable_m2'][room['id']]:.1f} m²"
    add_grid(ez, model, plan, data)
    for a, b, base, angle, layer in dimension_specs(plan, data):
        dim = model.add_linear_dim(
            base=base,
            p1=a,
            p2=b,
            angle=angle,
            dimstyle="MP14-CLEAR" if layer == "A-DIM-ROOM" else "MP14",
            dxfattribs={"layer": layer},
        )
        dim.render()
    from ezdxf import zoom

    zoom.extents(model)
    doc.saveas(path)
    return audit(plan, path, data)


def write_job(job):
    code, source, p = job
    target = OUT / (code + ".dxf")
    receipt = export(p, target)
    return dict(
        file=target.name,
        source=source,
        digest=p["digest"],
        sha256=sha256(target.read_bytes()).hexdigest(),
        **receipt,
    )


def publish(jobs, workers=3):
    """Keep intermediate DXFs in the review workspace, alongside measurements."""
    from concurrent.futures import ProcessPoolExecutor

    OUT.mkdir(exist_ok=True, parents=True)
    seen = set()
    for code, _, _ in jobs:
        if not code or not code.replace("-", "").replace("_", "").isalnum():
            raise ValueError(f"Invalid drawing name {code}")
        if code.casefold() in seen:
            raise ValueError(f"Duplicate drawing name {code}")
        seen.add(code.casefold())
    if len(jobs) <= 1 or workers == 1:
        rows = list(map(write_job, jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(write_job, jobs))
    (OUT / "audit.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return rows
