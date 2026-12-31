"""Read metre-based model-space survey layers from an ASCII DXF."""
from io import BytesIO
from itertools import pairwise
from math import dist, isclose, isfinite

from infrastructure.data import Denied, require
from services.geometry.site import ring


def _records(raw):
    stream = BytesIO(raw)
    record = []
    for line in stream:
        value = stream.readline()
        require(value and len(line) <= 16 and len(value) <= 65_536, "invalid_dxf")
        code = int(line)
        if code == 999:  # DXF comments do not belong to a section or entity.
            continue
        if code == 0 and record:
            yield record
            record = []
        require(record or code == 0, "invalid_dxf")
        record.append((code, value.strip().decode("latin-1")))
        require(len(record) <= 16_384, "invalid_dxf")
    if record:
        yield record


def _single(record, code, default=None):
    values = [value for key, value in record if key == code]
    require(len(values) <= 1, "invalid_dxf")
    return values[0] if values else default


def _polyline(record):
    require(record[0][1] == "LWPOLYLINE" and int(_single(record, 70, "0")) & 1,
            "closed_polyline_required")
    # Do not silently flatten bulged edges or rotate object coordinates into plan.
    require(all(float(v) == 0 for k, v in record if k in (38, 39, 42, 210, 220))
            and float(_single(record, 230, "1")) == 1, "unsupported_dxf_geometry")
    coords = [(k, float(v)) for k, v in record if k in (10, 20)]
    count = int(_single(record, 90, "0"))
    require(3 <= count <= 257 and [k for k, _ in coords] == [10, 20] * count
            and all(isfinite(v) and abs(v) <= 1e9 for _, v in coords), "invalid_dxf")
    points = [[coords[i][1], coords[i + 1][1]] for i in range(0, len(coords), 2)]
    if points[-1] != points[0]:
        points.append(points[0])
    return points


def _layers(raw):
    layers = {"SITE": [], "OP-LIMIT": [], "ENTRANCE": []}
    seen = set()
    section = None
    finished = False
    for record in _records(raw):
        require(not finished, "invalid_dxf")
        kind = record[0][1]
        if kind == "SECTION":
            require(section is None and len(record) > 1 and record[1][0] == 2, "invalid_dxf")
            section = record[1][1]
            require(section and section not in seen, "invalid_dxf")
            seen.add(section)
            if section == "HEADER":
                units = [pair for current, pair in pairwise(record) if current == (9, "$INSUNITS")]
                require(units == [(70, "6")], "dxf_metres_required")
        elif kind == "ENDSEC":
            require(section is not None, "invalid_dxf")
            section = None
        elif kind == "EOF":
            require(section is None and len(record) == 1, "invalid_dxf")
            finished = True
        else:
            require(section is not None, "invalid_dxf")
            if section == "ENTITIES":
                layer = _single(record, 8, "").upper()
                if layer in layers and _single(record, 67, "0") == "0":
                    layers[layer].append(_polyline(record))
    require(finished and {"HEADER", "ENTITIES"} <= seen, "invalid_dxf")
    require(len(layers["SITE"]) == len(layers["OP-LIMIT"]) == 1, "ambiguous_dxf_boundary")
    return layers


def _distance(point, boundary):
    best = float("inf")
    for (x, y), (a, b) in pairwise(boundary):
        dx, dy = a - x, b - y
        t = ((point[0] - x) * dx + (point[1] - y) * dy) / (dx * dx + dy * dy)
        t = max(0, min(1, t))
        best = min(best, dist(point, (x + t * dx, y + t * dy)))
    return best


def _reference(triangle, redline, limit):
    """Use the unique isosceles tip, irrespective of drawing order and travel direction."""
    vertices = triangle[:-1]
    require(len(vertices) == 3, "ambiguous_dxf_entrance")
    tips = [i for i, p in enumerate(vertices)
            if isclose(dist(p, vertices[i - 1]), dist(p, vertices[(i + 1) % 3]), abs_tol=1e-8)]
    require(len(tips) == 1, "ambiguous_dxf_entrance")
    i, = tips
    tip = vertices[i]
    base = [(a + b) / 2 for a, b in zip(vertices[i - 1], vertices[(i + 1) % 3])]
    height = dist(tip, base)
    require(height > 0 and vertices[i - 1] != vertices[(i + 1) % 3], "ambiguous_dxf_entrance")
    # The symbol's own height sets the proximity scale, independent of site units or project size.
    gap = min(_distance(point, limit) for point in (tip, base))
    if gap > height:
        return None
    outside = min(_distance(point, redline) for point in (tip, base))
    require(not isclose(gap, outside, abs_tol=1e-8), "ambiguous_dxf_entrance")
    return tip if gap < outside else None


def site_from_dxf(raw):
    try:
        layers = _layers(raw)
    except (ValueError, OverflowError) as error:
        raise Denied("invalid_dxf") from error
    redline, = layers["SITE"]
    limit, = layers["OP-LIMIT"]
    ring(redline)
    ring(limit)
    entrances = []
    used = set()
    for triangle in layers["ENTRANCE"]:
        tip = _reference(triangle, redline, limit)
        if tip is not None:
            require(tuple(tip) not in used, "ambiguous_dxf_entrance")
            used.add(tuple(tip))
            entrances.append(dict(id=f"ref_{len(entrances) + 1}", role="suggested", point=tip))
    require(entrances, "dxf_entrances_required")
    return dict(units="m", redline=redline, buildable=limit, entrances=entrances)
