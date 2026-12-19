"""Editable concept drawings. Verify north, measured windows, and optional movement layers."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from math import cos, dist, radians, sin

from experiments.layout14.batch import read, write
from experiments.layout14.cad import audit, dimension_specs, export, library, measurements, mm

from .drawing import ART, FOLDER, issued, witness

CAD = FOLDER / "cad"


def paths(r):
    for role, routes in r["review"]["journeys"]["routes"].items():
        for route in routes:
            if len(route["points"]) >= 2:
                yield "M-" + role.upper(), route["points"]
    for route in r["clearance"]["entries"].values():
        if len(route["approach"]) >= 2:
            yield "M-EXT-" + route["role"].upper(), route["approach"]


def north(model, r):
    # Replace the original positive-y arrow in the legend. Only one north mark survives.
    deg = r["case"].get("basis", {}).get("ccw_deg", 0)
    dx, dy = sin(radians(deg)), cos(radians(deg))
    (shape,) = model.query('LWPOLYLINE[layer=="A-KEY"]')
    (symbol,) = (t for t in model.query('TEXT[layer=="A-KEY"]') if t.dxf.text == "N")
    x, y = shape.get_points("xy")[3]
    y += 0.94
    pts = [
        (x + dx * t + dy * w, y + dy * t - dx * w)
        for w, t in ((-0.49, -1.5), (0, 1.65), (0.49, -1.5), (0, -0.78))
    ]
    shape.set_points(pts, format="xy")
    symbol.set_placement((x + 2.17 * dx, y + 2.17 * dy), align=symbol.get_align_enum())
    return deg, pts


def half_mm(model, doc, plan, dims):
    changed = []
    for dim, (a, b, *_rest) in zip(model.query("DIMENSION"), dimension_specs(plan, dims), strict=True):
        raw = dist(a, b) * 1000
        if abs(raw % 1 - 0.5) > 1e-6:
            continue
        for t in doc.blocks.get(dim.dxf.geometry).query("MTEXT"):
            target = mm(dist(a, b))
            if t.text != target:
                changed.append([dim.dxf.handle, raw, t.text, target])
                t.text = target
    return changed


def check_points(points, expected):
    if any(dist(tuple(p)[:2], q) > 1e-6 for p, q in zip(points, expected, strict=True)):
        raise ValueError("Coordinates changed on readback")


def save(ref, *, dest=CAD):
    r = issued(ref)
    p = r["plan"]
    dims = measurements(p)
    path = dest / (ref.replace("/", "--") + ".dxf")
    try:
        export(p, path)
    except ValueError as exc:
        # ezdxf and the project differ in rounding half-millimetre labels.
        # Recheck all extension lines and dimension texts after normalising those ties.
        if not str(exc).startswith("DXF dimension labels disagree"):
            raise
    ez = library()
    doc = ez.readfile(str(path))
    model = doc.modelspace()
    corrected = half_mm(model, doc, p, dims)
    for obj in model.query('TEXT[layer=="A-KEY"]'):
        obj.dxf.text = obj.dxf.text.replace("MEDIPLAN 14", "MEDIPLAN 18")
    deg, arrow = north(model, r)
    doc.layers.add("A-GLAZING", color=4, lineweight=18)
    for window in p["windows"]:
        model.add_line(*window["segment"], dxfattribs={"layer": "A-GLAZING"})
    colors = {"PATIENT": 10, "STAFF": 150, "WASTE": 220, "LOGISTICS": 92, "EMERGENCY": 190, "INPATIENT": 32}
    for layer, pts in paths(r):
        if layer not in doc.layers:
            doc.layers.add(layer, color=colors.get(layer.rsplit("-", 1)[-1], 9), lineweight=30).off()
        model.add_lwpolyline(pts, dxfattribs={"layer": layer})
    for key in ("A-DIM-ROOM", "S-GRID"):
        doc.layers.get(key).off()
    doc.saveas(path)
    report = audit(p, path, dims)
    report["service_windows"] = report.pop("windows")
    copy = ez.readfile(str(path))
    imported = copy.modelspace()
    (mark,) = imported.query('LWPOLYLINE[layer=="A-KEY"]')
    check_points(mark.get_points("xy"), arrow)
    glazing = imported.query('LINE[layer=="A-GLAZING"]')
    for item, expected in zip(glazing, p["windows"], strict=True):
        check_points((item.dxf.start, item.dxf.end), expected["segment"])
    curves = [a for a in imported.query("LWPOLYLINE") if a.dxf.layer.startswith("M-")]
    for item, (key, points) in zip(curves, paths(r), strict=True):
        if item.dxf.layer != key or copy.layers.get(key).is_on():
            raise ValueError(("Movement layer changed", key))
        check_points(item.get_points("xy"), points)
    report.update(
        source=witness(ref),
        file=path.name,
        glazing=len(glazing),
        paths=len(curves),
        ccw_deg=deg,
        half_mm=corrected,
        sha256=sha256(path.read_bytes()).hexdigest(),
    )
    print(ref, report["dimension_entities"], len(glazing), len(curves), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("batches", nargs="*", help="Defaults to all plans cited in the atlas")
    parser.add_argument("--workers", default=5, type=int)
    args = parser.parse_args()
    CAD.mkdir(parents=True, exist_ok=True)
    refs = sorted(read(ART / "drawings.json")["sources"])
    if args.batches:
        refs = sorted(
            set(refs)
            | {
                batch + "/" + path.stem
                for batch in args.batches
                for path in (FOLDER / batch / "issued").glob("*.json")
            }
        )
    if not refs or len(refs) != len({r.replace("/", "--").casefold() for r in refs}):
        raise ValueError("Missing CAD sources or duplicate drawing names")
    with ProcessPoolExecutor(args.workers) as pool:
        write(CAD / "verified.json", dict(zip(refs, pool.map(save, refs), strict=True)))


if __name__ == "__main__":
    main()
